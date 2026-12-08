"""Спецификации margin-report и drift-register."""

from datetime import date
from decimal import Decimal

from mag import analysis, register, report
from mag.provenance import ASSUMED, ESTIMATED, MEASURED, NO_DATA, Value, weakest
from mag.snapshot import load_snapshot

from .conftest import make_snapshot

FP = {
    "id": "p",
    "name": "P",
    "contract": "fixed_price",
    "currency": "RUB",
    "price": 10_000_000,
    "etc_rub": 2_500_000,
    "started_at": "2026-10-01",
    "ends_at": "2027-03-31",
    "cost_center": "CC",
}


def build(tmp_path, data, drifts=None, settings=None, sources=None):
    snap = load_snapshot(make_snapshot(tmp_path, data, sources=sources))
    return analysis.build(snap, settings or {"drift": {}}, drifts or [])


def test_weakest_label():
    assert weakest(MEASURED, ESTIMATED, ASSUMED) == ASSUMED
    assert (Value(Decimal(1), MEASURED) + Value(Decimal(1), ESTIMATED)).label == ESTIMATED
    assert not (Value(Decimal(1)) + Value.missing()).known


def test_fixed_price_forecast(tmp_path):
    model = build(
        tmp_path,
        {
            "project": [FP],
            "worklog": [{"project_id": "p", "person": "x", "date": "2026-11-01", "hours": 6000}],
        },
    )
    p = model["projects"][0]
    assert p["actual"].amount == Decimal(6_000_000)
    assert p["margin"].amount == Decimal(1_500_000)
    assert p["margin_pct"].amount == Decimal("0.15")
    assert p["margin"].label == ASSUMED


def test_price_change_by_date(tmp_path):
    prices = [
        {"kind": "hour", "key": "default", "rub": 100, "valid_from": "2026-01-01"},
        {"kind": "hour", "key": "default", "rub": 200, "valid_from": "2026-12-01"},
    ]
    model = build(
        tmp_path,
        {
            "project": [FP],
            "price": prices,
            "worklog": [
                {"project_id": "p", "person": "x", "date": "2026-11-30", "hours": 1},
                {"project_id": "p", "person": "x", "date": "2026-12-01", "hours": 1},
            ],
        },
    )
    assert model["projects"][0]["costs"]["people"].amount == Decimal(300)


def test_model_without_price_warns_and_is_excluded(tmp_path):
    model = build(
        tmp_path,
        {
            "project": [FP],
            "task": [
                {
                    "id": "t",
                    "project_id": "p",
                    "title": "t",
                    "status": "done",
                    "created_at": "2026-12-01",
                }
            ],
            "agent_run": [
                {
                    "id": "r",
                    "task_id": "t",
                    "started_at": "2026-12-01",
                    "model": "unknown-model",
                    "input_tokens": 10,
                    "output_tokens": 1,
                }
            ],
        },
    )
    assert any("unknown-model" in w and "1 записей" in w for w in model["warnings"])
    assert model["projects"][0]["costs"]["tokens"].amount == 0


def test_hour_price_by_role_with_default(tmp_path):
    prices = [
        {"kind": "hour", "key": "default", "rub": 100, "valid_from": "2026-01-01"},
        {"kind": "hour", "key": "dev", "rub": 300, "valid_from": "2026-01-01"},
    ]
    model = build(
        tmp_path,
        {
            "project": [FP],
            "price": prices,
            "worklog": [
                {"project_id": "p", "person": "x", "date": "2026-12-01", "hours": 1, "role": "qa"},
                {"project_id": "p", "person": "x", "date": "2026-12-01", "hours": 1, "role": "dev"},
            ],
        },
    )
    assert model["projects"][0]["costs"]["people"].amount == Decimal(400)


def test_no_hour_price_warns(tmp_path):
    model = build(
        tmp_path,
        {
            "project": [FP],
            "price": [],
            "worklog": [{"project_id": "p", "person": "x", "date": "2026-12-01", "hours": 3}],
        },
    )
    assert any("роль «default»" in w for w in model["warnings"])


def test_unavailable_ci_source_is_no_data_not_zero(tmp_path):
    model = build(
        tmp_path,
        {"project": [FP]},
        sources={"ci": {"status": "unavailable", "type": "ci_postgres", "reason": "timeout"}},
    )
    p = model["projects"][0]
    assert p["costs"]["ci"].label == NO_DATA
    assert report.rub(p["costs"]["ci"]) == NO_DATA
    assert any("недоступен" in w for w in model["warnings"])


