"""Проверка поднятого стенда (CI, задание stand).

Grafana: 4 дашборда, источники данных здоровы, правила оповещений загружены и
вычисляются без ошибок. Loki: есть логи MAG. VictoriaMetrics: есть метрики
запусков. SeaweedFS: выгрузка FOCUS лежит в bucket.

Переменные: MAG_GRAFANA_PASSWORD, MAG_S3_ENDPOINT.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

GRAFANA = "http://127.0.0.1:3000"
LOKI = "http://127.0.0.1:3100"
VM = "http://127.0.0.1:8428"


def get(url: str, auth: bool = False) -> object:
    request = urllib.request.Request(url)  # noqa: S310 — только localhost стенда
    if auth:
        token = base64.b64encode(f"admin:{os.environ['MAG_GRAFANA_PASSWORD']}".encode()).decode()
        request.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def wait(check, what: str, timeout: int = 180):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                print(f"OK: {what}")
                return result
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(5)
    raise SystemExit(f"НЕ ПРОШЛО: {what} ({last})")


def main() -> int:
    wait(lambda: get(f"{GRAFANA}/api/health").get("database") == "ok", "Grafana запущена")
    boards = wait(lambda: get(f"{GRAFANA}/api/search?tag=mag", auth=True), "дашборды загружены")
    titles = sorted(b["title"] for b in boards)
    if len(titles) != 5:
        raise SystemExit(f"НЕ ПРОШЛО: ожидалось 5 дашбордов, есть {titles}")
    for uid in ("mag-pg", "mag-loki", "mag-vm"):
        wait(
            lambda u=uid: (
                get(f"{GRAFANA}/api/datasources/uid/{u}/health", auth=True).get("status") == "OK"
            ),
            f"источник {uid} здоров",
        )
    if os.environ.get("MAG_TELEGRAM_BOT_TOKEN"):
        points = get(f"{GRAFANA}/api/v1/provisioning/contact-points", auth=True)
        if not any(p.get("name") == "mag-telegram" and p.get("type") == "telegram" for p in points):
            raise SystemExit("НЕ ПРОШЛО: канал Telegram не загружен")
        print("OK: канал оповещений Telegram загружен")
    rules = get(f"{GRAFANA}/api/v1/provisioning/alert-rules", auth=True)
    if len(rules) < 9:
        raise SystemExit(f"НЕ ПРОШЛО: загружено {len(rules)} правил оповещений из 9")
    print(f"OK: правил оповещений {len(rules)}")

    def evaluated():
        data = get(f"{GRAFANA}/api/prometheus/grafana/api/v1/rules", auth=True)
        found = [r for g in data["data"]["groups"] for r in g["rules"]]
        if len(found) < 9 or any(r.get("lastEvaluation", "").startswith("0001") for r in found):
            return None
        broken = [f"{r['name']}: {r.get('lastError')}" for r in found if r.get("health") == "error"]
        if broken:
            raise SystemExit("НЕ ПРОШЛО: правила с ошибкой вычисления:\n" + "\n".join(broken))
        return found

    wait(evaluated, "правила вычислены без ошибок", timeout=240)

    # На примере обязаны сработать: хак D-1 дороже исправления и просрочен, MLR alpha 6,3%.
    must_fire = {
        "Хак дороже исправления",
        "Просроченное исключение",
        "MLR проекта выше порога",
        "Маржа проекта ниже целевой",
    }

    def fired():
        found = evaluated() or []
        states = {r["name"]: r.get("state") for r in found}
        return states if all(states.get(name) == "firing" for name in must_fire) else None

    states = wait(fired, "деловые оповещения сработали на примере", timeout=240)
    for name, state in sorted(states.items()):
        print(f"  {name}: {state}")

    query = urllib.parse.urlencode({"query": '{service_name="mag"}', "limit": 5})
    wait(
        lambda: get(f"{LOKI}/loki/api/v1/query_range?{query}")["data"]["result"], "логи MAG в Loki"
    )
    names = wait(
        lambda: [
            n for n in get(f"{VM}/api/v1/label/__name__/values")["data"] if n.startswith("mag_")
        ],
        "метрики MAG в VictoriaMetrics",
    )
    print(f"  метрики: {', '.join(sorted(names))}")
    for path in sorted(Path(__file__).resolve().parent.parent.glob("dashboards/grafana/*.json")):
        board = json.loads(path.read_text(encoding="utf-8"))
        for item in board["panels"]:
            for target in item["targets"]:
                if target.get("datasource", {}).get("type") != "prometheus":
                    continue
                query = urllib.parse.urlencode({"query": target["expr"]})
                # VictoriaMetrics не отдаёт точки моложе 30 с (search.latencyOffset): ждём.
                wait(
                    lambda q=query: get(f"{VM}/api/v1/query?{q}")["data"]["result"],
                    f"панель «{item['title']}» получает данные",
                    timeout=120,
                )

    import boto3

    client = boto3.client("s3", endpoint_url=os.environ["MAG_S3_ENDPOINT"])
    keys = [o["Key"] for o in client.list_objects_v2(Bucket="mag-exports").get("Contents", [])]
    if not any(k.endswith(".csv") for k in keys):
        raise SystemExit(f"НЕ ПРОШЛО: в SeaweedFS нет выгрузки FOCUS ({keys})")
    print(f"OK: выгрузки в SeaweedFS: {', '.join(keys)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
