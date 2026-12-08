"""Адаптер Multica через CLI ``multica ... --output json`` (design.md).

CLI уже аутентифицирован у пользователя, MAG токен Multica не хранит.

Формат сверен по исходному коду Multica (server/cmd/multica/cmd_issue.go,
internal/handler/daemon.go, github.go; коммит b86ef79c9, 12.08.2026):

- ``issue list`` → ``{"issues": [...]}``; у задачи ``id``, ``identifier``,
  ``title``, ``status`` (backlog, todo, in_progress, in_review, done, blocked,
  cancelled), ``created_at``, ``updated_at``; даты закрытия нет — для ``done``
  берётся ``updated_at``;
- ``issue usage`` → один объект с суммами по задаче, без модели:
  ``total_input_tokens``, ``total_output_tokens``, ``total_cache_read_tokens``,
  ``total_cache_write_tokens``, ``cost_usd_ticks`` (цена провайдера, 1e-10 USD,
  только для части агентов), ``uncosted_*_tokens`` (токены без цены
  провайдера), ``task_count``;
- ``issue runs`` → список запусков: ``id``, ``agent_id``, ``status``,
  ``attempt``, ``started_at``, ``completed_at``, ``created_at``; токенов нет;
- ``issue pull-requests`` → ``number``, ``html_url``, ``state``,
  ``pr_created_at``, ``merged_at``.

Что пишет адаптер (спецификация canonical-data, «Агрегированные запуски»):
одна запись ``is_aggregate`` с ценой провайдера (``cost_usd``), одна — с
токенами без цены провайдера (их цена — по модели из конфигурации), и по
записи без токенов на каждый запуск, чтобы считалась доля перезапусков.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable

TIMEOUT_S = 60
TICKS_PER_USD = 10_000_000_000
CLOSED = {"done"}


def _first(item: dict, *names: str, default=None):
    for name in names:
        if name in item and item[name] not in (None, ""):
            return item[name]
        if "." in name:
            head, tail = name.split(".", 1)
            nested = item.get(head)
            if isinstance(nested, dict):
                value = _first(nested, tail)
                if value is not None:
                    return value
    return default


def _items(payload) -> list[dict]:
    if isinstance(payload, list):
        return [p for p in payload if isinstance(p, dict)]
    if isinstance(payload, dict):
        for key in ("issues", "items", "data", "runs", "pull_requests"):
            if isinstance(payload.get(key), list):
                return [p for p in payload[key] if isinstance(p, dict)]
        return [payload]
    return []


def make_cli(binary: str, profile: str | None = None) -> Callable[..., object]:
    exe = shutil.which(binary) or binary

    def call(*args: str) -> object:
        cmd = [exe, *args, "--output", "json"]
        if profile:
            cmd += ["--profile", profile]
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S, check=False
        )
        if proc.returncode != 0:
            raise RuntimeError(f"multica {' '.join(args[:2])}: {proc.stderr.strip()[:300]}")
        return json.loads(proc.stdout or "null")

    return call


def _int(value) -> int:
    return int(value or 0)


def task_runs(
    task_id: str, usage: dict, runs: list[dict], cfg: dict, agents: dict | None = None
) -> list[dict]:
    """Записи agent_run для одной задачи по реальному формату Multica."""
    ordered = sorted(runs, key=lambda r: str(_first(r, "created_at", "started_at", default="")))
    first_started = _first(ordered[0], "started_at", "created_at") if ordered else None
    started = first_started or _first(usage, "started_at", "created_at")
    agents = agents or {}
    overrides = cfg.get("models_by_agent") or {}
    agent_id = _first(ordered[0], "agent_id") if ordered else None
    known = agents.get(agent_id) or {}
    # Модель агента из Multica; конфигурация — запасной вариант.
    model = overrides.get(agent_id) or known.get("model") or cfg.get("model") or "unknown"
    agent_name = known.get("name") or agent_id
    rows = []
    ticks = _int(usage.get("cost_usd_ticks"))
    total = {
        k: _int(usage.get(f"total_{k}_tokens"))
        for k in ("input", "output", "cache_read", "cache_write")
    }
    uncosted = {k: _int(usage.get(f"uncosted_{k}_tokens")) for k in total}
    if ticks:
        rows.append(
            {
                "id": f"{task_id}:provider-cost",
                "task_id": task_id,
                "started_at": started,
                "model": "provider-priced",
                "input_tokens": total["input"] - uncosted["input"],
                "output_tokens": total["output"] - uncosted["output"],
                "cache_read_tokens": total["cache_read"] - uncosted["cache_read"],
                "cache_write_tokens": total["cache_write"] - uncosted["cache_write"],
                "cost_usd": ticks / TICKS_PER_USD,
                "is_aggregate": True,
                "agent": agent_name,
            }
        )
        remaining = uncosted
    else:
        remaining = total
    if any(remaining.values()):
        rows.append(
            {
                "id": f"{task_id}:tokens",
                "task_id": task_id,
                "started_at": started,
                "model": model,
                "input_tokens": remaining["input"],
                "output_tokens": remaining["output"],
                "cache_read_tokens": remaining["cache_read"],
                "cache_write_tokens": remaining["cache_write"],
                "is_aggregate": True,
                "agent": agent_name,
            }
        )
    for index, run in enumerate(ordered):
        rows.append(
            {
                "id": str(_first(run, "id")),
                "task_id": task_id,
                "started_at": _first(run, "started_at", "created_at") or started,
                "model": model,
                "input_tokens": 0,
                "output_tokens": 0,
                "is_rerun": index > 0 or _int(_first(run, "attempt", default=1)) > 1,
                "status": _first(run, "status"),
                "is_aggregate": False,
                "agent": (agents.get(_first(run, "agent_id")) or {}).get("name")
                or _first(run, "agent_id"),
            }
        )
    return rows


def read(cfg: dict, workspace, cli: Callable[..., object] | None = None) -> dict[str, list[dict]]:
    call = cli or make_cli(cfg.get("binary", "multica"), cfg.get("profile"))
    project_map: dict[str, str] = cfg.get("projects") or {}
    data: dict[str, list[dict]] = {"task": [], "agent_run": [], "pull_request": []}
    page = int(cfg.get("page_size", 100))
    try:
        agents = {a.get("id"): a for a in _items(call("agent", "list")) if a.get("id")}
    except Exception:  # noqa: BLE001 — без списка агентов работает запасная модель
        agents = {}
    for multica_project, project_id in project_map.items():
        offset = 0
        while True:
            issues = _items(
                call(
                    "issue",
                    "list",
                    "--project",
                    str(multica_project),
                    "--limit",
                    str(page),
                    "--offset",
                    str(offset),
                )
            )
            for issue in issues:
                _issue(call, issue, project_id, cfg, data, agents)
            if len(issues) < page:
                break
            offset += page
    return data


def _issue(call, issue: dict, project_id: str, cfg: dict, data: dict, agents: dict) -> None:
    task_id = str(_first(issue, "identifier", "id"))
    ref = str(_first(issue, "id", "identifier"))
    status = str(_first(issue, "status", default="unknown"))
    created = _first(issue, "created_at")
    closed = _first(issue, "completed_at", "closed_at") or (
        _first(issue, "updated_at") if status in CLOSED else None
    )
    data["task"].append(
        {
            "id": task_id,
            "project_id": project_id,
            "title": _first(issue, "title", default=""),
            "status": status,
            "created_at": created,
            "closed_at": closed,
            "url": _first(issue, "url"),
        }
    )
    usage = call("issue", "usage", ref)
    usage = usage if isinstance(usage, dict) else {}
    if usage.get("unreported_task_count"):
        # Multica прямо говорит, что часть запусков не сообщила токены: затраты неполные.
        data["task"][-1]["usage_unreported_runs"] = int(usage["unreported_task_count"])
    runs = _items(call("issue", "runs", ref))
    data["agent_run"].extend(task_runs(task_id, usage, runs, cfg, agents))
    for pr in _items(call("issue", "pull-requests", ref)):
        number = _first(pr, "number")
        data["pull_request"].append(
            {
                # Ключ «проект!номер», как у адаптера CI: так задания CI связываются с задачей.
                "id": f"{project_id}!{number}" if number is not None else str(_first(pr, "id")),
                "project_id": project_id,
                "task_id": task_id,
                "created_at": _first(pr, "pr_created_at", "created_at", default=created),
                "merged_at": _first(pr, "merged_at"),
                "url": _first(pr, "html_url", "url"),
            }
        )
