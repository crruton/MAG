"""Спецификации observability, finops-connectors, dashboards и сквозной CLI."""

import csv
import json
import logging
import os
from datetime import date
from decimal import Decimal

import pytest

from mag import analysis, logs, mart
from mag.cli import main
from mag.config import load_workspace
from mag.finops import deliver, focus
from mag.snapshot import latest_snapshot, load_snapshot


def test_mask_secrets():
    text = (
        "connect postgres://mag:s3cr3t@db:5432/mag failed; token=abc123 "
        "Authorization: Bearer xyz.789 ghp_" + "a" * 36
    )
    masked = logs.mask(text)
    for secret in ("s3cr3t", "abc123", "xyz.789", "a" * 36):
        assert secret not in masked


def test_json_log_line_and_run_journal(tmp_path, capsys):
    with logs.configure("snapshot", tmp_path) as run:
        logging.getLogger("mag").error(
            "источник недоступен",
            extra={"source": "multica", "event": "source_unavailable", "error": "password=hunter2"},
        )
        run.source("multica", "unavailable", reason="password=hunter2")
        run.finish("error", "boom")
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    first = lines[0]
    assert first["level"] == "error" and first["source"] == "multica"
    assert first["run_id"] == run.run_id and "hunter2" not in json.dumps(lines)
    journal = logs.read_runs(tmp_path)
    assert journal[0]["result"] == "error"
    assert journal[0]["sources"]["multica"]["status"] == "unavailable"
    assert "hunter2" not in json.dumps(journal)


def test_no_otlp_without_env(monkeypatch, tmp_path):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    with logs.configure("t", tmp_path) as run:
        assert run.otlp is None
        run.finish("ok")


def test_otlp_export_sends_logs_and_metrics(monkeypatch, tmp_path):
    import http.server
    import threading

    received = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received[self.path] = json.loads(body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", f"http://127.0.0.1:{server.server_port}")
    try:
        with logs.configure("snapshot", tmp_path) as run:
            logging.getLogger("mag").error("сбой", extra={"error": "token=supersecret"})
            run.records = 5
            run.finish("ok")
    finally:
        server.shutdown()
    records = received["/v1/logs"]["resourceLogs"][0]["scopeLogs"][0]["logRecords"]
    assert {r["severityText"] for r in records} >= {"ERROR", "INFO"}
    assert "supersecret" not in json.dumps(received)
    metrics = received["/v1/metrics"]["resourceMetrics"][0]["scopeMetrics"][0]["metrics"]
    assert {m["name"] for m in metrics} == {"mag_runs", "mag_run_duration_ms", "mag_run_records"}


def test_otlp_failure_does_not_break_command(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")
    with logs.configure("t", tmp_path) as run:
        run.finish("ok")
    assert "otlp_failed" in capsys.readouterr().err


def _example(example_ws):
    ws = load_workspace(example_ws)
    snap = load_snapshot(latest_snapshot(ws.snapshots))
    return ws, snap, analysis.build(snap, ws.settings, ws.drifts)


def test_focus_export_matches_report(example_ws):
    ws, snap, model = _example(example_ws)
    rows = focus.export_rows(snap, date(2026, 1, 1), date(2026, 12, 31))
    assert focus.validate_rows(rows) == []
    exported = sum(Decimal(r["BilledCost"]) for r in rows)
    expected = sum(p["costs"]["tokens"].amount + p["costs"]["ci"].amount for p in model["projects"])
    assert abs(exported - expected) < Decimal("0.01")
    tags = json.loads(rows[0]["Tags"])
    assert {"project", "cost_center", "task"} <= tags.keys()


def test_focus_validation_catches_errors():
    bad = {c: "" for c in focus.COLUMNS}
    bad.update(BilledCost="x", ChargeCategory="Nope", Tags="[1]")
    problems = focus.validate_rows([bad])
    assert any("BilledCost" in p for p in problems)
    assert any("ChargeCategory" in p for p in problems)
    assert any("Tags" in p for p in problems)


def test_units_have_labels(example_ws):
    _, _, model = _example(example_ws)
    rows = focus.unit_rows(model)
    assert {r["metric"] for r in rows} >= {"cost_per_closed_task", "mlr", "open_drift_interest"}
    assert all(r["label"] for r in rows)


def test_focus_import_allocates_and_keeps_unallocated(tmp_path):
    bill = tmp_path / "bill.csv"
    with bill.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "ChargePeriodStart",
                "EffectiveCost",
                "ServiceCategory",
                "ServiceName",
                "Tags",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "ChargePeriodStart": "2026-12-01T00:00:00Z",
                "EffectiveCost": "100",
                "ServiceCategory": "Developer Tools",
                "ServiceName": "runners",
                "Tags": json.dumps({"project": "grp-alpha"}),
            }
        )
        writer.writerow(
            {
                "ChargePeriodStart": "2026-12-01T00:00:00Z",
                "EffectiveCost": "7",
                "ServiceCategory": "Compute",
                "ServiceName": "vm",
                "Tags": "{}",
            }
        )
    rules = [{"match": {"ServiceCategory": "Developer Tools"}, "category": "ci"}]
    rows, unallocated = focus.import_rows(bill, rules, {"grp-alpha": "alpha"})
    assert rows[0]["project_id"] == "alpha" and rows[0]["category"] == "ci"
    assert rows[1]["project_id"] == "unallocated"
    assert unallocated == Decimal(7)


