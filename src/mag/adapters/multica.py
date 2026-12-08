"""Адаптер Multica через CLI ``multica ... --output json`` (design.md).

CLI уже аутентифицирован у пользователя, MAG токен Multica не хранит.

Формат JSON проверен только по справке CLI (E2.1 открыта): разбор терпим к
разным именам полей и к ответу «списком» или «объектом со списком». Если
usage отдаётся суммой по задаче, пишется одна запись agent_run на модель с
``is_aggregate: true`` (спецификация canonical-data).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable

TIMEOUT_S = 60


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
        for key in ("items", "data", "issues", "projects", "runs", "usage", "pull_requests"):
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


def _usage_runs(task_id: str, usage, runs) -> list[dict]:
    """Запуски с токенами; если детализации нет — агрегат по модели."""
    detailed = []
    for run in _items(runs):
        tokens_in = _first(run, "input_tokens", "usage.input_tokens", "tokens.input")
        tokens_out = _first(run, "output_tokens", "usage.output_tokens", "tokens.output")
        if tokens_in is None or tokens_out is None:
            continue
        detailed.append(
            {
                "id": str(_first(run, "id", "task_id", "execution_id")),
                "task_id": task_id,
                "started_at": _first(run, "started_at", "created_at"),
                "model": _first(run, "model", "usage.model", default="unknown"),
                "input_tokens": int(tokens_in),
                "output_tokens": int(tokens_out),
                "cache_read_tokens": int(
                    _first(run, "cache_read_tokens", "usage.cache_read_tokens", default=0)
                ),
                "cache_write_tokens": int(
                    _first(run, "cache_write_tokens", "usage.cache_creation_tokens", default=0)
                ),
                "is_rerun": bool(_first(run, "is_rerun", "rerun", default=False)),
                "agent": _first(run, "agent.name", "agent_name", "agent"),
            }
        )
    if detailed:
        return detailed
    reruns = max(len(_items(runs)) - 1, 0)
    rows = []
    for index, item in enumerate(_items(usage)):
        tokens_in = _first(item, "input_tokens", "total_input_tokens", "input")
        tokens_out = _first(item, "output_tokens", "total_output_tokens", "output")
        if tokens_in is None and tokens_out is None:
            continue
        rows.append(
            {
                "id": f"{task_id}:agg:{index}",
                "task_id": task_id,
                "started_at": _first(item, "started_at", "first_used_at", "created_at"),
                "model": _first(item, "model", default="unknown"),
                "input_tokens": int(tokens_in or 0),
                "output_tokens": int(tokens_out or 0),
                "cache_read_tokens": int(
                    _first(item, "cache_read_tokens", "cache_read_input_tokens", default=0)
                ),
                "cache_write_tokens": int(
                    _first(item, "cache_write_tokens", "cache_creation_input_tokens", default=0)
                ),
                "is_aggregate": True,
                "agent": None,
            }
        )
    if rows:
        rows[0]["reruns_reported"] = reruns
    return rows


def read(cfg: dict, workspace, cli: Callable[..., object] | None = None) -> dict[str, list[dict]]:
    call = cli or make_cli(cfg.get("binary", "multica"), cfg.get("profile"))
    project_map: dict[str, str] = cfg.get("projects") or {}
    data: dict[str, list[dict]] = {"task": [], "agent_run": [], "pull_request": []}
    limit = int(cfg.get("limit", 500))
    for multica_project, project_id in project_map.items():
        issues = _items(
            call("issue", "list", "--project", str(multica_project), "--limit", str(limit))
        )
        for issue in issues:
            task_id = str(_first(issue, "id", "identifier"))
            status = str(_first(issue, "status", default="unknown"))
            created = _first(issue, "created_at")
            closed = _first(issue, "completed_at", "closed_at", "done_at")
            if not closed and status.lower() in {"done", "closed", "completed"}:
                closed = _first(issue, "updated_at")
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
            usage = call("issue", "usage", task_id)
            runs = call("issue", "runs", task_id)
            data["agent_run"].extend(_usage_runs(task_id, usage, runs))
            for pr in _items(call("issue", "pull-requests", task_id)):
                data["pull_request"].append(
                    {
                        "id": str(_first(pr, "id", "number", "url")),
                        "project_id": project_id,
                        "task_id": task_id,
                        "created_at": _first(pr, "created_at", default=created),
                        "merged_at": _first(pr, "merged_at"),
                        "url": _first(pr, "url", "html_url", "web_url"),
                    }
                )
    return data
