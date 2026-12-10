"""Синтетический рабочий каталог examples/workspace (E1.5).

Данные выдуманы, генератор детерминирован. Кейсы:
- «alpha», fixed price 12 млн ₽ на 6 месяцев; в последние две недели —
  всплеск себестоимости (агент перезапускается, CI гоняется чаще);
- хак «временная общая БД» по слайдам 8 и 12: Interest 85 800 ₽/мес,
  Principal 87 600 ₽, открыт 08.10.2026 — к 08.12.2026 окупаемость 1,02 мес,
  накоплено 171 600 ₽, хак дороже исправления на 84 000 ₽;
- «beta», T&M: задач мало, огибающая не строится («мало данных»).

Запуск: python scripts/make_example.py
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from mag.snapshot import MANIFEST, write_snapshot  # noqa: E402

WS = ROOT / "examples" / "workspace"
SNAPSHOT_DATE = date(2026, 12, 8)
START = date(2026, 10, 12)

MAG_YAML = """# Ключ каталога в витрине: несколько каталогов в одной витрине (E22.1).
workspace_id: example
\
# Источники. manual (projects.yaml, prices.yaml, inputs/*.csv) включён всегда.
# Для реальных данных раскомментируйте и заполните (доступы — только переменные окружения):
# sources:
#   multica:
#     type: multica
#     projects: {"<id проекта в Multica>": alpha}
#     model: claude-sonnet-4-5      # модель для токенов без цены провайдера
#   ci:
#     type: ci_postgres
#     dsn_env: MAG_CI_DSN
#     projects: {"group/alpha": alpha}
drift:
  baseline_weeks: 4
  eval_weeks: 2
  threshold: 1.2
  min_sample: 20
finops:
  import:
    tag_key: project
    rules:
      - match: {ServiceCategory: "Developer Tools"}
        category: ci
      - match: {ServiceCategory: Compute}
        category: infra
"""

PROJECTS_YAML = """\
projects:
  - id: alpha
    name: Альфа (fixed price)
    contract: fixed_price
    currency: RUB
    price: 12000000
    etc_rub: 5000000
    started_at: 2026-10-01
    ends_at: 2027-03-31
    cost_center: CC-DELIVERY-1
    target_margin: 0.25
  - id: beta
    name: Бета (T&M)
    contract: tm
    currency: RUB
    client_rate_per_hour: 3500
    pass_through_agent_costs: false
    cost_center: CC-DELIVERY-2
    target_margin: 0.30
"""

PRICES_YAML = """\
# Цены выдуманы. Токены — ₽ за 1 млн, минута CI — ₽, час — себестоимость часа.
prices:
  - {kind: token, key: agent-large, token_type: input, rub: 300, valid_from: 2026-01-01}
  - {kind: token, key: agent-large, token_type: output, rub: 1500, valid_from: 2026-01-01}
  - {kind: token, key: agent-large, token_type: cache_read, rub: 30, valid_from: 2026-01-01}
  - {kind: token, key: agent-large, token_type: cache_write, rub: 375, valid_from: 2026-01-01}
  - {kind: ci_minute, key: default, rub: 4, valid_from: 2026-01-01}
  # 350 000 ₽ ÷ 160 ч = 2 190 ₽/ч (слайд 8)
  - {kind: hour, key: default, rub: 2190, valid_from: 2026-01-01}
  - {kind: hour, key: qa, rub: 1800, valid_from: 2026-01-01}
  # Курс для цены, которую посчитал провайдер (Multica: cost_usd_ticks)
  - {kind: fx, key: USD, rub: 90, valid_from: 2026-01-01}
"""


def drifts_yaml(alpha_drift_tasks: list[str]) -> str:
    ids = ", ".join(alpha_drift_tasks[:3])
    return f"""\
