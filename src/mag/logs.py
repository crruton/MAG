"""Логирование и журнал запусков (ADR-0005).

JSON-строки в stderr и в workspace/logs/mag-<дата>.jsonl. Секреты маскируются.
Журнал запусков — workspace/logs/runs.jsonl, его загружает в витрину ``mag publish``.
Экспорт по OTLP включается переменной OTEL_EXPORTER_OTLP_ENDPOINT и группой mag[otel].
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

LOGGER = "mag"

_PATTERNS = [
    (re.compile(r"(gh[pousr]_|github_pat_)[A-Za-z0-9_]{10,}"), "***"),
    (re.compile(r"sk-[A-Za-z0-9_-]{10,}"), "***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+"), r"\1***"),
    (
        re.compile(r"(?i)((?:password|passwd|pwd|token|secret|api_?key)\s*[=:]\s*)[^\s,;&\"']+"),
        r"\1***",
    ),
    (re.compile(r"([a-z][a-z0-9+.-]*://[^:/\s@]+:)[^@\s]+(@)"), r"\1***\2"),
    (re.compile(r"(?i)(aws_secret_access_key\s*[=:]\s*)\S+"), r"\1***"),
]


def mask(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


FIELDS = ("run_id", "command", "source", "event", "duration_ms", "records", "error")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": getattr(record, "event", None) or record.getMessage(),
            "message": record.getMessage(),
        }
        for name in FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                payload[name] = value
        if record.exc_info and not payload.get("error"):
            payload["error"] = self.formatException(record.exc_info)
        if payload.get("error"):
            payload["error"] = mask(str(payload["error"]))
        payload["message"] = mask(payload["message"])
        return json.dumps(payload, ensure_ascii=False)


class _ContextFilter(logging.Filter):
    def __init__(self, run_id: str, command: str):
        super().__init__()
        self.run_id = run_id
        self.command = command

    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = getattr(record, "run_id", None) or self.run_id
        record.command = getattr(record, "command", None) or self.command
        return True


def _otel_handler() -> logging.Handler | None:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return None
    try:
        from opentelemetry._logs import set_logger_provider
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.resources import Resource
    except ImportError:
        logging.getLogger(LOGGER).warning(
            "OTEL_EXPORTER_OTLP_ENDPOINT задан, но группа mag[otel] не установлена"
        )
        return None
    provider = LoggerProvider(resource=Resource.create({"service.name": "mag"}))
    provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    set_logger_provider(provider)
    handler = LoggingHandler(logger_provider=provider)
    handler._mag_provider = provider  # для принудительной отправки при выходе
    return handler


def emit_metrics(run: dict) -> None:
    """Метрики запуска по OTLP (VictoriaMetrics через коллектор). Без переменной — ничего."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    try:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.resources import Resource
    except ImportError:
        return
    reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=60_000)
    provider = MeterProvider(
        resource=Resource.create({"service.name": "mag"}), metric_readers=[reader]
    )
    meter = provider.get_meter("mag")
    attrs = {"command": run["command"], "result": run["result"]}
    meter.create_counter("mag_runs", description="Запуски MAG").add(1, attrs)
    meter.create_histogram("mag_run_duration_ms", unit="ms").record(run["duration_ms"], attrs)
    meter.create_counter("mag_records").add(run.get("records") or 0, attrs)
    provider.force_flush()
    provider.shutdown()


class Run:
    """Один запуск команды: логгер с run_id и запись в журнал запусков."""

    def __init__(self, command: str, logs_dir: Path | None):
        self.run_id = uuid.uuid4().hex[:12]
        self.command = command
        self.logs_dir = logs_dir
        self.started = time.monotonic()
        self.started_at = datetime.now(UTC)
        self.sources: dict[str, dict] = {}
        self.records = 0
        self.log = logging.getLogger(LOGGER)

    def source(
        self,
        name: str,
        status: str,
        records: int = 0,
        reason: str | None = None,
        kind: str | None = None,
    ) -> None:
        self.sources[name] = {
            "status": status,
            "type": kind or name,
            "records": records,
            "reason": mask(reason or ""),
        }

    def finish(self, result: str, error: str | None = None) -> dict:
        duration_ms = int((time.monotonic() - self.started) * 1000)
        entry = {
            "run_id": self.run_id,
            "command": self.command,
            "started_at": self.started_at.isoformat(timespec="seconds"),
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "duration_ms": duration_ms,
            "result": result,
            "records": self.records,
            "error": mask(error) if error else None,
            "sources": self.sources,
        }
        if self.logs_dir:
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            with (self.logs_dir / "runs.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        level = logging.INFO if result == "ok" else logging.ERROR
        self.log.log(
            level,
            f"{self.command}: {result}",
            extra={
                "event": "run_finished",
                "duration_ms": duration_ms,
                "records": self.records,
                "error": entry["error"],
            },
        )
        emit_metrics(entry)
        return entry


@contextmanager
def configure(command: str, logs_dir: Path | None, verbose: bool = False):
    """Настроить логирование на время команды и вернуть объект запуска."""
    run = Run(command, logs_dir)
    logger = logging.getLogger(LOGGER)
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False
    handlers: list[logging.Handler] = []
    stream = logging.StreamHandler(sys.stderr)
    handlers.append(stream)
    if logs_dir:
        logs_dir.mkdir(parents=True, exist_ok=True)
        day = run.started_at.strftime("%Y%m%d")
        handlers.append(logging.FileHandler(logs_dir / f"mag-{day}.jsonl", encoding="utf-8"))
    otel = _otel_handler()
    if otel:
        handlers.append(otel)
    context = _ContextFilter(run.run_id, command)
    for handler in handlers:
        if handler is not otel:
            handler.setFormatter(JsonFormatter())
        handler.addFilter(context)
        logger.addHandler(handler)
    try:
        yield run
    finally:
        for handler in handlers:
            handler.flush()
            provider = getattr(handler, "_mag_provider", None)
            if provider is not None:
                provider.shutdown()
            logger.removeHandler(handler)
            handler.close()


def read_runs(logs_dir: Path) -> list[dict]:
    file = Path(logs_dir) / "runs.jsonl"
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line]
