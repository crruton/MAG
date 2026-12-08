"""Канонические сущности (docs/canonical-schema.md, ADR-0001)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

SCHEMA_VERSION = 1
LABELS = ("измерено", "оценка", "допущение")


@dataclass(frozen=True)
class Entity:
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    ints: frozenset[str] = field(default_factory=frozenset)
    numbers: frozenset[str] = field(default_factory=frozenset)
    bools: frozenset[str] = field(default_factory=frozenset)
    datetimes: frozenset[str] = field(default_factory=frozenset)
    enums: dict[str, tuple[str, ...]] = field(default_factory=dict)


ENTITIES: dict[str, Entity] = {
    "project": Entity(
        required=("id", "name", "contract", "currency"),
        optional=(
            "price",
            "etc_rub",
            "client_rate_per_hour",
            "pass_through_agent_costs",
            "started_at",
            "ends_at",
            "cost_center",
            "label",
            "etc_method",
            "target_margin",
        ),
        numbers=frozenset({"price", "etc_rub", "client_rate_per_hour", "target_margin"}),
        bools=frozenset({"pass_through_agent_costs"}),
        datetimes=frozenset({"started_at", "ends_at"}),
        enums={
            "contract": ("fixed_price", "tm"),
            "label": LABELS,
            "etc_method": ("manual", "run_rate", "tasks"),
        },
    ),
    "task": Entity(
        required=("id", "project_id", "title", "status", "created_at"),
        optional=("closed_at", "url"),
        datetimes=frozenset({"created_at", "closed_at"}),
    ),
    "agent_run": Entity(
        required=("id", "task_id", "started_at", "model", "input_tokens", "output_tokens"),
        optional=(
            "cache_read_tokens",
            "cache_write_tokens",
            "is_rerun",
            "is_aggregate",
            "agent",
            "cost_usd",
            "status",
        ),
        ints=frozenset(
            {"input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"}
        ),
        numbers=frozenset({"cost_usd"}),
        bools=frozenset({"is_rerun", "is_aggregate"}),
        datetimes=frozenset({"started_at"}),
    ),
    "ci_job": Entity(
        required=("id", "project_id", "started_at", "duration_s"),
        optional=("pipeline_id", "pull_request_id", "task_id", "runner", "status"),
        numbers=frozenset({"duration_s"}),
        datetimes=frozenset({"started_at"}),
    ),
    "worklog": Entity(
        required=("project_id", "person", "date", "hours"),
        optional=("task_id", "billable", "role"),
        numbers=frozenset({"hours"}),
        bools=frozenset({"billable"}),
        datetimes=frozenset({"date"}),
    ),
    "pull_request": Entity(
        required=("id", "project_id", "created_at"),
        optional=("task_id", "merged_at", "url"),
        datetimes=frozenset({"created_at", "merged_at"}),
    ),
    "price": Entity(
        required=("kind", "key", "rub", "valid_from"),
        optional=("token_type", "label"),
        numbers=frozenset({"rub"}),
        datetimes=frozenset({"valid_from"}),
        enums={
            "kind": ("token", "ci_minute", "hour", "fx"),
            "token_type": ("input", "output", "cache_read", "cache_write"),
            "label": LABELS,
        },
    ),
    # Импорт из FinOps (ADR-0006): распределённые затраты по счетам.
    "cost_line": Entity(
        required=("project_id", "date", "category", "rub", "source"),
        optional=("task_id", "description"),
        numbers=frozenset({"rub"}),
        datetimes=frozenset({"date"}),
        enums={"category": ("ci", "infra", "other")},
    ),
    # Импорт из учётной системы (ADR-0006): выставленные счета T&M.
    "invoice": Entity(
        required=("project_id", "period_start", "period_end", "amount_rub"),
        optional=("hours", "id"),
        numbers=frozenset({"amount_rub", "hours"}),
        datetimes=frozenset({"period_start", "period_end"}),
    ),
}

TRUE = {"true", "1", "yes", "да"}
FALSE = {"false", "0", "no", "нет", ""}


class ValidationError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


def parse_datetime(value: object) -> datetime | date:
    if isinstance(value, datetime | date):
        return value
    text = str(value).strip()
    if len(text) == 10:
        return date.fromisoformat(text)
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def coerce(entity: str, record: dict, where: str) -> tuple[dict, list[str]]:
    """Привести типы записи и вернуть ошибки вида «файл:строка: поле — причина»."""
    spec = ENTITIES[entity]
    problems: list[str] = []
    out = dict(record)
    for name in spec.required:
        if out.get(name) in (None, ""):
            problems.append(f"{where}: нет обязательного поля «{name}»")
    for name, value in record.items():
        if value is None or value == "":
            out[name] = None
            continue
        try:
            if name in spec.ints:
                out[name] = int(value)
            elif name in spec.numbers:
                out[name] = float(value) if not isinstance(value, int | float) else value
            elif name in spec.bools:
                if isinstance(value, bool):
                    out[name] = value
                elif str(value).strip().lower() in TRUE:
                    out[name] = True
                elif str(value).strip().lower() in FALSE:
                    out[name] = False
                else:
                    raise ValueError("ожидается да/нет")
            elif name in spec.datetimes:
                parse_datetime(value)
                out[name] = str(value)
            elif name in spec.enums and value not in spec.enums[name]:
                allowed = ", ".join(spec.enums[name])
                raise ValueError(f"допустимо: {allowed}")
        except ValueError as exc:
            problems.append(f"{where}: поле «{name}» = {value!r} — {exc}")
    return out, problems
