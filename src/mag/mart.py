"""Витрина PostgreSQL для Grafana и FinOps (ADR-0004, спецификация dashboards).

Публикация снимка идемпотентна: строки снимка удаляются и вставляются заново
в одной транзакции. Журнал запусков дополняется по run_id.
"""

from __future__ import annotations

import json
from decimal import Decimal

from mag.provenance import Value

MIGRATIONS: list[str] = [
    # 1 — исходная схема
    """
    create schema if not exists mag;
    create table if not exists mag.schema_version (version int primary key, applied_at timestamptz default now());
    create table if not exists mag.dim_snapshot (
      snapshot_date date primary key, captured_at timestamptz, published_at timestamptz default now(),
      warnings jsonb, sources jsonb);
    create table if not exists mag.dim_project (
      snapshot_date date, project_id text, name text, contract text, cost_center text,
      primary key (snapshot_date, project_id));
    create table if not exists mag.fact_project_margin (
      snapshot_date date, project_id text, contract text,
      revenue numeric, revenue_label text, monthly_revenue numeric,
      cost_tokens numeric, cost_ci numeric, cost_people numeric, cost_infra numeric,
      cost_actual numeric, cost_label text, etc numeric, eac numeric,
      margin numeric, margin_pct numeric, margin_label text,
      write_off_risk numeric, pass_through numeric, drift_cost numeric,
      interest numeric, mlr numeric, mlr_label text, open_entries int,
      envelope numeric, envelope_limit numeric, envelope_note text,
      rerun_share_base numeric, rerun_share_eval numeric,
      ci_per_pr_base numeric, ci_per_pr_eval numeric,
      primary key (snapshot_date, project_id));
    create table if not exists mag.fact_task_cost (
      snapshot_date date, project_id text, task_id text, title text, status text, url text,
      closed_at date, cost_tokens numeric, cost_ci numeric, cost_people numeric,
      cost_total numeric, cost_label text, runs int, reruns int, is_aggregate boolean,
      is_drift boolean, pull_requests text,
      primary key (snapshot_date, task_id));
    create table if not exists mag.fact_week (
      snapshot_date date, project_id text, week_start date, tasks_closed int,
      cost_p50 numeric, cost_p95 numeric, envelope numeric, envelope_limit numeric,
      rerun_share numeric, ci_min_per_pr numeric, is_drift boolean,
      primary key (snapshot_date, project_id, week_start));
    create table if not exists mag.fact_drift_entry (
      snapshot_date date, entry_id text, project_id text, kind text, hack_class text,
      title text, owner text, status text, is_open boolean, adr text, intent text,
      opened_at date, expires_at date, interest numeric, principal numeric,
      payback_months numeric, priority numeric, accrued numeric,
      cheaper_to_fix boolean, expired boolean, severity int, severity_band text,
      measured_cost numeric, measured_tasks int,
      primary key (snapshot_date, entry_id));
    create table if not exists mag.run (
      run_id text primary key, command text, started_at timestamptz, finished_at timestamptz,
      duration_ms int, result text, records int, error text);
    create table if not exists mag.source_status (
      run_id text, source text, type text, status text, records int, reason text,
      primary key (run_id, source));
    """,
    # 2 — прогноз маржи и потери (изменение forecast-and-waste)
    """
    alter table mag.fact_project_margin
      add column if not exists etc_method text,
      add column if not exists etc_manual numeric,
      add column if not exists etc_run_rate numeric,
      add column if not exists etc_tasks numeric,
      add column if not exists margin_x1_2 numeric,
      add column if not exists margin_x1_5 numeric,
      add column if not exists target_margin numeric,
      add column if not exists below_target boolean,
      add column if not exists waste numeric,
      add column if not exists waste_label text,
      add column if not exists failed_runs int,
      add column if not exists failed_share numeric;
    alter table mag.fact_task_cost
      add column if not exists failed_runs int,
      add column if not exists waste numeric;
    """,
    # 3 — агенты и здоровье реестра (изменение agents-and-register-health)
    """
    create table if not exists mag.fact_agent (
      snapshot_date date, project_id text, agent text, model text,
      tasks int, closed_tasks int, runs int, failed_runs int,
      cost numeric, cost_label text, cost_per_closed_task numeric, waste numeric,
      cache_hit_ratio numeric, cache_write_share numeric, hint text,
      primary key (snapshot_date, project_id, agent, model));
    create table if not exists mag.fact_register_health (
      snapshot_date date, project_id text, open_entries int, fixed int, waivers int,
      fix_rate numeric, window_months int, median_lifetime_days numeric, undated_closed int,
      primary key (snapshot_date, project_id));
    """,
    # 4 — Interest из частей и калибровка (изменение interest-parts-calibration)
    """
    alter table mag.fact_drift_entry
      add column if not exists interest_breakdown jsonb,
      add column if not exists measured_monthly numeric,
      add column if not exists calibration_ratio numeric;
    alter table mag.fact_project_margin
      add column if not exists calibration numeric;
    """,
    # 5 — несколько рабочих каталогов в одной витрине (E22.1)
    """
    alter table mag.dim_snapshot add column if not exists workspace text not null default 'default';
    alter table mag.dim_snapshot drop constraint if exists dim_snapshot_pkey;
    alter table mag.dim_snapshot add primary key (workspace, snapshot_date);
    alter table mag.dim_project add column if not exists workspace text not null default 'default';
    alter table mag.dim_project drop constraint if exists dim_project_pkey;
    alter table mag.dim_project add primary key (workspace, snapshot_date, project_id);
    alter table mag.fact_project_margin add column if not exists workspace text not null default 'default';
    alter table mag.fact_project_margin drop constraint if exists fact_project_margin_pkey;
    alter table mag.fact_project_margin add primary key (workspace, snapshot_date, project_id);
    alter table mag.fact_task_cost add column if not exists workspace text not null default 'default';
    alter table mag.fact_task_cost drop constraint if exists fact_task_cost_pkey;
    alter table mag.fact_task_cost add primary key (workspace, snapshot_date, task_id);
    alter table mag.fact_week add column if not exists workspace text not null default 'default';
    alter table mag.fact_week drop constraint if exists fact_week_pkey;
    alter table mag.fact_week add primary key (workspace, snapshot_date, project_id, week_start);
    alter table mag.fact_drift_entry add column if not exists workspace text not null default 'default';
    alter table mag.fact_drift_entry drop constraint if exists fact_drift_entry_pkey;
    alter table mag.fact_drift_entry add primary key (workspace, snapshot_date, entry_id);
    alter table mag.fact_agent add column if not exists workspace text not null default 'default';
    alter table mag.fact_agent drop constraint if exists fact_agent_pkey;
    alter table mag.fact_agent add primary key (workspace, snapshot_date, project_id, agent, model);
    alter table mag.fact_register_health add column if not exists workspace text not null default 'default';
    alter table mag.fact_register_health drop constraint if exists fact_register_health_pkey;
    alter table mag.fact_register_health add primary key (workspace, snapshot_date, project_id);
    alter table mag.run add column if not exists workspace text not null default 'default';
    alter table mag.source_status add column if not exists workspace text not null default 'default';
    """,
]

