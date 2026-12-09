"""Адаптеры источников (ADR-0001): только чтение, доступы из переменных окружения."""

from __future__ import annotations

import logging

from mag.adapters import ci_postgres, claude_code, github_actions, manual, multica

REGISTRY = {
    "manual": manual.read,
    "multica": multica.read,
    "ci_postgres": ci_postgres.read,
    "claude_code": claude_code.read,
    "github_actions": github_actions.read,
}

log = logging.getLogger("mag")


class SourceUnavailable(Exception):
    """Источник недоступен: снимок продолжается, источник помечается unavailable."""


def run_sources(workspace, run, pseudonymize) -> dict[str, list[dict]]:
    """Прочитать все включённые источники. Сбой источника не роняет снимок."""
    data: dict[str, list[dict]] = {}
    sources = workspace.settings.get("sources") or {}
    sources = {"manual": {"enabled": True}, **sources}
    for name, cfg in sources.items():
        cfg = cfg or {}
        if not cfg.get("enabled", True):
            continue
        kind = cfg.get("type", name)
        reader = REGISTRY.get(kind)
        if reader is None:
            run.source(name, "unavailable", reason=f"неизвестный тип источника «{kind}»", kind=kind)
            log.error("неизвестный тип источника", extra={"source": name, "event": "source_error"})
            continue
        try:
            result = reader(cfg, workspace)
        except Exception as exc:  # noqa: BLE001 — любой сбой источника изолируется
            run.source(name, "unavailable", reason=str(exc), kind=kind)
            log.error(
                "источник недоступен",
                extra={"source": name, "event": "source_unavailable", "error": str(exc)},
            )
            continue
        count = 0
        for entity, records in result.items():
            if entity == "worklog":
                for record in records:
                    record["person"] = pseudonymize(record.get("person"))
            data.setdefault(entity, []).extend(records)
            count += len(records)
        run.source(name, "ok", records=count, kind=kind)
        run.records += count
        log.info(
            "источник прочитан", extra={"source": name, "event": "source_ok", "records": count}
        )
    return data
