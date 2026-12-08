"""Адаптер базы аналитики CI в PostgreSQL (design.md).

DSN берётся из переменной окружения (поле ``dsn_env``). Запрос настраивается
в mag.yaml и должен вернуть колонки канонической сущности ci_job:
id, project, started_at, duration_s и необязательные pipeline_id,
pull_request_id, task_id, runner, status. Колонка ``project`` переводится
в project_id через таблицу ``projects`` из конфигурации.

Запрос по умолчанию рассчитан на таблицу ``job_details(job_id, data jsonb)``
с JSON задания GitLab.
"""

from __future__ import annotations

import os

DEFAULT_QUERY = """
select
  job_id::text                                   as id,
  data->'project'->>'path_with_namespace'        as project,
  data->>'started_at'                            as started_at,
  coalesce((data->>'duration')::float, 0)        as duration_s,
  data->'pipeline'->>'id'                        as pipeline_id,
  substring(data->>'ref' from 'merge-requests/([0-9]+)') as pull_request_id,
  data->'runner'->>'description'                 as runner,
  data->>'status'                                as status
from job_details
where data->>'started_at' is not null
  and (data->>'started_at')::timestamptz >= now() - make_interval(days => %(days)s)
"""


def read(cfg: dict, workspace, connect=None) -> dict[str, list[dict]]:
    env = cfg.get("dsn_env", "MAG_CI_DSN")
    dsn = os.environ.get(env)
    if not dsn and connect is None:
        raise RuntimeError(f"не задана переменная окружения {env}")
    if connect is None:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("нужна группа mag[publish] (psycopg)") from exc
        connect = psycopg.connect
    projects: dict[str, str] = cfg.get("projects") or {}
    query = cfg.get("query") or DEFAULT_QUERY
    rows = []
    with connect(dsn, connect_timeout=15) as conn, conn.cursor() as cur:
        cur.execute(query, {"days": int(cfg.get("days", 120))})
        names = [d[0] for d in cur.description]
        for values in cur.fetchall():
            row = dict(zip(names, values, strict=True))
            project = row.pop("project", None)
            project_id = projects.get(project) if projects else project
            if not project_id:
                continue
            row["project_id"] = project_id
            if row.get("pull_request_id"):
                row["pull_request_id"] = f"{project_id}!{row['pull_request_id']}"
            rows.append(
                {k: (str(v) if k == "started_at" and v is not None else v) for k, v in row.items()}
            )
    return {"ci_job": rows}