def test_tm_pass_through_not_subtracted(tmp_path):
    tm = {
        "id": "t",
        "name": "T",
        "contract": "tm",
        "currency": "RUB",
        "client_rate_per_hour": 3000,
        "pass_through_agent_costs": True,
        "cost_center": "CC",
    }
    model = build(
        tmp_path,
        {
            "project": [tm],
            "worklog": [
                {"project_id": "t", "person": "x", "date": "2026-12-01", "hours": 10},
                {
                    "project_id": "t",
                    "person": "x",
                    "date": "2026-12-02",
                    "hours": 2,
                    "billable": False,
                },
            ],
            "ci_job": [
                {"id": "j", "project_id": "t", "started_at": "2026-12-01", "duration_s": 600}
            ],
        },
    )
    p = model["projects"][0]
    assert p["revenue"].amount == Decimal(30_000)
    assert p["margin"].amount == Decimal(30_000 - 12_000)
    assert p["pass_through"].amount == Decimal(20)
    assert p["write_off_risk"].amount == Decimal(6_000)


def _tasks(n, start_day, cost_hours, prefix):
    tasks, logs = [], []
    for i in range(n):
        day = start_day + i % 14
        tid = f"{prefix}{i}"
        tasks.append(
            {
                "id": tid,
                "project_id": "p",
                "title": tid,
                "status": "done",
                "created_at": f"2026-11-{day:02d}",
                "closed_at": f"2026-11-{day:02d}",
            }
        )
        logs.append(
            {
                "project_id": "p",
                "person": "x",
                "date": f"2026-11-{day:02d}",
                "task_id": tid,
                "hours": cost_hours,
            }
        )
    return tasks, logs


def test_envelope_flags_spike(tmp_path):
    base_t, base_l = _tasks(20, 1, 1, "b")  # закрыты 1–14.11, база 27.10–24.11
    spike = [
        {
            "id": "s",
            "project_id": "p",
            "title": "s",
            "status": "done",
            "created_at": "2026-12-01",
            "closed_at": "2026-12-01",
        }
    ]
    spike_log = [
        {"project_id": "p", "person": "x", "date": "2026-12-01", "task_id": "s", "hours": 5}
    ]
    model = build(
        tmp_path, {"project": [FP], "task": base_t + spike, "worklog": base_l + spike_log}
    )
    drift = model["projects"][0]["drift"]
    assert drift["envelope"] == Decimal(1000)
    assert drift["drift_tasks"] == ["s"]


def test_small_sample_has_no_verdict(tmp_path):
    base_t, base_l = _tasks(8, 1, 1, "b")
    model = build(tmp_path, {"project": [FP], "task": base_t, "worklog": base_l})
    drift = model["projects"][0]["drift"]
    assert drift["envelope"] is None
    assert "мало данных" in drift["note"]


def entry(**kw):
    base = {
        "id": "D",
        "project_id": "p",
        "kind": "hack",
        "title": "t",
        "owner": "o",
        "opened_at": "2026-10-08",
        "interest_rub_month": 85800,
        "principal_rub": 87600,
    }
    base.update(kw)
    return base


def test_slide_12_hack():
    row = register.evaluate([entry()], date(2026, 12, 8), {})[0]
    assert row["payback_months"].rounded() == Decimal("1.02")
    assert row["accrued"].amount == Decimal(171_600)
    assert row["accrued"].amount - row["principal"].amount == Decimal(84_000)
    assert row["cheaper_to_fix"] is True


def test_expired_entry():
    row = register.evaluate(
        [entry(expires_at="2026-12-07", status="accepted")], date(2026, 12, 8), {}
    )[0]
    assert row["expired"] is True


def test_incomplete_entry():
    problems = register.validate([{"id": "D-9", "project_id": "p"}])
    assert any("D-9" in p and "owner" in p for p in problems)


def test_measured_cost_link():
    costs = {"a": Value(Decimal(40_000)), "b": Value(Decimal(25_000))}
    row = register.evaluate([entry(task_ids=["a", "b"])], date(2026, 12, 8), costs)[0]
    assert row["measured_cost"].amount == Decimal(65_000)
    assert row["measured_tasks"] == 2


