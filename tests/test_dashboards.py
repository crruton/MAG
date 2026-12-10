"""Спецификация dashboards: дашборды и оповещения как код."""

import importlib.util
import json
import os
import re

import pytest
import yaml

from mag import analysis, mart
from mag.config import load_workspace
from mag.snapshot import latest_snapshot, load_snapshot

from .conftest import ROOT

spec = importlib.util.spec_from_file_location("build", ROOT / "scripts" / "build_dashboards.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_generated_files_are_up_to_date():
    assert build.main(["--check"]) == 0


def test_four_dashboards_with_unique_panels():
    titles = set()
    for path in build.OUT.glob("*.json"):
        board = json.loads(path.read_text(encoding="utf-8"))
        titles.add(board["title"])
        ids = [p["id"] for p in board["panels"]]
        assert len(ids) == len(set(ids)), path.name
        for item in board["panels"]:
            assert item["targets"], item["title"]
    assert titles == {
        "MAG · Портфель",
        "MAG · Проект",
        "MAG · Реестр дрейфов",
        "MAG · Здоровье",
        "MAG · Агенты",
    }


def test_no_plugins_only_standard_panels():
    standard = {"stat", "table", "timeseries", "piechart", "barchart", "logs"}
    for path in build.OUT.glob("*.json"):
        board = json.loads(path.read_text(encoding="utf-8"))
        assert {p["type"] for p in board["panels"]} <= standard


def test_alert_rules_cover_spec():
    doc = yaml.safe_load(build.ALERTS.read_text(encoding="utf-8"))
    uids = {r["uid"] for g in doc["groups"] for r in g["rules"]}
    assert {
        "mag-drift-two-weeks",
        "mag-mlr-high",
        "mag-waiver-expired",
        "mag-hack-cheaper-to-fix",
        "mag-data-stale",
        "mag-run-failed",
        "mag-source-down",
        "mag-missing-price",
        "mag-margin-below-target",
    } <= uids


def all_queries():
    for path in sorted(build.OUT.glob("*.json")):
        board = json.loads(path.read_text(encoding="utf-8"))
        for item in board["panels"]:
            for target in item["targets"]:
                if "rawSql" in target:
                    yield f"{path.stem}: {item['title']}", target["rawSql"]
        for var in board["templating"]["list"]:
            if var.get("type") == "query":
                yield f"{path.stem}: переменная {var['name']}", var["query"]
    for kind, _title, query, *_ in build.ALERT_RULES:
        yield f"оповещение {kind}", query


# В примере нет предупреждений, поэтому эта панель пустая законно.
MAY_BE_EMPTY = {"portfolio: Предупреждения снимка"}


def substitute(sql: str, snapshot: str) -> str:
    sql = sql.replace("${snapshot}", snapshot).replace("${project}", "alpha")
    sql = sql.replace("${workspace}", "default")
    assert not re.search(r"\$\{?\w", sql), sql
    return sql


@pytest.mark.skipif(not os.environ.get("MAG_TEST_DSN"), reason="нужен PostgreSQL (MAG_TEST_DSN)")
def test_every_query_runs_on_mart(tmp_path):
    import psycopg

    ws = load_workspace(ROOT / "examples" / "workspace")
    snap = load_snapshot(latest_snapshot(ws.snapshots))
    model = analysis.build(snap, ws.settings, ws.drifts)
    runs = [
        {
            "run_id": "t1",
            "command": "snapshot",
            "started_at": "2026-12-08T06:00:00+00:00",
            "finished_at": "2026-12-08T06:01:00+00:00",
            "duration_ms": 60000,
            "result": "ok",
            "records": 1,
            "error": None,
            "sources": {"manual": {"status": "ok", "type": "manual", "records": 1}},
        }
    ]
    dsn = os.environ["MAG_TEST_DSN"]
    mart.publish(model, runs, dsn)
    failures, empty = [], []
    with psycopg.connect(dsn) as conn:
        for name, query in all_queries():
            with conn.cursor() as cur:
                try:
                    cur.execute(substitute(query, model["snapshot_date"]))
                    may_be_empty = name.startswith("оповещение") or name in MAY_BE_EMPTY
                    if not cur.fetchall() and not may_be_empty:
                        empty.append(name)
                except psycopg.Error as exc:
                    failures.append(f"{name}: {exc}")
                    conn.rollback()
    assert failures == []
    assert empty == []
