"""Спецификации agent-efficiency и register-health."""

from datetime import date
from decimal import Decimal

from mag import analysis, register
from mag.adapters import multica
from mag.provenance import NO_DATA
from mag.snapshot import load_snapshot

from .conftest import make_snapshot
from .test_data import ISSUE, RUNS, USAGE

FP = {
    "id": "p",
    "name": "P",
    "contract": "fixed_price",
    "currency": "RUB",
    "price": 1_000_000,
    "cost_center": "CC",
}


def run(tid, agent, tokens, model="m", **extra):
    return {
        "id": f"{tid}-{agent}",
        "task_id": tid,
        "started_at": "2026-12-01",
        "model": model,
        "input_tokens": tokens,
        "output_tokens": 0,
        "agent": agent,
        **extra,
    }


def task(tid):
    return {
        "id": tid,
        "project_id": "p",
        "title": tid,
        "status": "done",
        "created_at": "2026-12-01",
        "closed_at": "2026-12-02",
    }


def build(tmp_path, data, settings=None):
    snap = load_snapshot(make_snapshot(tmp_path, data))
    return analysis.build(snap, settings or {"drift": {}}, [])


def test_cost_per_closed_task_by_agent(tmp_path):
    # Цена входа в conftest — 1000 ₽ за 1 млн токенов.
    data = {
        "project": [FP],
        "task": [task("a1"), task("a2"), task("b1")],
        "agent_run": [run("a1", "A", 40_000), run("a2", "A", 60_000), run("b1", "B", 90_000)],
    }
    rows = {a["agent"]: a for a in build(tmp_path, data)["agents"]}
    assert rows["A"]["cost_per_closed_task"].amount == Decimal(50)
    assert rows["B"]["cost_per_closed_task"].amount == Decimal(90)


def test_shared_task_is_split_and_estimated(tmp_path):
    data = {
        "project": [FP],
        "task": [task("t")],
        "agent_run": [run("t", "A", 50_000), run("t", "B", 50_000)],
    }
    rows = {a["agent"]: a for a in build(tmp_path, data)["agents"]}
    assert rows["A"]["cost"].amount == Decimal(50) and rows["A"]["cost"].label == "оценка"


def test_multica_takes_agent_name_and_model_from_agent_list():
    responses = {
        ("issue", "list"): {"issues": [ISSUE]},
        ("issue", "usage"): dict(USAGE, cost_usd_ticks=0),
        ("issue", "runs"): [dict(r, agent_id="a1") for r in RUNS],
        ("issue", "pull-requests"): [],
        ("agent", "list"): [{"id": "a1", "name": "mai-reader", "model": "claude-sonnet-5-5"}],
    }
    data = multica.read(
        {"projects": {"mp": "p"}, "model": "fallback"}, None, cli=lambda *a: responses[a[:2]]
    )
    rows = data["agent_run"]
    assert {r["model"] for r in rows} == {"claude-sonnet-5-5"}
    assert {r["agent"] for r in rows} == {"mai-reader"}


def test_cache_hint(tmp_path):
    prices = [
        {
            "kind": "token",
            "key": "m",
            "token_type": "input",
            "rub": 1000,
            "valid_from": "2026-01-01",
        },
        {
            "kind": "token",
            "key": "m",
            "token_type": "cache_read",
            "rub": 100,
            "valid_from": "2026-01-01",
        },
        {
            "kind": "token",
            "key": "m",
            "token_type": "cache_write",
            "rub": 1250,
            "valid_from": "2026-01-01",
        },
    ]
    # Доля чтения 0,7; запись в кэш — большая часть стоимости.
    r = run("t", "A", 10_000, cache_read_tokens=700_000, cache_write_tokens=290_000)
    data = {"project": [FP], "price": prices, "task": [task("t")], "agent_run": [r]}
    agent = build(tmp_path, data)["agents"][0]
    assert agent["cache_hit_ratio"] == Decimal("0.7")
    assert agent["cache_write_share"] > Decimal("0.5")
    assert "плохо переиспользуется" in agent["hint"]


def entry(eid, opened, status="open", closed=None):
    raw = {
        "id": eid,
        "project_id": "p",
        "kind": "drift",
        "title": "t",
        "owner": "o",
        "opened_at": opened,
        "interest_rub_month": 1,
        "principal_rub": 1,
        "status": status,
    }
    if closed:
        raw["closed_at"] = closed
    return raw


def test_fix_rate_within_window():
    rows = register.evaluate(
        [
            entry("1", "2026-06-01", "fixed", "2026-08-01"),
            entry("2", "2026-06-01"),
            entry("3", "2026-07-01"),
            entry("4", "2026-07-15", "accepted"),
        ],
        date(2026, 12, 8),
        {},
    )
    health = register.health(rows, date(2026, 12, 8))
    assert health["fix_rate"].amount == Decimal("0.25")
    assert (health["open"], health["fixed"], health["waivers"]) == (3, 1, 1)


def test_fix_rate_without_old_entries_is_no_data():
    rows = register.evaluate([entry("1", "2026-11-01")], date(2026, 12, 8), {})
    assert register.health(rows, date(2026, 12, 8))["fix_rate"].label == NO_DATA