drifts:
  - id: D-1
    project_id: alpha
    kind: hack
    hack_class: H1
    title: «Временная» общая БД — прямое чтение БД платежей
    owner: architect
    opened_at: 2026-10-08
    expires_at: 2026-11-30
    status: open
    interest_rub_month: 85800
    # Части по слайду 8: 4 скоординированных релиза × 5 ч × 2 190 ₽, риск 0,1 × 300 000 ₽,
    # дополнительная нагрузка на БД 12 000 ₽.
    interest_parts:
      - {{channel: C2, kind: hours, hours_per_event: 5, events_per_month: 4}}
      - {{channel: C3, kind: risk, probability: 0.1, impact_rub: 300000}}
      - {{channel: C1, kind: rub, rub_month: 12000}}
    principal_rub: 87600
    level: L2
    nature: данные
    breadth: 3
    exposure: 4
    irreversibility: 3
  - id: D-2
    project_id: alpha
    kind: drift
    title: Агенты дублируют модуль отчётов вместо переиспользования
    owner: tech-lead
    opened_at: 2026-11-24
    status: open
    interest_rub_month: 40000
    principal_rub: 120000
    task_ids: [{ids}]
    level: L3
    nature: структура
  - id: D-3
    project_id: beta
    kind: hack
    hack_class: H5
    title: Вечный флаг старого импорта
    owner: tech-lead
    opened_at: 2026-11-01
    expires_at: 2027-01-31
    status: accepted
    adr: ADR-0007
    interest_rub_month: 15000
    principal_rub: 30000
  - id: D-4
    project_id: alpha
    kind: drift
    title: Сервис отчётов ходил в API биллинга в обход шлюза
    owner: tech-lead
    opened_at: 2026-06-15
    closed_at: 2026-08-01
    status: fixed
    resolution: fix
    interest_rub_month: 20000
    principal_rub: 40000
  - id: D-5
    project_id: alpha
    kind: hack
    hack_class: H6
    title: JSON-поле вместо таблицы для настроек тарифов
    owner: architect
    opened_at: 2026-07-20
    status: accepted
    resolution: waiver
    expires_at: 2027-03-31
    adr: ADR-0009
    interest_rub_month: 10000
    principal_rub: 60000
