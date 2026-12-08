"""Реестр дрейфов и хаков (спецификация drift-register)."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from mag.cost import as_date
from mag.provenance import ASSUMED, MEASURED, Value, dec

REQUIRED = (
    "id",
    "project_id",
    "kind",
    "title",
    "owner",
    "opened_at",
    "interest_rub_month",
    "principal_rub",
)
STATUSES = ("open", "planned", "fixed", "accepted")
KINDS = ("drift", "hack")
HACK_CLASSES = tuple(f"H{i}" for i in range(1, 10))
CLOSED = {"fixed"}


def months_between(start: date, end: date) -> Decimal:
    """Календарные месяцы с долей: 08.10 → 08.12 = 2."""
    whole = (end.year - start.year) * 12 + (end.month - start.month)
    days = end.day - start.day
    if days < 0:
        whole -= 1
        prev_month = end.month - 1 or 12
        prev_year = end.year if end.month > 1 else end.year - 1
        days += calendar.monthrange(prev_year, prev_month)[1]
    month_days = calendar.monthrange(end.year, end.month)[1]
    return Decimal(whole) + Decimal(days) / Decimal(month_days)


def severity_band(score: int) -> str:
    if score >= 64:
        return "блокер"
    if score >= 27:
        return "высокая"
    if score >= 9:
        return "средняя"
    return "низкая"


def validate(entries: list[dict]) -> list[str]:
    problems = []
    for index, entry in enumerate(entries):
        ident = entry.get("id") or f"#{index + 1}"
        for name in REQUIRED:
            if entry.get(name) in (None, ""):
                problems.append(f"drifts.yaml: запись {ident}: нет поля «{name}»")
        if entry.get("kind") and entry["kind"] not in KINDS:
            problems.append(f"drifts.yaml: запись {ident}: kind — {', '.join(KINDS)}")
        if entry.get("status") and entry["status"] not in STATUSES:
            problems.append(f"drifts.yaml: запись {ident}: status — {', '.join(STATUSES)}")
        if entry.get("resolution") and entry["resolution"] not in ("fix", "waiver"):
            problems.append(f"drifts.yaml: запись {ident}: resolution — fix или waiver")
        if entry.get("hack_class") and entry["hack_class"] not in HACK_CLASSES:
            problems.append(f"drifts.yaml: запись {ident}: hack_class — H1…H9")
        for axis in ("breadth", "exposure", "irreversibility"):
            value = entry.get(axis)
            if value is not None and not (isinstance(value, int) and 1 <= value <= 5):
                problems.append(f"drifts.yaml: запись {ident}: {axis} — целое от 1 до 5")
    return problems


def evaluate(entries: list[dict], report_date: date, task_costs: dict[str, Value]) -> list[dict]:
    rows = []
    for entry in entries:
        status = entry.get("status") or "open"
        interest = Value(dec(entry["interest_rub_month"]), ASSUMED)
        principal = Value(dec(entry["principal_rub"]), ASSUMED)
        opened = as_date(entry["opened_at"])
        expires = as_date(entry.get("expires_at"))
        age = months_between(opened, report_date) if opened <= report_date else Decimal(0)
        accrued = interest.scale(age)
        is_open = status not in CLOSED
        linked = [task_costs[t] for t in entry.get("task_ids") or [] if t in task_costs]
        measured = None
        if linked:
            measured = linked[0]
            for value in linked[1:]:
                measured = measured + value
        b, e, i = entry.get("breadth"), entry.get("exposure"), entry.get("irreversibility")
        severity = b * e * i if None not in (b, e, i) else None
        rows.append(
            {
                "id": str(entry["id"]),
                "project_id": entry["project_id"],
                "kind": entry["kind"],
                "title": entry["title"],
                "owner": entry["owner"],
                "status": status,
                "is_open": is_open,
                "adr": entry.get("adr"),
                "hack_class": entry.get("hack_class"),
                "level": entry.get("level"),
                "nature": entry.get("nature"),
                "intent": entry.get("intent")
                or ("adr" if entry.get("adr") else "task_id" if entry.get("task_ids") else "нет"),
                "opened_at": opened.isoformat(),
                "closed_at": as_date(entry.get("closed_at")).isoformat()
                if entry.get("closed_at")
                else None,
                "resolution": entry.get("resolution")
                or ("waiver" if status == "accepted" else "fix" if status == "fixed" else None),
                "expires_at": expires.isoformat() if expires else None,
                "interest": interest,
                "principal": principal,
                "payback_months": principal.ratio(interest),
                "priority": interest.ratio(principal),
                "accrued": accrued,
                "age_months": age,
                "cheaper_to_fix": bool(
                    is_open and entry["kind"] == "hack" and accrued.amount > principal.amount
                ),
                "expired": bool(is_open and expires and expires < report_date),
                "task_ids": list(entry.get("task_ids") or []),
                "measured_cost": measured,
                "measured_tasks": len(linked),
                "severity": severity,
                "severity_band": severity_band(severity) if severity else None,
            }
        )
    rows.sort(
        key=lambda r: (
            not r["cheaper_to_fix"],
            not r["expired"],
            not r["is_open"],
            -(r["priority"].amount or 0),
        )
    )
    return rows


def _median(values: list[int]) -> Decimal | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return Decimal(ordered[mid])
    return (Decimal(ordered[mid - 1]) + Decimal(ordered[mid])) / 2


def health(rows: list[dict], report_date: date, window_months: int = 4) -> dict:
    """Метрики процесса реестра (спецификация register-health, слайд 6)."""
    fixed = [r for r in rows if r["status"] == "fixed"]
    waivers = [r for r in rows if r["resolution"] == "waiver"]
    old = [
        r
        for r in rows
        if months_between(date.fromisoformat(r["opened_at"]), report_date) >= window_months
    ]
    fixed_in_window = [
        r
        for r in old
        if r["status"] == "fixed"
        and r["closed_at"]
        and months_between(date.fromisoformat(r["opened_at"]), date.fromisoformat(r["closed_at"]))
        <= window_months
    ]
    lifetimes, undated = [], 0
    for r in rows:
        opened = date.fromisoformat(r["opened_at"])
        if r["is_open"]:
            lifetimes.append((report_date - opened).days)
        elif r["closed_at"]:
            lifetimes.append((date.fromisoformat(r["closed_at"]) - opened).days)
        else:
            undated += 1
    return {
        "open": sum(1 for r in rows if r["is_open"]),
        "fixed": len(fixed),
        "waivers": len(waivers),
        "fix_rate": (
            Value(Decimal(len(fixed_in_window)) / Decimal(len(old)), MEASURED)
            if old
            else Value.missing()
        ),
        "median_lifetime_days": _median(lifetimes),
        "undated_closed": undated,
        "window_months": window_months,
    }
