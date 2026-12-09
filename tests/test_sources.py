"""Адаптеры Claude Code и GitHub Actions (openspec/changes/real-data-and-install)."""

import json
from datetime import UTC, datetime

from mag.adapters import claude_code, github_actions

NOW = datetime(2026, 12, 9, 12, tzinfo=UTC)


def entry(session, ts, cwd, msg_id, model="claude-opus-5-5", out=10, side=False, tools=None):
    content = [{"type": "text", "text": "секретный ответ"}]
    for path in tools or []:
        content.append({"type": "tool_use", "input": {"file_path": path}})
    return {
        "type": "assistant",
        "sessionId": session,
        "timestamp": ts,
        "cwd": cwd,
        "gitBranch": "dev",
        "isSidechain": side,
        "message": {
            "id": msg_id,
            "model": model,
            "content": content,
            "usage": {
                "input_tokens": 1,
                "output_tokens": out,
                "cache_read_input_tokens": 100,
                "cache_creation_input_tokens": 5,
            },
        },
    }


def write_log(tmp_path, rows):
    log = tmp_path / "logs" / "p" / "s.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    return {"paths": [str(tmp_path / "logs")], "projects": {"work/MAI": "mai", "work/MAG": "mag"}}


def test_claude_code_counts_repeated_message_once(tmp_path):
    rows = [entry("s1", "2026-12-08T10:00:00Z", "C:\\work\\MAI", "m1") for _ in range(3)]
    data = claude_code.read(write_log(tmp_path, rows), None, now=NOW)
    (run,) = data["agent_run"]
    assert run["output_tokens"] == 10
    assert run["cache_read_tokens"] == 100
    assert data["task"][0]["status"] == "done"
    assert "секрет" not in json.dumps(data, ensure_ascii=False)


def test_claude_code_splits_session_by_project(tmp_path):
    rows = [
        entry("s1", "2026-12-08T10:00:00Z", "/home/u/work/MAI", "m1"),
        entry("s1", "2026-12-08T10:05:00Z", "/home/u/work/MAG", "m2", out=20),
    ]
    data = claude_code.read(write_log(tmp_path, rows), None, now=NOW)
    by_project = {t["project_id"]: t for t in data["task"]}
    assert set(by_project) == {"mai", "mag"}
    tokens = {r["task_id"]: r["output_tokens"] for r in data["agent_run"]}
    assert tokens[by_project["mag"]["id"]] == 20


def test_claude_code_uses_tool_paths_then_last_project(tmp_path):
    rows = [
        entry("s1", "2026-12-08T10:00:00Z", "/home/u", "m1", tools=["/home/u/work/MAG/a.py"]),
        entry("s1", "2026-12-08T10:01:00Z", "/home/u", "m2"),
        entry("s2", "2026-12-08T10:02:00Z", "/home/u", "m3"),
    ]
    data = claude_code.read(write_log(tmp_path, rows), None, now=NOW)
    assert [t["project_id"] for t in data["task"]] == ["mag"]
    assert sum(r["output_tokens"] for r in data["agent_run"]) == 20


def test_claude_code_open_session_and_subagent(tmp_path):
    rows = [
        entry("s1", "2026-12-09T11:30:00Z", "/w/work/MAI", "m1"),
        entry("s1", "2026-12-09T11:31:00Z", "/w/work/MAI", "m2", side=True),
    ]
    data = claude_code.read(write_log(tmp_path, rows), None, now=NOW)
    assert data["task"][0]["status"] == "in_progress"
    assert {r["agent"] for r in data["agent_run"]} == {"claude-code", "claude-code/subagent"}


def prompt(session, ts):
    return {"type": "user", "sessionId": session, "timestamp": ts, "message": {"content": "x"}}


def test_claude_code_task_is_one_prompt(tmp_path):
    rows = [
        prompt("s1", "2026-12-08T10:00:00Z"),
        entry("s1", "2026-12-08T10:00:05Z", "/w/work/MAI", "m1", out=5),
        entry("s1", "2026-12-08T10:00:09Z", "/w/work/MAI", "m2", out=7),
        prompt("s1", "2026-12-08T11:00:00Z"),
        entry("s1", "2026-12-08T11:00:05Z", "/w/work/MAI", "m3", out=100),
    ]
    data = claude_code.read(write_log(tmp_path, rows), None, now=NOW)
    tokens = {r["task_id"]: r["output_tokens"] for r in data["agent_run"]}
    assert tokens == {"cc-s1-1-mai": 12, "cc-s1-2-mai": 100}
    assert "запрос 2" in data["task"][1]["title"]


def test_claude_code_pr_link(tmp_path):
    rows = [
        entry("s1abcdef9", "2026-12-08T10:00:00Z", "/w/work/MAI", "m1"),
        {
            "type": "pr-link",
            "sessionId": "s1abcdef9",
            "prNumber": 7,
            "prRepository": "crruton/MAI",
            "prUrl": "u",
            "timestamp": "2026-12-08T10:10:00Z",
        },
    ]
    cfg = write_log(tmp_path, rows) | {"repos": {"crruton/MAI": "mai"}}
    (pr,) = claude_code.read(cfg, None, now=NOW)["pull_request"]
    assert pr["id"] == "mai!7"
    assert pr["task_id"] == "cc-s1abcdef-mai"


def fake_github(runs, jobs):
    calls = []

    def fetch(path):
        calls.append(path)
        if "/jobs" in path:
            run_id = int(path.split("/runs/")[1].split("/")[0])
            return {"jobs": jobs.get(run_id, []) if "page=1" in path else []}
        return {"workflow_runs": runs if "page=1" in path else []}

    return fetch, calls


def test_github_actions_jobs_prs_and_reruns():
    runs = [
        {"id": 1, "name": "ci", "run_attempt": 2, "pull_requests": [{"number": 5}]},
        {"id": 2, "name": "pages build and deployment", "pull_requests": []},
    ]
    jobs = {
        1: [
            {
                "id": 11,
                "run_attempt": 2,
                "started_at": "2026-12-08T10:00:00Z",
                "completed_at": "2026-12-08T10:03:00Z",
                "conclusion": "success",
                "labels": ["ubuntu-latest"],
            },
            {"id": 12, "started_at": "2026-12-08T10:00:00Z", "completed_at": None},
        ]
    }
    fetch, calls = fake_github(runs, jobs)
    data = github_actions.read({"repos": {"o/r": "p"}}, None, fetch=fetch)
    (job,) = data["ci_job"]
    assert job["duration_s"] == 180
    assert job["pull_request_id"] == "p!5"
    assert job["status"] == "success:rerun"
    assert not any("/runs/2/" in c for c in calls)
