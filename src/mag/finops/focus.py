"""Выгрузка и импорт в формате FOCUS (ADR-0006, спецификация finops-connectors).

Целевая версия — FOCUS 1.5. Имена колонок сверены со списком колонок
спецификации 08.12.2026. Типы и обязательность каждой колонки, а также
форматы даты и чисел ещё не сверены построчно (docs/finops-focus.md).
Собственные колонки MAG имеют префикс ``x_``.
"""

from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from mag.cost import PriceBook, as_date
from mag.provenance import dec
from mag.snapshot import Snapshot

FOCUS_VERSION = "1.5"
PROVIDER = "MAG"

COLUMNS = [
    "BilledCost",
    "EffectiveCost",
    "ListCost",
    "ContractedCost",
    "BillingCurrency",
    "BillingAccountId",
    "BillingAccountName",
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ChargeCategory",
    "ChargeClass",
    "ChargeDescription",
    "ChargeFrequency",
    "ConsumedQuantity",
    "ConsumedUnit",
    "PricingQuantity",
    "PricingUnit",
    "ServiceCategory",
    "ServiceName",
    "ServiceProviderName",
    "HostProviderName",
    "InvoiceIssuerName",
    "ResourceId",
    "ResourceName",
    "ResourceType",
    "SubAccountId",
    "SubAccountName",
    "SkuId",
    "Tags",
    "x_ProvenanceLabel",
    "x_CostCenter",
    "x_FocusVersion",
]
CHARGE_CATEGORIES = ("Usage", "Purchase", "Tax", "Credit", "Adjustment")
SERVICE_CATEGORIES = (
    "AI and Machine Learning",
    "Analytics",
    "Business Applications",
    "Compute",
    "Databases",
    "Developer Tools",
    "Identity",
    "Integration",
    "Internet of Things",
    "Management and Governance",
    "Media",
    "Migration",
    "Mobile",
    "Multicloud",
    "Networking",
    "Security",
    "Storage",
    "Web",
    "Other",
)
CHARGE_FREQUENCIES = ("One-Time", "Recurring", "Usage-Based")
NUMERIC = (
    "BilledCost",
    "EffectiveCost",
    "ListCost",
    "ContractedCost",
    "ConsumedQuantity",
    "PricingQuantity",
)
MANDATORY = (
    "BilledCost",
    "EffectiveCost",
    "BillingCurrency",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ChargeCategory",
    "ServiceCategory",
    "ServiceName",
)


def _ts(day: date) -> str:
    return datetime(day.year, day.month, day.day).strftime("%Y-%m-%dT%H:%M:%SZ")


def _month(day: date) -> tuple[str, str]:
    start = day.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return _ts(start), _ts(end)


def _row(
    day,
    amount: Decimal,
    *,
    project,
    task,
    service,
    category,
    description,
    quantity,
    unit,
    sku,
    label,
) -> dict:
    period_start, period_end = _month(day)
    tags = {"project": project["id"], "cost_center": project.get("cost_center") or "unassigned"}
    if task:
        tags["task"] = task
    cost = f"{amount:.6f}"
    return {
        "BilledCost": cost,
        "EffectiveCost": cost,
        "ListCost": cost,
        "ContractedCost": cost,
        "BillingCurrency": "RUB",
        "BillingAccountId": "mag",
        "BillingAccountName": "MAG delivery costs",
        "BillingPeriodStart": period_start,
        "BillingPeriodEnd": period_end,
        "ChargePeriodStart": _ts(day),
        "ChargePeriodEnd": _ts(day + timedelta(days=1)),
        "ChargeCategory": "Usage",
        "ChargeClass": "",
        "ChargeDescription": description,
        "ChargeFrequency": "Usage-Based",
        "ConsumedQuantity": f"{quantity:.4f}",
        "ConsumedUnit": unit,
        "PricingQuantity": f"{quantity:.4f}",
        "PricingUnit": unit,
        "ServiceCategory": category,
        "ServiceName": service,
        "ServiceProviderName": PROVIDER,
        "HostProviderName": PROVIDER,
        "InvoiceIssuerName": PROVIDER,
        "ResourceId": task or project["id"],
        "ResourceName": task or project.get("name") or project["id"],
        "ResourceType": "task" if task else "project",
        "SubAccountId": project["id"],
        "SubAccountName": project.get("name") or project["id"],
        "SkuId": sku,
        "Tags": json.dumps(tags, ensure_ascii=False, sort_keys=True),
        "x_ProvenanceLabel": label,
        "x_CostCenter": tags["cost_center"],
        "x_FocusVersion": FOCUS_VERSION,
    }


