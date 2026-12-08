"""Спецификации margin-forecast и agent-waste."""

from decimal import Decimal

from mag import analysis
from mag.provenance import ASSUMED, ESTIMATED, MEASURED, NO_DATA
from mag.snapshot import load_snapshot

from .conftest import make_snapshot

FP = {
    "id": "p",
    "name": "P",
    "contract": "fixed_price",
    "currency": "RUB",
    "price": 10_000_000,
    "started_at": "2026-10-01",
    "cost_center": "CC",
}


def build(tmp_path, data):
    snap = load_snapshot(make_snapshot(tmp_path, data))
    return analysis.build(snap, {"drift": {}}, [])["projects"][0]


def weekly_logs(total_rub: int, weeks: int = 4):
    # Цена часа в conftest — 1000 ₽: часы = рубли / 1000, по одной записи в неделю.
    days = ["2026-11-12", "2026-11-19", "2026-11-26", "2026-12-03"][:weeks]
    hours = total_rub / 1000 / len(days)
    return [{"project_id": "p", "person": "x", "date": d, "hours": hours} for d in days]


def test_run_rate_etc(tmp_path):
    # Снимок 08.12.2026, договор до 16.02.2027: ровно 10 недель.
    p = build(
        tmp_path, {"project": [dict(FP, ends_at="2027-02-16")], "worklog": weekly_logs(400_000)}
    )
    etc = p["etc_options"]["run_rate"]
    assert etc.amount == Decimal(1_000_000)
    assert etc.label == ASSUMED  # цена часа введена человеком — метка слабее «оценки»
    assert p["etc_method"] == "run_rate" and p["etc"].amount == Decimal(1_000_000)


def test_run_rate_without_end_date_is_no_data(tmp_path):
    p = build(tmp_path, {"project": [FP], "worklog": weekly_logs(400_000)})
    assert p["etc_options"]["run_rate"].label == NO_DATA


def _task(tid, status, closed=None, hours=0):
    task = {
        "id": tid,
        "project_id": "p",
        "title": tid,
        "status": status,
        "created_at": "2026-11-20",
        "closed_at": closed,
    }
    log = {"project_id": "p", "person": "x", "date": "2026-11-21", "task_id": tid, "hours": hours}
    return task, log


def test_tasks_etc_uses_median(tmp_path):
    rows = [_task(f"c{i}", "done", "2026-12-01", h) for i, h in enumerate([20, 25, 90])]
    rows += [_task(f"o{i}", "todo") for i in range(12)]
    p = build(
        tmp_path,
        {
            "project": [FP],
            "task": [t for t, _ in rows],
            "worklog": [log for _, log in rows if log["hours"]],
        },
    )
    etc = p["etc_options"]["tasks"]
    assert etc.amount == Decimal(300_000) and etc.label == ESTIMATED


def test_manual_is_default_when_etc_given_and_all_options_shown(tmp_path):
    p = build(
        tmp_path,
        {
            "project": [dict(FP, etc_rub=500_000, ends_at="2027-02-16")],
            "worklog": weekly_logs(400_000),
        },
    )
    assert p["etc_method"] == "manual" and p["etc"].amount == Decimal(500_000)
    assert p["etc_options"]["run_rate"].amount == Decimal(1_000_000)


def test_etc_method_override(tmp_path):
    p = build(
        tmp_path,
        {
            "project": [dict(FP, etc_rub=500_000, ends_at="2027-02-16", etc_method="run_rate")],
            "worklog": weekly_logs(400_000),
        },
    )
    assert p["etc"].amount == Decimal(1_000_000)


def test_what_if(tmp_path):
    p = build(
        tmp_path,
        {
            "project": [dict(FP, etc_rub=2_000_000)],
            "worklog": [{"project_id": "p", "person": "x", "date": "2026-11-01", "hours": 6000}],
        },
    )
    assert p["margin_x1_5"].amount == Decimal(1_000_000)
    assert p["margin_x1_2"].amount == Decimal(1_600_000)


def test_below_target(tmp_path):
    tm = {
        "id": "p",
        "name": "T",
        "contract": "tm",
        "currency": "RUB",
        "cost_center": "C",
        "client_rate_per_hour": 1000,
        "target_margin": 0.30,
    }
    p = build(
        tmp_path,
        {
            "project": [tm],
            "worklog": [{"project_id": "p", "person": "x", "date": "2026-12-01", "hours": 100}],
        },
    )
    # выручка 100 000, себестоимость часа 1000 → маржа 0 % < 30 %
    assert p["below_target"] is True and p["target_margin"] == Decimal("0.30")


def _runs(task_tokens, statuses, aggregate=False):
    task = {
        "id": "t",
        "project_id": "p",
        "title": "t",
        "status": "done",
        "created_at": "2026-12-01",
        "closed_at": "2026-12-02",
    }
    runs = []
    for i, (tokens, status) in enumerate(zip(task_tokens, statuses, strict=True)):
        runs.append(
            {
                "id": f"r{i}",
                "task_id": "t",
                "started_at": "2026-12-01",
                "model": "m",
                "input_tokens": tokens,
                "output_tokens": 0,
                "status": status,
                "is_rerun": i > 0,
            }
        )
    if aggregate:
        runs.append(
            {
                "id": "agg",
                "task_id": "t",
                "started_at": "2026-12-01",
                "model": "m",
                "input_tokens": 90_000,
                "output_tokens": 0,
                "is_aggregate": True,
            }
        )
    return {"project": [FP], "task": [task], "agent_run": runs}


def test_waste_measured_per_run(tmp_path):
    # Цена входа в conftest — 1000 ₽ за 1 млн: 300 000 токенов = 300 ₽.
    p = build(tmp_path, _runs([300_000, 200_000], ["failed", "completed"]))
    assert p["waste"].amount == Decimal(300) and p["waste"].label == MEASURED
    assert p["failed_runs"] == 1 and p["failed_share"].amount == Decimal("0.5")


def test_waste_estimated_from_task_total(tmp_path):
    p = build(tmp_path, _runs([0, 0, 0], ["failed", "completed", "completed"], aggregate=True))
    assert p["waste"].amount == Decimal(30) and p["waste"].label == ESTIMATED


def test_run_rate_for_project_started_inside_window(tmp_path):
    # Договор с 25.11.2026: за 2 недели до снимка потрачено 200 000 → 100 000 в неделю.
    logs = [
        {"project_id": "p", "person": "x", "date": d, "hours": 100}
        for d in ("2026-11-26", "2026-12-03")
    ]
    p = build(
        tmp_path,
        {"project": [dict(FP, started_at="2026-11-25", ends_at="2027-02-16")], "worklog": logs},
    )
    assert p["etc_options"]["run_rate"].amount == Decimal(1_000_000)