SCHEMA_VERSION = len(MIGRATIONS)
SNAPSHOT_TABLES = (
    "fact_agent",
    "fact_register_health",
    "fact_project_margin",
    "fact_task_cost",
    "fact_week",
    "fact_drift_entry",
    "dim_project",
    "dim_snapshot",
)


class MartError(Exception):
    pass


def _n(value) -> Decimal | None:
    if isinstance(value, Value):
        return value.amount
    return value


def migrate(cur) -> int:
    cur.execute("create schema if not exists mag")
    cur.execute(
        "create table if not exists mag.schema_version "
        "(version int primary key, applied_at timestamptz default now())"
    )
    cur.execute("select coalesce(max(version), 0) from mag.schema_version")
    current = cur.fetchone()[0]
    if current > SCHEMA_VERSION:
        raise MartError(
            f"Витрина на версии схемы {current}, а MAG знает только {SCHEMA_VERSION}. Обновите MAG."
        )
    for version in range(current + 1, SCHEMA_VERSION + 1):
        cur.execute(MIGRATIONS[version - 1])
        cur.execute("insert into mag.schema_version (version) values (%s)", (version,))
    return SCHEMA_VERSION


def rows(model: dict) -> dict[str, list[tuple]]:
    day = model["snapshot_date"]
    out: dict[str, list[tuple]] = {name: [] for name in SNAPSHOT_TABLES}
    out["dim_snapshot"].append(
        (
            day,
            model.get("captured_at"),
            json.dumps(model["warnings"], ensure_ascii=False),
            json.dumps(model["sources"], ensure_ascii=False),
        )
    )
    for p in model["projects"]:
        d = p["drift"]
        out["dim_project"].append((day, p["id"], p["name"], p["contract"], p["cost_center"]))
        out["fact_project_margin"].append(
            (
                day,
                p["id"],
                p["contract"],
                _n(p["revenue"]),
                p["revenue"].label,
                _n(p["monthly_revenue"]),
                _n(p["costs"]["tokens"]),
                _n(p["costs"]["ci"]),
                _n(p["costs"]["people"]),
                _n(p["costs"]["infra"]),
                _n(p["actual"]),
                p["actual"].label,
                _n(p["etc"]),
                _n(p["eac"]),
                _n(p["margin"]),
                _n(p["margin_pct"]),
                p["margin"].label,
                _n(p["write_off_risk"]),
                _n(p["pass_through"]),
                _n(p["drift_cost"]),
                _n(p["interest"]),
                _n(p["mlr"]),
                p["mlr"].label,
                p["open_entries"],
                d["envelope"],
                d["limit"],
                d["note"],
                _n(d["rerun_share"]["base"]),
                _n(d["rerun_share"]["eval"]),
                _n(d["ci_per_pr"]["base"]),
                _n(d["ci_per_pr"]["eval"]),
                # миграция 2
                p["etc_method"],
                _n(p["etc_options"]["manual"]),
                _n(p["etc_options"]["run_rate"]),
                _n(p["etc_options"]["tasks"]),
                _n(p["margin_x1_2"]),
                _n(p["margin_x1_5"]),
                p["target_margin"],
                p["below_target"],
                _n(p["waste"]),
                p["waste"].label,
                p["failed_runs"],
                _n(p["failed_share"]),
                # миграция 4
                _n(p["calibration"]),
            )
        )
        for w in d["weeks"]:
            out["fact_week"].append(
                (
                    day,
                    p["id"],
                    w["week_start"],
                    w["tasks_closed"],
                    w["cost_p50"],
                    w["cost_p95"],
                    d["envelope"],
                    d["limit"],
                    _n(w["rerun_share"]),
                    _n(w["ci_min_per_pr"]),
                    w["is_drift"],
                )
            )
    for t in model["tasks"]:
        out["fact_task_cost"].append(
            (
                day,
                t["project_id"],
                t["id"],
                t["title"],
                t["status"],
                t["url"],
                t["closed"],
                _n(t["channels"]["tokens"]),
                _n(t["channels"]["ci"]),
                _n(t["channels"]["people"]),
                _n(t["total"]),
                t["total"].label,
                t["runs"],
                t["reruns"],
                t["aggregate"],
                t["is_drift"],
                ", ".join(t["pull_requests"]),
                t["failed_runs"],
                _n(t["waste"]),
            )
        )
    for a in model.get("agents", []):
        out["fact_agent"].append(
            (
                day,
                a["project_id"],
                a["agent"],
                a["model"],
                a["tasks"],
                a["closed_tasks"],
                a["runs"],
                a["failed_runs"],
                _n(a["cost"]),
                a["cost"].label,
                _n(a["cost_per_closed_task"]),
                _n(a["waste"]),
                a["cache_hit_ratio"],
                a["cache_write_share"],
                a["hint"],
            )
        )
    for p in model["projects"]:
        h = p["register_health"]
        out["fact_register_health"].append(
            (
                day,
                p["id"],
                h["open"],
                h["fixed"],
                h["waivers"],
                _n(h["fix_rate"]),
                h["window_months"],
                h["median_lifetime_days"],
                h["undated_closed"],
            )
        )
    for r in model["register"]:
        out["fact_drift_entry"].append(
            (
                day,
                r["id"],
                r["project_id"],
                r["kind"],
                r["hack_class"],
                r["title"],
                r["owner"],
                r["status"],
                r["is_open"],
                r["adr"],
                r["intent"],
                r["opened_at"],
                r["expires_at"],
                _n(r["interest"]),
                _n(r["principal"]),
                _n(r["payback_months"]),
                _n(r["priority"]),
                _n(r["accrued"]),
                r["cheaper_to_fix"],
                r["expired"],
                r["severity"],
                r["severity_band"],
                _n(r["measured_cost"]),
                r["measured_tasks"],
                json.dumps(
                    {ch: str(v.amount) for ch, v in r["interest_breakdown"].items() if v.known},
                    ensure_ascii=False,
                ),
                _n(r["measured_monthly"]),
                _n(r["calibration_ratio"]),
            )
        )
    return out


