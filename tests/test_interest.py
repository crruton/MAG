"""Спецификация interest-model."""

from datetime import date
from decimal import Decimal

from mag import register
from mag.provenance import ASSUMED, MEASURED, Value

HOUR = Value(Decimal(2190), ASSUMED)


def entry(**kw):
    base = {
        "id": "D",
        "project_id": "p",
        "kind": "hack",
        "title": "t",
        "owner": "o",
        "opened_at": "2026-10-08",
        "principal_rub": 87600,
    }
    base.update(kw)
    return base


SLIDE_8 = [
    {"channel": "C2", "kind": "hours", "hours_per_event": 5, "events_per_month": 4},
    {"channel": "C3", "kind": "risk", "probability": 0.1, "impact_rub": 300000},
    {"channel": "C1", "kind": "rub", "rub_month": 12000},
]


def test_slide_8_interest_from_parts():
    row = register.evaluate(
        [entry(interest_parts=SLIDE_8)], date(2026, 12, 8), {}, hour_price=lambda role: HOUR
    )[0]
    assert row["interest"].amount == Decimal(85800)
    assert {k: v.amount for k, v in row["interest_breakdown"].items()} == {
        "C1": Decimal(12000),
        "C2": Decimal(43800),
        "C3": Decimal("30000.0"),
    }
    assert register.validate([entry(interest_parts=SLIDE_8)]) == []


def test_parts_and_declared_disagree():
    row = register.evaluate(
        [entry(interest_parts=SLIDE_8, interest_rub_month=50000)],
        date(2026, 12, 8),
        {},
        hour_price=lambda role: HOUR,
    )[0]
    assert row["interest"].amount == Decimal(85800)
    assert any("больше чем на 10%" in w for w in row["warnings"])


def test_invalid_part():
    problems = register.validate([entry(interest_parts=[{"channel": "C9", "kind": "magic"}])])
    assert any("kind" in p for p in problems)


def test_calibration():
    costs = {"a": Value(Decimal(12_000), MEASURED), "b": Value(Decimal(8_000), MEASURED)}
    row = register.evaluate(
        [entry(interest_rub_month=40000, opened_at="2026-10-08", task_ids=["a", "b"])],
        date(2026, 12, 8),
        costs,
    )[0]
    assert row["measured_monthly"].amount == Decimal(10_000)
    assert row["calibration_ratio"].amount == Decimal("0.25")
    # Заявленный Interest — допущение, поэтому и отношение — допущение.
    assert row["calibration_ratio"].label == ASSUMED
