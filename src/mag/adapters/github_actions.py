"""Адаптер GitHub Actions через REST API (openspec/changes/real-data-and-install).

Только чтение: ``GET /repos/{repo}/actions/runs`` и
``GET /repos/{repo}/actions/runs/{id}/jobs?filter=all``. Одно задание
workflow — одна запись ``ci_job``. Токен берётся из переменной окружения,
имя которой задано в ``token_env`` (по умолчанию ``GITHUB_TOKEN``); без
токена читаются публичные репозитории с лимитом 60 запросов в час.

Конфигурация::

    sources:
      github_actions:
        type: github_actions
        repos: {crruton/MAI: mai, crruton/MAG: mag}
        since: 2026-11-01            # необязательно
        token_env: GITHUB_TOKEN
        skip_workflows: [pages build and deployment]
"""

from __future__ import annotations

import json
import os
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

API = "https://api.github.com"
TIMEOUT_S = 30
PAGE = 100
WORKERS = 8  # параллельные запросы заданий: в пределах лимитов GitHub API


def make_fetch(token: str | None) -> Callable[[str], object]:
    def fetch(path: str) -> object:
        request = urllib.request.Request(API + path)  # noqa: S310 — адрес API фиксирован
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("User-Agent", "mag-architecture-guide")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))

    return fetch


def _seconds(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    a = datetime.fromisoformat(start.replace("Z", "+00:00"))
    b = datetime.fromisoformat(end.replace("Z", "+00:00"))
    return max((b - a).total_seconds(), 0.0)


def _pages(fetch, path: str, key: str):
    page = 1
    while True:
        sep = "&" if "?" in path else "?"
        payload = fetch(f"{path}{sep}per_page={PAGE}&page={page}") or {}
        items = payload.get(key) or []
        yield from items
        if len(items) < PAGE:
            return
        page += 1


def read(cfg: dict, workspace, fetch: Callable[[str], object] | None = None):
    repos: dict[str, str] = cfg.get("repos") or {}
    if not repos:
        raise ValueError("github_actions: задайте repos — owner/name → id проекта")
    if fetch is None:
        fetch = make_fetch(os.environ.get(cfg.get("token_env") or "GITHUB_TOKEN"))
    since = str(cfg.get("since") or "")
    skip = {s.lower() for s in cfg.get("skip_workflows") or ["pages build and deployment"]}
    work: list[tuple[str, str, dict]] = []
    for repo, project in repos.items():
        query = f"/repos/{repo}/actions/runs" + (f"?created=%3E%3D{since}" if since else "")
        for run in _pages(fetch, query, "workflow_runs"):
            if str(run.get("name") or "").lower() not in skip:
                work.append((repo, project, run))

    def jobs_of(item: tuple[str, str, dict]) -> list[dict]:
        repo, _, run = item
        path = f"/repos/{repo}/actions/runs/{run.get('id')}/jobs?filter=all"
        return list(_pages(fetch, path, "jobs"))

    with ThreadPoolExecutor(max_workers=int(cfg.get("workers", WORKERS))) as pool:
        all_jobs = list(pool.map(jobs_of, work))

    jobs_out: list[dict] = []
    for (_, project, run), jobs in zip(work, all_jobs, strict=True):
        prs = run.get("pull_requests") or []
        pr_id = f"{project}!{prs[0]['number']}" if prs else None
        run_id = run.get("id")
        for job in jobs:
            duration = _seconds(job.get("started_at"), job.get("completed_at"))
            if duration is None:
                continue  # задание ещё идёт или не запускалось
            attempt = int(job.get("run_attempt") or run.get("run_attempt") or 1)
            status = str(job.get("conclusion") or job.get("status") or "")
            labels = job.get("labels") or []
            jobs_out.append(
                {
                    "id": f"{project}:{job.get('id')}",
                    "project_id": project,
                    "started_at": job.get("started_at"),
                    "duration_s": duration,
                    "pipeline_id": f"{project}:{run_id}",
                    "pull_request_id": pr_id,
                    "runner": labels[0] if labels else job.get("runner_name"),
                    "status": f"{status}:rerun" if attempt > 1 else status,
                    "workflow": run.get("name"),
                    "branch": run.get("head_branch"),
                }
            )
    return {"ci_job": jobs_out}
