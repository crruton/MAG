"""Спецификация canonical-data."""

import json
import logging

import pytest

from mag.adapters import multica, run_sources
from mag.config import ConfigError, find_secrets, load_workspace
from mag.logs import Run
from mag.pseudonym import Pseudonymizer
from mag.schema import ValidationError
from mag.snapshot import load_snapshot, write_snapshot

from .conftest import make_snapshot


def test_missing_required_field_names_file_line_field(tmp_path):
    path = make_snapshot(tmp_path, {})
    (path / "agent_run.jsonl").write_text(
        json.dumps(
            {
                "id": "r1",
                "task_id": "t",
                "started_at": "2026-12-01",
                "model": "m",
                "input_tokens": 1,
                "output_tokens": 1,
            }
        )
        + "\n"
        + json.dumps(
            {
                "id": "r2",
                "task_id": "t",
                "started_at": "2026-12-01",
                "input_tokens": 1,
                "output_tokens": 1,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValidationError) as exc:
        load_snapshot(path)
    assert "agent_run.jsonl:2: нет обязательного поля «model»" in exc.value.problems


def test_unknown_field_is_kept(tmp_path):
    path = make_snapshot(
        tmp_path,
        {
            "task": [
                {
                    "id": "t",
                    "project_id": "p",
                    "title": "x",
                    "status": "done",
                    "created_at": "2026-12-01",
                    "extra": 7,
                }
            ]
        },
    )
    assert load_snapshot(path).data["task"][0]["extra"] == 7


def test_csv_equals_jsonl(tmp_path):
    row = {
        "project_id": "p",
        "person": "person-1",
        "date": "2026-12-01",
        "hours": "2",
        "billable": "true",
    }
    jsonl = make_snapshot(tmp_path / "a", {"worklog": [row]})
    csv_snap = make_snapshot(tmp_path / "b", {})
    (csv_snap / "worklog.csv").write_text(
        "project_id,person,date,hours,billable\np,person-1,2026-12-01,2,true\n", encoding="utf-8"
    )
    assert load_snapshot(jsonl).data["worklog"] == load_snapshot(csv_snap).data["worklog"]


def test_old_snapshot_is_not_changed(tmp_path):
    first = write_snapshot(tmp_path, "20261201", {"task": []}, {})
    before = (first / "manifest.json").read_text(encoding="utf-8")
    write_snapshot(tmp_path, "20261208", {"task": []}, {})
    assert (first / "manifest.json").read_text(encoding="utf-8") == before


def test_newer_schema_is_refused(tmp_path):
    path = make_snapshot(tmp_path, {})
    manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
    manifest["schema_version"] = 99
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_snapshot(path)


def test_secret_in_config_is_rejected(tmp_path):
    (tmp_path / "mag.yaml").write_text(
        "sources:\n  ci:\n    dsn: postgres://u:p@h/db\n", encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="переменные окружения"):
        load_workspace(tmp_path)


def test_env_reference_and_token_type_are_allowed():
    assert find_secrets({"dsn_env": "MAG_CI_DSN", "token_type": "input"}) == []


def test_source_failure_marks_unavailable(tmp_path, caplog):
    (tmp_path / "mag.yaml").write_text(
        "sources:\n  ci:\n    type: ci_postgres\n    dsn_env: MAG_TEST_NO_SUCH_ENV\n",
        encoding="utf-8",
    )
    ws = load_workspace(tmp_path)
    run = Run("snapshot", None)
    with caplog.at_level(logging.ERROR, logger="mag"):
        run_sources(ws, run, Pseudonymizer(tmp_path / ".mag"))
    assert run.sources["ci"]["status"] == "unavailable"
    assert "MAG_TEST_NO_SUCH_ENV" in run.sources["ci"]["reason"]
    assert run.sources["manual"]["status"] == "ok"


def test_pseudonyms_are_stable_and_hide_names(tmp_path):
    first = Pseudonymizer(tmp_path)
    alias = first("Иван Петров")
    first.save()
    assert alias.startswith("person-") and "Иван" not in alias
    assert Pseudonymizer(tmp_path)("иван петров ") == alias


# Ответы CLI в форме из исходного кода Multica (cmd_issue.go, daemon.go, github.go).
ISSUE = {
    "id": "uuid-1",
    "identifier": "MAI-12",
    "title": "Отчёт",
    "status": "done",
    "created_at": "2026-12-01T09:00:00Z",
    "updated_at": "2026-12-03T18:00:00Z",
}
USAGE = {
    "total_input_tokens": 1_000_000,
    "total_output_tokens": 200_000,
    "total_cache_read_tokens": 3_000_000,
    "total_cache_write_tokens": 100_000,
    "cost_usd_ticks": 25_000_000_000,
    "uncosted_input_tokens": 400_000,
    "uncosted_output_tokens": 50_000,
    "uncosted_cache_read_tokens": 0,
    "uncosted_cache_write_tokens": 0,
    "task_count": 2,
}
RUNS = [
    {
        "id": "t2",
        "agent_id": "a1",
        "status": "completed",
        "attempt": 1,
        "created_at": "2026-12-02T10:00:00Z",
        "started_at": "2026-12-02T10:00:05Z",
    },
    {
        "id": "t1",
        "agent_id": "a1",
        "status": "failed",
        "attempt": 1,
        "created_at": "2026-12-01T10:00:00Z",
        "started_at": "2026-12-01T10:00:05Z",
    },
]
PRS = [
    {
        "id": "p",
        "number": 7,
        "html_url": "https://git/7",
        "state": "merged",
        "pr_created_at": "2026-12-02T12:00:00Z",
        "merged_at": "2026-12-03T17:00:00Z",
    }
]


def multica_cli(issues=(ISSUE,), usage=USAGE, runs=RUNS, prs=PRS):
    responses = {
        ("issue", "list"): {"issues": list(issues)},
        ("issue", "usage"): usage,
        ("issue", "runs"): runs,
        ("issue", "pull-requests"): prs,
    }
    return lambda *args: responses[args[:2]]


def test_multica_real_format():
    data = multica.read({"projects": {"mp": "p"}, "model": "m"}, None, cli=multica_cli())
    task = data["task"][0]
    assert task["id"] == "MAI-12" and task["closed_at"] == "2026-12-03T18:00:00Z"
    rows = {r["id"]: r for r in data["agent_run"]}
    provider = rows["MAI-12:provider-cost"]
    assert provider["cost_usd"] == 2.5 and provider["input_tokens"] == 600_000
    priced = rows["MAI-12:tokens"]
    assert (priced["model"], priced["input_tokens"], priced["output_tokens"]) == (
        "m",
        400_000,
        50_000,
    )
    assert rows["t1"]["is_rerun"] is False and rows["t2"]["is_rerun"] is True
    pr = data["pull_request"][0]
    assert pr["id"] == "p!7" and pr["task_id"] == "MAI-12" and pr["url"] == "https://git/7"


def test_multica_without_provider_cost_prices_all_tokens_by_model():
    usage = dict(USAGE, cost_usd_ticks=0)
    data = multica.read({"projects": {"mp": "p"}, "model": "m"}, None, cli=multica_cli(usage=usage))
    tokens = [r for r in data["agent_run"] if r["id"].endswith(":tokens")][0]
    assert tokens["input_tokens"] == 1_000_000
    assert not any("cost_usd" in r for r in data["agent_run"])


def test_multica_paginates():
    page = [dict(ISSUE, id=f"u{i}", identifier=f"MAI-{i}") for i in range(2)]
    calls = []

    def cli(*args):
        calls.append(args)
        if args[:2] == ("issue", "list"):
            offset = int(args[args.index("--offset") + 1])
            return {"issues": page if offset == 0 else []}
        return multica_cli()(*args)

    data = multica.read({"projects": {"mp": "p"}, "page_size": 2}, None, cli=cli)
    assert len(data["task"]) == 2
    assert sum(1 for c in calls if c[:2] == ("issue", "list")) == 2


def test_multica_unreported_runs_are_flagged(tmp_path):
    from mag import analysis
    from mag.snapshot import load_snapshot

    from .conftest import make_snapshot

    usage = dict(USAGE, unreported_task_count=1)
    data = multica.read({"projects": {"mp": "p"}, "model": "m"}, None, cli=multica_cli(usage=usage))
    project = {"id": "p", "name": "P", "contract": "tm", "currency": "RUB", "cost_center": "C"}
    snap = load_snapshot(make_snapshot(tmp_path, {"project": [project], **data}))
    model = analysis.build(snap, {"drift": {}}, [])
    assert any("MAI-12: 1 запусков без данных" in w for w in model["warnings"])


def test_multica_passes_run_status():
    runs = [dict(RUNS[1], status="failed"), RUNS[0]]
    data = multica.read({"projects": {"mp": "p"}, "model": "m"}, None, cli=multica_cli(runs=runs))
    statuses = {r["id"]: r.get("status") for r in data["agent_run"]}
    assert statuses["t1"] == "failed" and statuses["t2"] == "completed"