def export_rows(snapshot: Snapshot, start: date, end: date, include_people: bool = False):
    """Затраты поставки за [start, end] по дням, задачам и каналам."""
    data = snapshot.data
    prices = PriceBook(data.get("price", []))
    projects = {p["id"]: p for p in data.get("project", [])}
    task_project = {t["id"]: t["project_id"] for t in data.get("task", [])}
    pr_task = {pr["id"]: pr.get("task_id") for pr in data.get("pull_request", [])}
    sums: dict[tuple, list] = defaultdict(lambda: [Decimal(0), Decimal(0), set()])

    def add(day, project_id, task, kind, sku, amount, quantity, label):
        if day is None or not (start <= day <= end) or project_id not in projects:
            return
        bucket = sums[(day, project_id, task, kind, sku)]
        bucket[0] += amount
        bucket[1] += quantity
        bucket[2].add(label)

    for run in data.get("agent_run", []):
        value = prices.token_cost(run)
        if value.known:
            tokens = sum(
                run.get(f) or 0
                for f in (
                    "input_tokens",
                    "output_tokens",
                    "cache_read_tokens",
                    "cache_write_tokens",
                )
            )
            add(
                as_date(run.get("started_at")),
                task_project.get(run["task_id"]),
                run["task_id"],
                "tokens",
                str(run.get("model")),
                value.amount,
                Decimal(tokens),
                value.label,
            )
    for job in data.get("ci_job", []):
        value = prices.ci_cost(job)
        if value.known:
            task = job.get("task_id") or pr_task.get(job.get("pull_request_id"))
            add(
                as_date(job.get("started_at")),
                job["project_id"],
                task,
                "ci",
                str(job.get("runner") or "default"),
                value.amount,
                dec(job.get("duration_s")) / Decimal(60),
                value.label,
            )
    if include_people:
        for log in data.get("worklog", []):
            value = prices.hour_cost(log)
            if value.known:
                add(
                    as_date(log.get("date")),
                    log["project_id"],
                    log.get("task_id"),
                    "people",
                    str(log.get("role") or "default"),
                    value.amount,
                    dec(log.get("hours")),
                    value.label,
                )

    spec = {
        "tokens": ("AI and Machine Learning", "AI coding agents", "1M tokens", "Токены агента"),
        "ci": ("Developer Tools", "CI pipelines", "Minutes", "Минуты CI"),
        "people": ("Business Applications", "Delivery staff", "Hours", "Часы людей"),
    }
    rows = []
    for (day, project_id, task, kind, sku), (amount, quantity, labels) in sorted(
        sums.items(), key=lambda item: (item[0][0], item[0][1], str(item[0][2]), item[0][3])
    ):
        category, service, unit, description = spec[kind]
        if kind == "tokens":
            quantity = quantity / Decimal(1_000_000)
        label = min(labels, key={"измерено": 3, "оценка": 2, "допущение": 1}.get)
        rows.append(
            _row(
                day,
                amount,
                project=projects[project_id],
                task=task,
                service=service,
                category=category,
                description=description,
                quantity=quantity,
                unit=unit,
                sku=sku,
                label=label,
            )
        )
    return rows


def validate_rows(rows: list[dict]) -> list[str]:
    problems = []
    for index, row in enumerate(rows, start=1):
        missing = [c for c in COLUMNS if c not in row]
        if missing:
            problems.append(f"строка {index}: нет колонок {', '.join(missing)}")
        for column in MANDATORY:
            if row.get(column) in (None, ""):
                problems.append(f"строка {index}: пустая обязательная колонка {column}")
        for column in NUMERIC:
            try:
                Decimal(str(row.get(column)))
            except Exception:  # noqa: BLE001
                problems.append(f"строка {index}: {column} не число")
        if row.get("ChargeCategory") not in CHARGE_CATEGORIES:
            problems.append(f"строка {index}: ChargeCategory вне списка FOCUS")
        if row.get("ServiceCategory") not in SERVICE_CATEGORIES:
            problems.append(f"строка {index}: ServiceCategory вне списка FOCUS")
        if row.get("ChargeFrequency") and row["ChargeFrequency"] not in CHARGE_FREQUENCIES:
            problems.append(f"строка {index}: ChargeFrequency вне списка FOCUS")
        try:
            tags = json.loads(row.get("Tags") or "null")
            if tags is not None and not isinstance(tags, dict):
                raise ValueError
        except ValueError:
            problems.append(f"строка {index}: Tags — не JSON-объект")
    return problems