def test_s3_target_parsing_and_upload(tmp_path):
    assert deliver.parse_target("s3://bucket/a/b") == ("bucket", "a/b")
    with pytest.raises(ValueError):
        deliver.parse_target("bucket/a")

    class Client:
        calls = []

        def head_bucket(self, Bucket):  # noqa: N803 — имя параметра из boto3
            raise RuntimeError("нет bucket")

        def create_bucket(self, Bucket):  # noqa: N803
            self.calls.append(("create", Bucket))

        def upload_file(self, path, bucket, key):
            self.calls.append((bucket, key))

    file = tmp_path / "x.csv"
    file.write_text("a", encoding="utf-8")
    assert deliver.upload([file], "s3://b/p", client=Client()) == ["s3://b/p/x.csv"]


def test_mart_rows_cover_every_table(example_ws):
    _, _, model = _example(example_ws)
    rows = mart.rows(model)
    assert rows["fact_project_margin"] and rows["fact_task_cost"] and rows["fact_week"]
    assert len(rows["fact_drift_entry"]) == 5
    assert rows["fact_agent"] and rows["fact_register_health"]


def test_cli_end_to_end(example_ws, capsys):
    ws = str(example_ws)
    assert main(["report", "-w", ws]) == 0
    assert main(["export", "focus", "-w", ws, "--from", "2026-10-01"]) == 0
    assert main(["export", "units", "-w", ws]) == 0
    bill = example_ws / "bill.csv"
    bill.write_text(
        "ChargePeriodStart,EffectiveCost,ServiceCategory,ServiceName,Tags\n"
        '2026-12-01T00:00:00Z,500,Developer Tools,runners,"{""project"": ""alpha""}"\n',
        encoding="utf-8",
    )
    assert main(["import", "focus", "-w", ws, str(bill)]) == 0
    finance = example_ws / "fin.csv"
    finance.write_text("id,price,cost_center\nalpha,13000000,CC-9\n", encoding="utf-8")
    assert main(["import", "finance", "-w", ws, str(finance), "--kind", "projects"]) == 0
    assert main(["snapshot", "-w", ws, "--date", "20261209"]) == 0
    assert main(["report", "-w", ws]) == 0
    text = (example_ws / "out" / "mag-20261209.md").read_text(encoding="utf-8")
    assert "13 000 000 ₽ (измерено)" in text
    assert "500 ₽ (измерено)" in text
    journal = logs.read_runs(example_ws / "logs")
    assert [r["result"] for r in journal].count("ok") == len(journal)
    assert main(["publish", "-w", ws, "--dsn-env", "MAG_TEST_NO_SUCH_ENV"]) == 1


@pytest.mark.skipif(not os.environ.get("MAG_TEST_DSN"), reason="нужен PostgreSQL (MAG_TEST_DSN)")
def test_publish_is_idempotent_and_refuses_newer_schema(example_ws):
    import psycopg

    _, _, model = _example(example_ws)
    dsn = os.environ["MAG_TEST_DSN"]
    mart.publish(model, [], dsn)
    mart.publish(model, [], dsn)
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select count(*) from mag.fact_project_margin where snapshot_date = %s",
            (model["snapshot_date"],),
        )
        assert cur.fetchone()[0] == 2
        cur.execute("insert into mag.schema_version (version) values (999)")
        conn.commit()
    try:
        with pytest.raises(mart.MartError, match="999"):
            mart.publish(model, [], dsn)
    finally:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            cur.execute("delete from mag.schema_version where version = 999")
            conn.commit()


@pytest.mark.skipif(not os.environ.get("MAG_TEST_DSN"), reason="нужен PostgreSQL (MAG_TEST_DSN)")
def test_two_workspaces_same_date_do_not_overwrite(example_ws):
    import psycopg

    _, _, model = _example(example_ws)
    dsn = os.environ["MAG_TEST_DSN"]
    mart.publish(model, [], dsn, workspace="ws-a")
    mart.publish(model, [], dsn, workspace="ws-b")
    mart.publish(model, [], dsn, workspace="ws-a")
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute(
            "select workspace, count(*) from mag.fact_project_margin "
            "where snapshot_date = %s and workspace in ('ws-a', 'ws-b') group by 1 order by 1",
            (model["snapshot_date"],),
        )
        assert cur.fetchall() == [("ws-a", 2), ("ws-b", 2)]
