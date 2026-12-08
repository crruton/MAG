"""ADR-0007: MCP-сервер на stdio."""

import json
import subprocess
import sys

from mag.mcp_server import Tools, handle

from .conftest import EXAMPLE


def test_tools_list_and_call_in_process():
    tools = Tools(EXAMPLE)
    listed = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, tools)
    names = {t["name"] for t in listed["result"]["tools"]}
    assert names == {"portfolio", "project_margin", "task_cost", "top_drifts", "agents"}
    reply = handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "top_drifts", "arguments": {"limit": 1}},
        },
        tools,
    )
    data = json.loads(reply["result"]["content"][0]["text"])
    assert data["entries"][0]["id"] == "D-1"
    assert data["entries"][0]["interest_per_month"] == {"rub": 85800.0, "label": "допущение"}


def test_unknown_task_is_tool_error_not_crash():
    reply = handle(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "task_cost", "arguments": {"task_id": "NOPE-1"}},
        },
        Tools(EXAMPLE),
    )
    assert reply["result"]["isError"] is True


def test_notification_gets_no_reply():
    assert handle({"jsonrpc": "2.0", "method": "notifications/initialized"}, Tools(EXAMPLE)) is None


def test_stdio_session_with_real_process():
    messages = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "task_cost", "arguments": {"task_id": "ALPHA-45"}},
        },
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "mag", "mcp", "-w", str(EXAMPLE)],
        input="\n".join(json.dumps(m, ensure_ascii=False) for m in messages) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    replies = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    assert [r["id"] for r in replies] == [1, 2]
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    task = json.loads(replies[1]["result"]["content"][0]["text"])
    assert task["task"] == "ALPHA-45" and task["above_envelope"] is True