def write_csv(rows: list[dict], path: Path, columns: list[str] = COLUMNS) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_parquet(rows: list[dict], path: Path) -> Path:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError("Для Parquet нужна группа mag[parquet] (pyarrow)") from exc
    columns = {c: [r.get(c) for r in rows] for c in COLUMNS}
    for c in NUMERIC:
        columns[c] = [float(v) for v in columns[c]]
    table = pa.table(columns)
    table = table.replace_schema_metadata({"focus_version": FOCUS_VERSION})
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
    return path


UNIT_COLUMNS = ["snapshot_date", "project_id", "cost_center", "metric", "value", "unit", "label"]


def unit_rows(model: dict) -> list[dict]:
    rows = []
    for p in model["projects"]:
        closed = [
            t
            for t in model["tasks"]
            if t["project_id"] == p["id"] and t["closed"] and t["total"].known
        ]
        per_task = (
            sum((t["total"].amount for t in closed), Decimal(0)) / Decimal(len(closed))
            if closed
            else None
        )
        metrics = [
            ("cost_per_closed_task", per_task, "RUB", "оценка"),
            ("mlr", p["mlr"].amount, "ratio", p["mlr"].label),
            ("open_drift_interest", p["interest"].amount, "RUB/month", p["interest"].label),
            ("margin", p["margin"].amount, "RUB", p["margin"].label),
            ("delivery_cost", p["actual"].amount, "RUB", p["actual"].label),
        ]
        for metric, value, unit, label in metrics:
            rows.append(
                {
                    "snapshot_date": model["snapshot_date"],
                    "project_id": p["id"],
                    "cost_center": p["cost_center"],
                    "metric": metric,
                    "value": "" if value is None else f"{value:.6f}",
                    "unit": unit,
                    "label": "нет данных" if value is None else label,
                }
            )
    return rows


# --- импорт


def _read_focus(path: Path) -> list[dict]:
    if path.suffix.lower() == ".parquet":
        try:
            import pyarrow.parquet as pq
        except ImportError as exc:
            raise RuntimeError("Для Parquet нужна группа mag[parquet] (pyarrow)") from exc
        return pq.read_table(path).to_pylist()
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _matches(row: dict, tags: dict, match: dict) -> bool:
    for key, expected in (match or {}).items():
        actual = tags.get(key[5:]) if key.startswith("Tags.") else row.get(key)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def import_rows(
    path: Path, rules: list[dict], projects_by_tag: dict | None = None, tag_key: str = "project"
) -> tuple[list[dict], Decimal]:
    """Счёт FOCUS → записи cost_line. Нераспределённое — project_id «unallocated»."""
    projects_by_tag = projects_by_tag or {}
    out, unallocated = [], Decimal(0)
    for row in _read_focus(path):
        raw_tags = row.get("Tags") or "{}"
        tags = raw_tags if isinstance(raw_tags, dict) else json.loads(raw_tags or "{}")
        amount = dec(row.get("EffectiveCost") or row.get("BilledCost"))
        day = as_date(str(row.get("ChargePeriodStart"))[:10])
        category = "other"
        for rule in rules:
            if _matches(row, tags, rule.get("match")):
                category = rule.get("category", "other")
                break
        tag_value = tags.get(tag_key)
        project_id = projects_by_tag.get(tag_value, tag_value) if tag_value else None
        if not project_id:
            project_id = "unallocated"
            unallocated += amount
        out.append(
            {
                "project_id": project_id,
                "date": day.isoformat(),
                "category": category,
                "rub": f"{amount:.6f}",
                "source": f"focus:{path.name}",
                "description": row.get("ServiceName") or row.get("ChargeDescription") or "",
            }
        )
    return out, unallocated


def rows_to_csv_text(rows: list[dict], columns: list[str]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
