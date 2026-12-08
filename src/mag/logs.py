"""Логирование и журнал запусков (ADR-0005).

JSON-строки в stderr и в workspace/logs/mag-<дата>.jsonl. Секреты маскируются.
Журнал запусков — workspace/logs/runs.jsonl, его загружает в витрину ``mag publish``.
Экспорт по OTLP/HTTP (JSON) включается переменной OTEL_EXPORTER_OTLP_ENDPOINT.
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


class OtlpBuffer(logging.Handler):
    """Копит записи лога запуска и отправляет их по OTLP/HTTP (JSON) в конце.

    Без SDK OpenTelemetry: протокол OTLP стабилен, а пути импорта SDK меняются
    между версиями (в 1.46 LoggingHandler ушёл из SDK). Адрес — переменная
    OTEL_EXPORTER_OTLP_ENDPOINT, как у стандартных экспортёров.
    """

    def __init__(self, endpoint: str):
        super().__init__()
        self.endpoint = endpoint.rstrip("/")
        self.records: list[dict] = []

    def emit(self, record: logging.LogRecord) -> None:
        attrs = {name: getattr(record, name, None) for name in FIELDS}
        if attrs.get("error"):
            attrs["error"] = mask(str(attrs["error"]))
        self.records.append(
            {
                "timeUnixNano": str(int(record.created * 1e9)),
                "severityNumber": _SEVERITY.get(record.levelname, 9),
                "severityText": record.levelname,
                "body": {"stringValue": mask(record.getMessage())},
                "attributes": _attrs({k: v for k, v in attrs.items() if v is not None}),
            }
        )


_SEVERITY = {"DEBUG": 5, "INFO": 9, "WARNING": 13, "ERROR": 17, "CRITICAL": 21}
_RESOURCE = {"attributes": [{"key": "service.name", "value": {"stringValue": "mag"}}]}


def _attrs(values: dict) -> list[dict]:
    out = []
    for key, value in values.items():
        if isinstance(value, bool):
            wrapped = {"boolValue": value}
        elif isinstance(value, int):
            wrapped = {"intValue": str(value)}
        elif isinstance(value, float):
            wrapped = {"doubleValue": value}
        else:
            wrapped = {"stringValue": str(value)}
        out.append({"key": key, "value": wrapped})
    return out


def _post(url: str, payload: dict) -> None:
    import urllib.request

    request = urllib.request.Request(  # noqa: S310 — адрес задаёт владелец стенда
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
        response.read()


def export_otlp(buffer: OtlpBuffer, run: dict) -> None:
    """Логи и метрики запуска — в коллектор. Сбой отправки не роняет команду."""
    now = str(int(time.time() * 1e9))
    started = str(int(datetime.fromisoformat(run["started_at"]).timestamp() * 1e9))
    point = _attrs({"command": run["command"], "result": run["result"]})
    metrics = {
        "resourceMetrics": [
            {
                "resource": _RESOURCE,
                "scopeMetrics": [
                    {
                        "scope": {"name": "mag"},
                        "metrics": [
                            {
                                "name": "mag_runs",
                                "description": "Запуски MAG",
                                "sum": {
                                    "aggregationTemporality": 2,
                                    "isMonotonic": True,
                                    "dataPoints": [
                                        {
                                            "asInt": "1",
                                            "startTimeUnixNano": started,
                                            "timeUnixNano": now,
                                            "attributes": point,
                                        }
                                    ],
                                },
                            },
                            {
                                "name": "mag_run_duration_ms",
                                "unit": "ms",
                                "gauge": {
                                    "dataPoints": [
                                        {
                                            "asDouble": float(run["duration_ms"]),
                                            "timeUnixNano": now,
                                            "attributes": point,
                                        }
                                    ]
                                },
                            },
                            {
                                "name": "mag_run_records",
                                "gauge": {
                                    "dataPoints": [
                                        {
                                            "asInt": str(run.get("records") or 0),
                                            "timeUnixNano": now,
                                            "attributes": point,
                                        }
                                    ]
                                },
                            },
                        ],
                    }
                ],
            }
        ]
    }
    logs_payload = {
        "resourceLogs": [
            {
                "resource": _RESOURCE,
                "scopeLogs": [{"scope": {"name": "mag"}, "logRecords": buffer.records}],
            }
        ]
    }
    for path, payload in (("/v1/logs", logs_payload), ("/v1/metrics", metrics)):
        try:
            _post(buffer.endpoint + path, payload)
        except Exception as exc:  # noqa: BLE001
            print(
                json.dumps(
                    {
                        "level": "warning",
                        "event": "otlp_failed",
                        "path": path,
                        "error": mask(str(exc)),
                    },
                    ensure_ascii=False,
                ),
                file=sys.stderr,
            )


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
        self.otlp: OtlpBuffer | None = None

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
        if self.otlp is not None:
            export_otlp(self.otlp, entry)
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
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        run.otlp = OtlpBuffer(endpoint)
        handlers.append(run.otlp)
    context = _ContextFilter(run.run_id, command)
    for handler in handlers:
        if handler is not run.otlp:
            handler.setFormatter(JsonFormatter())
        handler.addFilter(context)
        logger.addHandler(handler)
    try:
        yield run
    finally:
        for handler in handlers:
            handler.flush()
            logger.removeHandler(handler)
            handler.close()


def read_runs(logs_dir: Path) -> list[dict]:
    file = Path(logs_dir) / "runs.jsonl"
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line]
