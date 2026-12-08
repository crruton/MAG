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


def test_multica_aggregated_usage():
    responses = {
        ("issue", "list"): [
            {
                "id": "I-1",
                "title": "t",
                "status": "done",
                "created_at": "2026-12-01T10:00:00Z",
                "completed_at": "2026-12-02T10:00:00Z",
            }
        ],
        ("issue", "usage"): {"usage": [{"model": "m", "input_tokens": 100, "output_tokens": 10}]},
        ("issue", "runs"): [{"id": "x"}, {"id": "y"}],
        ("issue", "pull-requests"): [],
    }
    data = multica.read({"projects": {"mp": "p"}}, None, cli=lambda *args: responses[args[:2]])
    run = data["agent_run"][0]
    assert run["is_aggregate"] is True
    assert run["input_tokens"] == 100
    assert data["task"][0]["closed_at"] == "2026-12-02T10:00:00Z"


def test_multica_detailed_runs():
    responses = {
        ("issue", "list"): {
            "issues": [{"id": "I-1", "title": "t", "status": "todo", "created_at": "2026-12-01"}]
        },
        ("issue", "usage"): [],
        ("issue", "runs"): [
            {
                "id": "r1",
                "started_at": "2026-12-01",
                "model": "m",
                "usage": {"input_tokens": 5, "output_tokens": 1},
            },
            {
                "id": "r2",
                "started_at": "2026-12-01",
                "model": "m",
                "is_rerun": True,
                "usage": {"input_tokens": 6, "output_tokens": 2},
            },
        ],
        ("issue", "pull-requests"): [{"number": 7, "url": "https://git/7"}],
    }
    data = multica.read({"projects": {"mp": "p"}}, None, cli=lambda *a: responses[a[:2]])
    assert [r["input_tokens"] for r in data["agent_run"]] == [5, 6]
    assert data["agent_run"][1]["is_rerun"] is True
    assert data["pull_request"][0]["task_id"] == "I-1"