def test_severity_slide_18():
    row = register.evaluate(
        [entry(breadth=3, exposure=4, irreversibility=3)], date(2026, 12, 8), {}
    )[0]
    assert (row["severity"], row["severity_band"]) == (36, "высокая")


def test_mlr_tm(tmp_path):
    tm = {
        "id": "p",
        "name": "T",
        "contract": "tm",
        "currency": "RUB",
        "client_rate_per_hour": 1000,
        "cost_center": "CC",
    }
    model = build(
        tmp_path,
        {
            "project": [tm],
            "worklog": [{"project_id": "p", "person": "x", "date": "2026-11-15", "hours": 10_000}],
        },
        drifts=[entry(interest_rub_month=350_000, kind="drift")],
    )
    assert model["projects"][0]["mlr"].amount == Decimal("0.035")
    assert model["projects"][0]["mlr"].label == ASSUMED


def test_mlr_fixed_price(tmp_path):
    fp = dict(FP, price=12_000_000)
    model = build(
        tmp_path, {"project": [fp]}, drifts=[entry(interest_rub_month=100_000, kind="drift")]
    )
    assert model["projects"][0]["monthly_revenue"].amount == Decimal(2_000_000)
    assert model["projects"][0]["mlr"].amount == Decimal("0.05")


def test_mlr_fixed_price_without_dates_is_no_data(tmp_path):
    fp = {k: v for k, v in FP.items() if k not in ("started_at", "ends_at")}
    model = build(tmp_path, {"project": [fp]}, drifts=[entry(kind="drift")])
    assert model["projects"][0]["mlr"].label == NO_DATA


def test_aggregate_runs_have_no_rerun_share(tmp_path):
    model = build(
        tmp_path,
        {
            "project": [FP],
            "task": [
                {
                    "id": "t",
                    "project_id": "p",
                    "title": "t",
                    "status": "done",
                    "created_at": "2026-12-01",
                    "closed_at": "2026-12-02",
                }
            ],
            "agent_run": [
                {
                    "id": "a",
                    "task_id": "t",
                    "started_at": "2026-12-01",
                    "model": "m",
                    "input_tokens": 1,
                    "output_tokens": 1,
                    "is_aggregate": True,
                }
            ],
        },
    )
    assert model["tasks"][0]["reruns"] is None
    assert not model["projects"][0]["drift"]["rerun_share"]["eval"].known


def test_html_has_no_external_requests(tmp_path):
    model = build(tmp_path, {"project": [FP]})
    page = report.to_html(model)
    for needle in ("<script", "src=", "href=", "@import", "url("):
        assert needle not in page


def test_provider_cost_converted_by_fx_and_reruns_from_run_rows(tmp_path):
    from mag.adapters import multica

    from .test_data import multica_cli

    data = multica.read({"projects": {"mp": "p"}, "model": "m"}, None, cli=multica_cli())
    prices = [
        {"kind": "fx", "key": "USD", "rub": 90, "valid_from": "2026-01-01"},
        {
            "kind": "token",
            "key": "m",
            "token_type": "input",
            "rub": 100,
            "valid_from": "2026-01-01",
        },
        {
            "kind": "token",
            "key": "m",
            "token_type": "output",
            "rub": 1000,
            "valid_from": "2026-01-01",
        },
    ]
    model = build(tmp_path, {"project": [FP], "price": prices, **data})
    task = model["tasks"][0]
    # 2,5 USD × 90 + 0,4 млн × 100 + 0,05 млн × 1000 = 225 + 40 + 50
    assert task["channels"]["tokens"].amount == Decimal(315)
    assert task["runs"] == 2 and task["reruns"] == 1


def test_missing_fx_rate_warns(tmp_path):
    run = {
        "id": "r",
        "task_id": "t",
        "started_at": "2026-12-01",
        "model": "provider-priced",
        "input_tokens": 0,
        "output_tokens": 0,
        "cost_usd": 1,
        "is_aggregate": True,
    }
    model = build(
        tmp_path,
        {
            "project": [FP],
            "task": [
                {
                    "id": "t",
                    "project_id": "p",
                    "title": "t",
                    "status": "done",
                    "created_at": "2026-12-01",
                }
            ],
            "agent_run": [run],
        },
    )
    assert any("курс «USD»" in w for w in model["warnings"])
