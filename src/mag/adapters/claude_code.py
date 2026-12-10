"""Адаптер журналов Claude Code (openspec/changes/real-data-and-install).

Читает ``~/.claude/projects/**/*.jsonl`` только на чтение. Из записи берутся
только служебные поля: ``sessionId``, ``timestamp``, ``cwd``, ``gitBranch``,
``isSidechain``, ``message.id``, ``message.model``, ``message.usage`` и пути
в аргументах вызовов инструментов. Текст промптов и ответов не сохраняется.

Один ответ API пишется в журнал несколько раз (по блоку на запись), поэтому
токены считаются один раз на ``message.id``.

Задача MAG — один запрос человека агенту: от промпта до следующего промпта в
той же сессии (``task_unit: prompt``, по умолчанию). ``task_unit: session`` —
вся сессия одной задачей. Запрос, затронувший два проекта, даёт две задачи.

Конфигурация::

    sources:
      claude_code:
        type: claude_code
        paths: [~/.claude/projects]        # по умолчанию
        projects:                          # подстрока пути → id проекта
          team-agentic-platform/MAI: mai
          team-agentic-platform/MAG: mag
        repos: {crruton/MAI: mai}          # для записей pr-link
        since: 2026-11-01                  # необязательно
        idle_hours: 2                      # сессия закрыта, если молчит дольше
        task_unit: prompt                  # prompt | session
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

TOOL_PATH_KEYS = ("file_path", "path", "notebook_path", "command", "pattern")


def _norm(text: str) -> str:
    return text.replace("\\", "/").lower()


def _match(text: str, patterns: list[tuple[str, str]]) -> str | None:
    """Проект по самой длинной подстроке пути; так `MAG/sub` не путается с `MA`."""
    hay = _norm(text)
    best = None
    for needle, project in patterns:
        if needle in hay and (best is None or len(needle) > len(best[0])):
            best = (needle, project)
    return best[1] if best else None


def _tool_paths(message: dict) -> str:
    parts = []
    for block in message.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            args = block.get("input") or {}
            if isinstance(args, dict):
                parts.extend(str(args[k]) for k in TOOL_PATH_KEYS if args.get(k))
    return " ".join(parts)


def _is_prompt(entry: dict) -> bool:
    """Промпт человека: запись user без результатов инструментов и не служебная."""
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return bool(content.strip())
    if isinstance(content, list):
        return not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content)
    return False


def _files(cfg: dict) -> list[Path]:
    roots = cfg.get("paths") or ["~/.claude/projects"]
    files: list[Path] = []
    for root in roots:
        base = Path(root).expanduser()
        if base.is_file():
            files.append(base)
        elif base.is_dir():
            # Журналы подагентов — после основных: запрос берётся из основной сессии.
            files.extend(sorted(base.rglob("*.jsonl"), key=lambda f: ("subagents" in f.parts, f)))
        else:
            raise FileNotFoundError(f"нет каталога журналов Claude Code: {base}")
    return files


def _task_id(session: str, number: int, project: str) -> str:
    return f"cc-{session[:8]}-{number}-{project}" if number else f"cc-{session[:8]}-{project}"


def read(cfg: dict, workspace, now: datetime | None = None) -> dict[str, list[dict]]:
    patterns = [(_norm(k), v) for k, v in (cfg.get("projects") or {}).items()]
    if not patterns:
        raise ValueError("claude_code: задайте projects — подстрока пути → id проекта")
    repos = {k.lower(): v for k, v in (cfg.get("repos") or {}).items()}
    since = str(cfg.get("since") or "")
    idle = timedelta(hours=float(cfg.get("idle_hours", 2)))
    per_prompt = str(cfg.get("task_unit") or "prompt") == "prompt"
    prompt_no: dict[str, int] = {}
    now = now or datetime.now(UTC)

    seen: set[str] = set()
    last_project: dict[str, str] = {}
    tasks: dict[tuple[str, int, str], dict] = {}
    runs: dict[tuple[str, str, bool], dict] = {}
    prs: dict[str, dict] = {}

    for file in _files(cfg):
        with file.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                ts = str(entry.get("timestamp") or "")
                if since and ts[:10] < since:
                    continue
                session = str(entry.get("sessionId") or "")
                if per_prompt and _is_prompt(entry):
                    prompt_no[session] = prompt_no.get(session, 0) + 1
                    continue
                if entry.get("type") == "pr-link":
                    project = repos.get(str(entry.get("prRepository") or "").lower())
                    number = entry.get("prNumber")
                    if project and number is not None and session:
                        key = f"{project}!{number}"
                        prs.setdefault(
                            key,
                            {
                                "id": key,
                                "project_id": project,
                                "task_id": _task_id(session, prompt_no.get(session, 0), project),
                                "created_at": ts,
                                "url": entry.get("prUrl"),
                            },
                        )
                    continue
                message = entry.get("message")
                if not isinstance(message, dict) or not isinstance(message.get("usage"), dict):
                    continue
                msg_id = str(message.get("id") or entry.get("requestId") or entry.get("uuid"))
                project = (
                    _match(str(entry.get("cwd") or ""), patterns)
                    or _match(_tool_paths(message), patterns)
                    or last_project.get(session)
                )
                if project is None or not session:
                    continue
                last_project[session] = project
                if msg_id in seen:
                    continue
                seen.add(msg_id)
                usage = message["usage"]
                model = str(message.get("model") or "unknown")
                if model.startswith("<"):  # служебные ответы клиента без вызова модели
                    continue
                number = prompt_no.get(session, 0) if per_prompt else 0
                task_key = (session, number, project)
                task = tasks.get(task_key)
                if task is None:
                    task = tasks[task_key] = {
                        "id": _task_id(session, number, project),
                        "number": number,
                        "project_id": project,
                        "title": "",
                        "branch": entry.get("gitBranch") or "",
                        "created_at": ts,
                        "last": ts,
                    }
                task["created_at"] = min(task["created_at"], ts)
                task["last"] = max(task["last"], ts)
                side = bool(entry.get("isSidechain"))
                run_key = (task["id"], model, side)
                run = runs.get(run_key)
                if run is None:
                    run = runs[run_key] = {
                        "id": f"{task['id']}:{model}{':sub' if side else ''}",
                        "task_id": task["id"],
                        "started_at": ts,
                        "model": model,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cache_read_tokens": 0,
                        "cache_write_tokens": 0,
                        "is_aggregate": True,
                        "agent": "claude-code/subagent" if side else "claude-code",
                    }
                run["started_at"] = min(run["started_at"], ts)
                run["input_tokens"] += int(usage.get("input_tokens") or 0)
                run["output_tokens"] += int(usage.get("output_tokens") or 0)
                run["cache_read_tokens"] += int(usage.get("cache_read_input_tokens") or 0)
                run["cache_write_tokens"] += int(usage.get("cache_creation_input_tokens") or 0)

    task_rows = []
    for task in tasks.values():
        last = datetime.fromisoformat(task["last"].replace("Z", "+00:00"))
        closed = now - last > idle
        branch = f" · {task['branch']}" if task["branch"] else ""
        request = f"запрос {task['number']} · " if task["number"] else ""
        title = f"Claude Code {task['created_at'][:10]} · {request}сессия {task['id'][3:11]}"
        task_rows.append(
            {
                "id": task["id"],
                "project_id": task["project_id"],
                "title": title + branch,
                "status": "done" if closed else "in_progress",
                "created_at": task["created_at"],
                "closed_at": task["last"] if closed else None,
            }
        )
    known = {t["id"] for t in task_rows}
    pr_rows = [pr if pr["task_id"] in known else {**pr, "task_id": None} for pr in prs.values()]
    return {"task": task_rows, "agent_run": list(runs.values()), "pull_request": pr_rows}