"""


def ts(day: date, hour: int) -> str:
    return datetime(day.year, day.month, day.day, hour, 0).isoformat() + "Z"


def generate() -> dict[str, list[dict]]:
    rnd = random.Random(42)
    data = {k: [] for k in ("task", "agent_run", "ci_job", "worklog", "pull_request")}
    people = {
        "alpha": ["person-a1f3c9d2", "person-b2e4d0a1", "person-c3d5e1b7"],
        "beta": ["person-d4c6f2a8", "person-e5b7a3c9"],
    }
    plan = {"alpha": 6, "beta": 3}
    eval_start = SNAPSHOT_DATE - timedelta(weeks=2)
    for project, per_week in plan.items():
        number = 0
        day = START
        while day <= SNAPSHOT_DATE:
            for _ in range(per_week):
                number += 1
                tid = f"{project.upper()}-{number}"
                created = day - timedelta(days=rnd.randint(2, 6))
                closed = day + timedelta(days=rnd.randint(0, 4))
                if closed > SNAPSHOT_DATE:
                    closed = None
                spike = project == "alpha" and closed is not None and closed > eval_start
                spike = spike and rnd.random() < 0.6
                data["task"].append(
                    {
                        "id": tid,
                        "project_id": project,
                        "title": f"Задача {number} проекта {project}",
                        "status": "done" if closed else "in_progress",
                        "created_at": ts(created, 9),
                        "closed_at": ts(closed, 18) if closed else None,
                        "url": f"https://tracker.example/{tid}",
                    }
                )
                runs = rnd.randint(1, 2) + (rnd.randint(4, 6) if spike else 0)
                for r in range(runs):
                    scale = 3 if spike else 1
                    data["agent_run"].append(
                        {
                            "id": f"{tid}-run{r + 1}",
                            "task_id": tid,
                            "started_at": ts(created + timedelta(days=min(r, 3)), 10 + r % 8),
                            "model": "agent-large",
                            "input_tokens": rnd.randint(150_000, 400_000) * scale,
                            "output_tokens": rnd.randint(20_000, 60_000) * scale,
                            "cache_read_tokens": rnd.randint(500_000, 1_500_000),
                            "cache_write_tokens": rnd.randint(50_000, 150_000),
                            "is_rerun": r > 0,
                            # Перезапуск значит, что предыдущий запуск не дал результата.
                            # Без новых вызовов rnd: остальные данные примера не меняются.
                            "status": "failed" if r < runs - 1 else "completed",
                            # Два агента: «ревьюер» берёт каждую третью задачу.
                            "agent": "reviewer" if number % 3 == 0 else "coder",
                        }
                    )
                pr = f"{project}!{number}"
                merged = closed
                data["pull_request"].append(
                    {
                        "id": pr,
                        "project_id": project,
                        "task_id": tid,
                        "created_at": ts(created + timedelta(days=1), 12),
                        "merged_at": ts(merged, 17) if merged else None,
                        "url": f"https://git.example/{project}/-/merge_requests/{number}",
                    }
                )
                for j in range(rnd.randint(3, 5) + (6 if spike else 0)):
                    data["ci_job"].append(
                        {
                            "id": f"{pr}-job{j + 1}",
                            "project_id": project,
                            "started_at": ts(created + timedelta(days=1), 12 + j % 8),
                            "duration_s": rnd.randint(240, 600),
                            "pull_request_id": pr,
                            "runner": "default",
                            "status": "success",
                        }
                    )
                for _ in range(rnd.randint(1, 3)):
                    role = rnd.choice(["dev", "dev", "qa"])
                    data["worklog"].append(
                        {
                            "project_id": project,
                            "task_id": tid,
                            "person": rnd.choice(people[project]),
                            "date": (created + timedelta(days=1)).isoformat(),
                            "hours": rnd.choice([1, 2, 2, 3, 4]) + (4 if spike else 0),
                            "billable": not (project == "beta" and rnd.random() < 0.15),
                            "role": role,
                        }
                    )
            day += timedelta(weeks=1)
    return data


def main() -> int:
    WS.mkdir(parents=True, exist_ok=True)
    (WS / "mag.yaml").write_text(MAG_YAML, encoding="utf-8")
    (WS / "projects.yaml").write_text(PROJECTS_YAML, encoding="utf-8")
    (WS / "prices.yaml").write_text(PRICES_YAML, encoding="utf-8")
    data = generate()
    # Проекты и цены попадают в снимок так же, как через адаптер manual.
    import yaml

    data["project"] = yaml.safe_load(PROJECTS_YAML)["projects"]
    for p in data["project"]:
        for key in ("started_at", "ends_at"):
            if key in p:
                p[key] = str(p[key])
    data["price"] = yaml.safe_load(PRICES_YAML)["prices"]
    for p in data["price"]:
        p["valid_from"] = str(p["valid_from"])
    eval_start = SNAPSHOT_DATE - timedelta(weeks=2)
    heavy = sorted(
        (
            t["id"]
            for t in data["task"]
            if t["project_id"] == "alpha"
            and t["closed_at"]
            and date.fromisoformat(t["closed_at"][:10]) > eval_start
        ),
        key=lambda tid: -sum(1 for r in data["agent_run"] if r["task_id"] == tid),
    )
    (WS / "drifts.yaml").write_text(drifts_yaml(heavy), encoding="utf-8")
    sources = {
        "manual": {"status": "ok", "type": "manual", "records": 0, "reason": ""},
        "multica": {"status": "ok", "type": "multica", "records": 0, "reason": ""},
        "ci": {"status": "ok", "type": "ci_postgres", "records": 0, "reason": ""},
    }
    path = write_snapshot(WS / "snapshots", SNAPSHOT_DATE.strftime("%Y%m%d"), data, sources)
    manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
    manifest["captured_at"] = "2026-12-08T06:00:00+00:00"
    (path / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Пример: {WS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