INSERT = {
    "dim_snapshot": (
        "(snapshot_date, captured_at, warnings, sources, workspace) values (%s,%s,%s,%s,%s)"
    ),
}


def _insert_sql(table: str, width: int) -> str:
    if table in INSERT:
        return f"insert into mag.{table} {INSERT[table]}"
    # Имя таблицы — только из констант SNAPSHOT_TABLES, значения идут параметрами.
    return f"insert into mag.{table} values ({','.join(['%s'] * width)})"  # noqa: S608


def publish(
    model: dict, runs: list[dict], dsn: str, connect=None, workspace: str = "default"
) -> dict[str, int]:
    if connect is None:
        try:
            import psycopg
        except ImportError as exc:
            raise MartError("Для публикации нужна группа mag[publish] (psycopg)") from exc
        connect = psycopg.connect
    data = rows(model)
    counts = {}
    with connect(dsn, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            migrate(cur)
            for table in SNAPSHOT_TABLES:
                cur.execute(
                    f"delete from mag.{table} where snapshot_date = %s and workspace = %s",  # noqa: S608
                    (model["snapshot_date"], workspace),
                )
            for table in reversed(SNAPSHOT_TABLES):
                for row in data[table]:
                    # Колонка workspace добавлена миграцией 5 последней.
                    full = (*row, workspace)
                    cur.execute(_insert_sql(table, len(full)), full)
                counts[table] = len(data[table])
            for run in runs:
                cur.execute(
                    "insert into mag.run values (%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "on conflict (run_id) do nothing",
                    (
                        run["run_id"],
                        run["command"],
                        run["started_at"],
                        run["finished_at"],
                        run["duration_ms"],
                        run["result"],
                        run.get("records"),
                        run.get("error"),
                        workspace,
                    ),
                )
                for source, s in (run.get("sources") or {}).items():
                    cur.execute(
                        "insert into mag.source_status values (%s,%s,%s,%s,%s,%s,%s) "
                        "on conflict (run_id, source) do nothing",
                        (
                            run["run_id"],
                            source,
                            s.get("type"),
                            s.get("status"),
                            s.get("records"),
                            s.get("reason"),
                            workspace,
                        ),
                    )
            counts["run"] = len(runs)
        conn.commit()
    return counts
