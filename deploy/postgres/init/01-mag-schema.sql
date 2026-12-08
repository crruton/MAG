-- Сгенерировано scripts/build_dashboards.py из mag.mart.MIGRATIONS — не править руками.

-- миграция 1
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
insert into mag.schema_version (version) values (1) on conflict do nothing;

-- миграция 2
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
insert into mag.schema_version (version) values (2) on conflict do nothing;

-- миграция 3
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
insert into mag.schema_version (version) values (3) on conflict do nothing;

-- миграция 4
alter table mag.fact_drift_entry
      add column if not exists interest_breakdown jsonb,
      add column if not exists measured_monthly numeric,
      add column if not exists calibration_ratio numeric;
    alter table mag.fact_project_margin
      add column if not exists calibration numeric;
insert into mag.schema_version (version) values (4) on conflict do nothing;

-- миграция 5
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
insert into mag.schema_version (version) values (5) on conflict do nothing;
