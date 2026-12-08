"""MAG как MCP-сервер на stdio (ADR-0007): JSON-RPC 2.0, одно сообщение на строку.

Инструменты только читают последний снимок рабочего каталога.
"""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

from mag import __version__, analysis
from mag.config import load_workspace
from mag.provenance import Value
from mag.snapshot import latest_snapshot, load_snapshot

DEFAULT_PROTOCOL = "2025-06-18"


def _plain(value):
    """Value и Decimal → JSON: сумма с меткой происхождения."""
    if isinstance(value, Value):
        return {
            "rub": None if value.amount is None else float(round(value.amount, 2)),
            "label": value.label,
        }
    if isinstance(value, Decimal):
        return float(round(value, 4))
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


class Tools:
    def __init__(self, workspace: Path):
        self.workspace = Path(workspace)

    def _model(self) -> dict:
        ws = load_workspace(self.workspace)
        path = latest_snapshot(ws.snapshots)
        if path is None:
            raise ValueError(f"В {ws.snapshots} нет снимков: запустите «mag snapshot»")
        return analysis.build(load_snapshot(path), ws.settings, ws.drifts)

    def portfolio(self) -> dict:
        m = self._model()
        return {
            "snapshot_date": m["snapshot_date"],
            "projects": [
                {
                    "project": p["id"],
                    "contract": p["contract"],
                    "revenue": p["revenue"],
                    "delivery_cost": p["actual"],
                    "margin": p["margin"],
                    "margin_pct": p["margin_pct"],
                    "below_target": p["below_target"],
                    "mlr": p["mlr"],
                    "waste": p["waste"],
                }
                for p in m["projects"]
            ],
            "warnings": m["warnings"],
        }

    def project_margin(self, project: str) -> dict:
        m = self._model()
        for p in m["projects"]:
            if p["id"] == project:
                return {
                    "snapshot_date": m["snapshot_date"],
                    "project": p["id"],
                    "costs": p["costs"],
                    "etc_method": p.get("etc_method"),
                    "etc_options": p.get("etc_options"),
                    "eac": p["eac"],
                    "margin": p["margin"],
                    "margin_pct": p["margin_pct"],
                    "margin_if_remaining_x1_2": p.get("margin_x1_2"),
                    "margin_if_remaining_x1_5": p.get("margin_x1_5"),
                    "target_margin": p.get("target_margin"),
                    "below_target": p.get("below_target"),
                    "drift_tasks": p["drift"]["drift_tasks"],
                }
        raise ValueError(f"Проект «{project}» не найден")

    def task_cost(self, task_id: str) -> dict:
        m = self._model()
        for t in m["tasks"]:
            if t["id"] == task_id:
                return {
                    "snapshot_date": m["snapshot_date"],
                    "task": t["id"],
                    "project": t["project_id"],
                    "title": t["title"],
                    "status": t["status"],
                    "total": t["total"],
                    "channels": t["channels"],
                    "runs": t["runs"],
                    "reruns": t["reruns"],
                    "failed_runs": t["failed_runs"],
                    "waste": t["waste"],
                    "above_envelope": t["is_drift"],
                    "pull_requests": t["pull_requests"],
                }
        raise ValueError(f"Задача «{task_id}» не найдена в последнем снимке")

    def top_drifts(self, limit: int = 5, project: str | None = None) -> dict:
        m = self._model()
        rows = [
            r for r in m["register"] if r["is_open"] and (not project or r["project_id"] == project)
        ]
        return {
            "snapshot_date": m["snapshot_date"],
            "entries": [
                {
                    "id": r["id"],
                    "project": r["project_id"],
                    "title": r["title"],
                    "owner": r["owner"],
                    "interest_per_month": r["interest"],
                    "interest_breakdown": r["interest_breakdown"],
                    "principal": r["principal"],
                    "payback_months": r["payback_months"],
                    "accrued": r["accrued"],
                    "cheaper_to_fix": r["cheaper_to_fix"],
                    "expired": r["expired"],
                    "calibration_ratio": r["calibration_ratio"],
                }
                for r in rows[: max(1, int(limit))]
            ],
        }

    def agents(self, project: str | None = None) -> dict:
        m = self._model()
        return {
            "snapshot_date": m["snapshot_date"],
            "agents": [a for a in m["agents"] if not project or a["project_id"] == project],
        }


SCHEMAS = {
    "portfolio": (
        "Портфель: маржа, затраты поставки, MLR, потери и флаг «ниже цели» по проектам.",
        {"type": "object", "properties": {}},
    ),
    "project_margin": (
        "Маржа проекта: каналы затрат, ETC тремя способами, EAC, «что, если» ×1,2 и ×1,5, цель.",
        {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "id проекта"}},
            "required": ["project"],
        },
    ),
    "task_cost": (
        "Сколько стоила задача: токены, CI, люди, запуски, потери, PR.",
        {
            "type": "object",
            "properties": {
                "task_id": {"type": "string", "description": "id задачи, например MAI-1"}
            },
            "required": ["task_id"],
        },
    ),
    "top_drifts": (
        "Самые дорогие открытые дрейфы и хаки по приоритету Interest/Principal.",
        {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "default": 5},
                "project": {"type": "string"},
            },
        },
    ),
    "agents": (
        "₽ на закрытую задачу по агентам и моделям, неудачные запуски, эффективность кэша.",
        {"type": "object", "properties": {"project": {"type": "string"}}},
    ),
}


def handle(message: dict, tools: Tools) -> dict | None:
    """Ответ на одно сообщение JSON-RPC; для уведомлений — None."""
    method = message.get("method")
    ident = message.get("id")
    if ident is None:
        return None  # уведомление (notifications/initialized и др.)
    try:
        if method == "initialize":
            requested = (message.get("params") or {}).get("protocolVersion")
            result = {
                "protocolVersion": requested or DEFAULT_PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "mag", "version": __version__},
                "instructions": "MAG: маржа проекта и дрейфы. Суммы — в рублях с меткой "
                "происхождения: измерено, оценка, допущение.",
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {
                "tools": [
                    {"name": name, "description": desc, "inputSchema": schema}
                    for name, (desc, schema) in SCHEMAS.items()
                ]
            }
        elif method == "tools/call":
            params = message.get("params") or {}
            name = params.get("name")
            if name not in SCHEMAS:
                return _error(ident, -32602, f"Неизвестный инструмент: {name}")
            try:
                payload = getattr(tools, name)(**(params.get("arguments") or {}))
                text = json.dumps(_plain(payload), ensure_ascii=False, indent=2)
                result = {"content": [{"type": "text", "text": text}], "isError": False}
            except (ValueError, TypeError) as exc:
                result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        else:
            return _error(ident, -32601, f"Метод не поддерживается: {method}")
    except Exception as exc:  # noqa: BLE001 — сервер не падает от одной ошибки
        return _error(ident, -32603, str(exc))
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def _error(ident, code: int, text: str) -> dict:
    return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}}


def serve(workspace: Path, stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    tools = Tools(workspace)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply = _error(None, -32700, "Некорректный JSON")
        else:
            reply = handle(message, tools)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()
