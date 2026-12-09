"""Генератор дашбордов Grafana и правил оповещений (ADR-0004, ADR-0005).

Пишет dashboards/grafana/*.json и deploy/grafana/provisioning/alerting/mag-alerts.yaml.
Руками эти файлы не правятся: меняйте определения здесь и запускайте
    python scripts/build_dashboards.py
CI проверяет, что файлы совпадают с выводом генератора, а каждый SQL-запрос
выполняется на витрине (tests/test_dashboards.py).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dashboards" / "grafana"
ALERTS = ROOT / "deploy" / "grafana" / "provisioning" / "alerting" / "mag-alerts.yaml"
# Схема витрины при первом запуске PostgreSQL стенда: оповещения и дашборды
# работают на пустой витрине до первого «mag publish» (тот же код миграций).
INIT_SQL = ROOT / "deploy" / "postgres" / "init" / "01-mag-schema.sql"

PG = {"type": "grafana-postgresql-datasource", "uid": "${DS_MAG}"}
LOKI = {"type": "loki", "uid": "mag-loki"}
VM = {"type": "prometheus", "uid": "mag-vm"}
LATEST = "(select max(snapshot_date) from mag.dim_snapshot where workspace = '${workspace}')"
# Оповещения: последний снимок каждого рабочего каталога (E22.1).
LATEST_PAIR = (
    "(workspace, snapshot_date) in "
    "(select workspace, max(snapshot_date) from mag.dim_snapshot group by workspace)"
)
SNAP = "'${snapshot}'::date"
WS = "workspace = '${workspace}'"


def ds_var() -> dict:
    return {
        "name": "DS_MAG",
        "label": "Витрина",
        "type": "datasource",
        "query": "grafana-postgresql-datasource",
        "current": {"text": "MAG PostgreSQL", "value": "mag-pg"},
        "hide": 0,
    }


def query_var(name: str, label: str, sql: str) -> dict:
    return {
        "name": name,
        "label": label,
        "type": "query",
        "datasource": PG,
        "query": sql,
        "definition": sql,
        "refresh": 1,
        "sort": 0,
        "hide": 0,
    }


WORKSPACE_VAR = query_var(
    "workspace",
    "Рабочий каталог",
    "select distinct workspace from mag.dim_snapshot order by 1",
)
SNAPSHOT_VAR = query_var(
    "snapshot",
    "Снимок",
    f"select snapshot_date::text from mag.dim_snapshot where {WS} order by snapshot_date desc",
)
PROJECT_VAR = query_var(
    "project",
    "Проект",
    f"select project_id from mag.dim_project where snapshot_date = {SNAP} and {WS} order by 1",
)


def panel(kind, title, x, y, w, h, targets, **extra) -> dict:
    out = {
        "type": kind,
        "title": title,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "datasource": targets[0].get("datasource", PG),
        "targets": targets,
    }
    out.update(extra)
    return out


SNAP_RE = re.compile(r"\b(\w+\.)?snapshot_date = '\$\{snapshot\}'::date")


def sql(text: str, fmt: str = "table", ref: str = "A") -> dict:
    # Каждый фильтр по снимку дополняется фильтром по рабочему каталогу (E22.1).
    text = SNAP_RE.sub(lambda m: f"{m.group(0)} and {m.group(1) or ''}{WS}", text)
    return {
        "refId": ref,
        "datasource": PG,
        "format": fmt,
        "rawQuery": True,
        "editorMode": "code",
        "rawSql": " ".join(text.split()),
    }


def rub_field(decimals: int = 0) -> dict:
    return {"defaults": {"unit": "currencyRUB", "decimals": decimals}, "overrides": []}


def margin_field() -> dict:
    """Маржа: отрицательная — красная, иначе зелёная (видно с другого конца зала)."""
    steps = [{"color": "red", "value": None}, {"color": "green", "value": 0}]
    return {
        "defaults": {
            "unit": "currencyRUB",
            "decimals": 0,
            "color": {"mode": "thresholds"},
            "thresholds": {"mode": "absolute", "steps": steps},
        },
        "overrides": [],
    }


def neutral_rub() -> dict:
    """Затраты — не тревога: нейтральный цвет вместо порога «красный от 80»."""
    return {
        "defaults": {
            "unit": "currencyRUB",
            "decimals": 0,
            "color": {"mode": "fixed", "fixedColor": "blue"},
        },
        "overrides": [],
    }


def by_name(name: str, **props) -> dict:
    return {
        "matcher": {"id": "byName", "options": name},
        "properties": [{"id": k, "value": v} for k, v in props.items()],
    }


def table_field(decimals: int, percents=(), counts=()) -> dict:
    overrides = [by_name(n, unit="percentunit", decimals=1) for n in percents]
    overrides += [by_name(n, decimals=0) for n in counts]
    return {"defaults": {"decimals": decimals}, "overrides": overrides}


BAR_LABELS = {"xTickLabelRotation": -30, "xTickLabelMaxLength": 28, "showValue": "auto"}


def percent_field() -> dict:
    return {"defaults": {"unit": "percentunit", "decimals": 1}, "overrides": []}


def dashboard(uid: str, title: str, panels: list[dict], variables: list[dict], desc: str) -> dict:
    for index, item in enumerate(panels, start=1):
        item["id"] = index
    return {
        "uid": uid,
        "title": title,
        "description": desc,
        "tags": ["mag"],
        "timezone": "browser",
        "editable": False,
        "schemaVersion": 39,
        "version": 1,
        "time": {"from": "now-60d", "to": "now"},
        "templating": {"list": [ds_var(), *variables]},
        "panels": panels,
    }


def portfolio() -> dict:
    panels = [
        panel(
            "stat",
            "Прогноз маржи портфеля",
            0,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(margin) as margin from mag.fact_project_margin "
                    f"where snapshot_date = {SNAP}"
                )
            ],
            fieldConfig=margin_field(),
        ),
        panel(
            "stat",
            "Затраты поставки",
            6,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(cost_actual) as cost from mag.fact_project_margin "
                    f"where snapshot_date = {SNAP}"
                )
            ],
            fieldConfig=neutral_rub(),
        ),
        panel(
            "stat",
            "Затраты на дрейф",
            12,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(drift_cost) as drift from mag.fact_project_margin "
                    f"where snapshot_date = {SNAP}"
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "stat",
            "Проценты открытых дрейфов, ₽/мес",
            18,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(interest) as interest from mag.fact_project_margin "
                    f"where snapshot_date = {SNAP}"
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "table",
            "Проекты",
            0,
            4,
            24,
            8,
            [
                sql(
                    f"""select d.name as "Проект", m.contract as "Договор",
                m.revenue as "Выручка", m.revenue_label as "Метка выручки",
                m.cost_actual as "Затраты поставки", m.margin as "Маржа",
                m.margin_pct as "Маржа, доля", m.margin_label as "Метка маржи",
                m.drift_cost as "Затраты на дрейф", m.mlr as "MLR",
                m.mlr_label as "Метка MLR", m.target_margin as "Целевая маржа",
                m.below_target as "Ниже цели", m.margin_x1_5 as "Маржа при остатке ×1,5",
                m.waste as "Потери на неудачных запусках", d.cost_center as "Центр затрат"
              from mag.fact_project_margin m
              join mag.dim_project d using (snapshot_date, project_id)
              where m.snapshot_date = {SNAP} order by m.margin"""
                )
            ],
            fieldConfig=table_field(0, percents=("Маржа, доля", "MLR", "Целевая маржа")),
        ),
        panel(
            "timeseries",
            "Маржа по снимкам",
            0,
            12,
            12,
            8,
            [
                sql(
                    f"""select snapshot_date::timestamp as time, project_id as metric, margin as value
               from mag.fact_project_margin where margin is not null and {WS} order by 1""",
                    fmt="time_series",
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "timeseries",
            "MLR по снимкам",
            12,
            12,
            12,
            8,
            [
                sql(
                    f"""select snapshot_date::timestamp as time, project_id as metric, mlr as value
               from mag.fact_project_margin where mlr is not null and {WS} order by 1""",
                    fmt="time_series",
                )
            ],
            fieldConfig=percent_field(),
        ),
        panel(
            "table",
            "Предупреждения снимка",
            0,
            20,
            24,
            5,
            [
                sql(
                    f"""select w as "Предупреждение" from mag.dim_snapshot,
                jsonb_array_elements_text(warnings) w where snapshot_date = {SNAP}"""
                )
            ],
        ),
    ]
    return dashboard(
        "mag-portfolio",
        "MAG · Портфель",
        panels,
        [WORKSPACE_VAR, SNAPSHOT_VAR],
        "Маржа, затраты поставки и дрейфы по проектам. Метки: измерено, оценка, допущение.",
    )


def project() -> dict:
    where = f"snapshot_date = {SNAP} and project_id = '${{project}}'"
    panels = [
        panel(
            "stat",
            "Маржа",
            0,
            0,
            6,
            4,
            [sql(f"select margin from mag.fact_project_margin where {where}")],
            fieldConfig=margin_field(),
        ),
        panel(
            "stat",
            "Огибающая × порог, ₽ на задачу",
            6,
            0,
            6,
            4,
            [sql(f"select envelope_limit from mag.fact_project_margin where {where}")],
            fieldConfig=rub_field(),
        ),
        panel(
            "stat",
            "Доля перезапусков: сейчас",
            12,
            0,
            6,
            4,
            [sql(f"select rerun_share_eval from mag.fact_project_margin where {where}")],
            fieldConfig=percent_field(),
        ),
        panel(
            "stat",
            "Минуты CI на MR: сейчас",
            18,
            0,
            6,
            4,
            [sql(f"select ci_per_pr_eval from mag.fact_project_margin where {where}")],
        ),
        panel(
            "timeseries",
            "Себестоимость задачи по неделям против огибающей",
            0,
            4,
            16,
            9,
            [
                sql(
                    f"""select week_start::timestamp as time, cost_p95 as "p95 недели",
                cost_p50 as "p50 недели", envelope_limit as "огибающая × порог"
                from mag.fact_week where {where} order by 1""",
                    fmt="time_series",
                )
            ],
            fieldConfig=rub_field(1),
        ),
        panel(
            "piechart",
            "Каналы затрат",
            16,
            4,
            8,
            9,
            [
                sql(
                    f"""select cost_tokens as "токены", cost_ci as "CI", cost_people as "люди",
                cost_infra as "инфраструктура" from mag.fact_project_margin where {where}"""
                )
            ],
            fieldConfig=rub_field(),
            options={
                "reduceOptions": {"values": True, "calcs": ["lastNotNull"]},
                "pieType": "donut",
                "legend": {"displayMode": "table", "placement": "right"},
            },
        ),
        panel(
            "timeseries",
            "Доля перезапусков и минуты CI на MR",
            0,
            13,
            24,
            7,
            [
                sql(
                    f"""select week_start::timestamp as time, rerun_share as "доля перезапусков",
                ci_min_per_pr as "минут CI на MR" from mag.fact_week where {where}
                order by 1""",
                    fmt="time_series",
                )
            ],
        ),
        panel(
            "table",
            "Задачи выше огибающей",
            0,
            20,
            24,
            8,
            [
                sql(
                    f"""select task_id as "Задача", title as "Название", cost_total as "Себестоимость",
                cost_tokens as "Токены", cost_ci as "CI", cost_people as "Люди",
                reruns as "Перезапуски", pull_requests as "PR", url as "Ссылка"
                from mag.fact_task_cost where {where} and is_drift
                order by cost_total desc"""
                )
            ],
            fieldConfig={"defaults": {"decimals": 0}, "overrides": []},
        ),
        panel(
            "table",
            "Прогноз остатка (ETC) и «что, если»",
            0,
            28,
            14,
            6,
            [
                sql(
                    f"""select etc_method as "Выбран способ", etc_manual as "ETC вручную",
                etc_run_rate as "ETC по темпу", etc_tasks as "ETC по задачам", eac as "EAC",
                margin as "Маржа", margin_x1_2 as "Маржа при ×1,2",
                margin_x1_5 as "Маржа при ×1,5", target_margin as "Целевая маржа",
                below_target as "Ниже цели"
                from mag.fact_project_margin where {where}"""
                )
            ],
            fieldConfig={"defaults": {"decimals": 0}, "overrides": []},
        ),
        panel(
            "stat",
            "Потери на неудачных запусках",
            14,
            28,
            5,
            6,
            [sql(f"select waste from mag.fact_project_margin where {where}")],
            fieldConfig=rub_field(),
        ),
        panel(
            "stat",
            "Доля неудачных запусков",
            19,
            28,
            5,
            6,
            [sql(f"select failed_share from mag.fact_project_margin where {where}")],
            fieldConfig=percent_field(),
        ),
        panel(
            "table",
            "Задачи с неудачными запусками",
            0,
            34,
            24,
            7,
            [
                sql(
                    f"""select task_id as "Задача", title as "Название", failed_runs as "Неудачных",
                runs as "Всего запусков", waste as "Потери", cost_tokens as "Токены", url as "Ссылка"
                from mag.fact_task_cost where {where} and failed_runs > 0
                order by waste desc"""
                )
            ],
            fieldConfig={"defaults": {"decimals": 0}, "overrides": []},
        ),
    ]
    return dashboard(
        "mag-project",
        "MAG · Проект",
        panels,
        [WORKSPACE_VAR, SNAPSHOT_VAR, PROJECT_VAR],
        "Себестоимость задачи против огибающей p95, каналы затрат, переделки.",
    )


def drift_register() -> dict:
    where = f"snapshot_date = {SNAP}"
    panels = [
        panel(
            "stat",
            "Хаки дороже исправления",
            0,
            0,
            6,
            4,
            [
                sql(
                    f"select count(*) filter (where cheaper_to_fix) from mag.fact_drift_entry "
                    f"where {where}"
                )
            ],
        ),
        panel(
            "stat",
            "Просроченные исключения",
            6,
            0,
            6,
            4,
            [
                sql(
                    f"select count(*) filter (where expired) from mag.fact_drift_entry where {where}"
                )
            ],
        ),
        panel(
            "stat",
            "Открытые проценты, ₽/мес",
            12,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(interest) filter (where is_open) from mag.fact_drift_entry "
                    f"where {where}"
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "stat",
            "Накоплено по открытым, ₽",
            18,
            0,
            6,
            4,
            [
                sql(
                    f"select sum(accrued) filter (where is_open) from mag.fact_drift_entry "
                    f"where {where}"
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "table",
            "Реестр по приоритету",
            0,
            4,
            24,
            10,
            [
                sql(
                    f"""select entry_id as "Запись", project_id as "Проект", kind as "Тип",
                hack_class as "Класс", title as "Описание", owner as "Владелец",
                status as "Статус", interest as "Interest, ₽/мес", principal as "Principal",
                payback_months as "Окупаемость, мес", accrued as "Накоплено",
                cheaper_to_fix as "Дешевле исправить", expired as "Просрочено",
                severity as "Тяжесть", severity_band as "Уровень", adr as "ADR",
                measured_cost as "Измерено по задачам",
                interest_breakdown::text as "Interest по каналам",
                measured_monthly as "Измерено в месяц", calibration_ratio as "Калибровка"
                from mag.fact_drift_entry where {where}
                order by cheaper_to_fix desc, expired desc, is_open desc, priority desc"""
                )
            ],
            fieldConfig={"defaults": {"decimals": 2}, "overrides": []},
        ),
        panel(
            "barchart",
            "Проценты по классам",
            0,
            14,
            12,
            8,
            [
                sql(
                    f"""select coalesce(hack_class, kind) as "Класс", sum(interest) as "₽/мес"
                from mag.fact_drift_entry where {where} and is_open group by 1 order by 2 desc"""
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "barchart",
            "Проценты по проектам",
            12,
            14,
            12,
            8,
            [
                sql(
                    f"""select project_id as "Проект", sum(interest) as "₽/мес"
                from mag.fact_drift_entry where {where} and is_open group by 1 order by 2 desc"""
                )
            ],
            fieldConfig=rub_field(),
        ),
        panel(
            "table",
            "Здоровье реестра: работает ли процесс (слайд 6)",
            0,
            22,
            24,
            6,
            [
                sql(
                    f"""select project_id as "Проект", open_entries as "Открыто",
                fixed as "Устранено", waivers as "Исключений",
                fix_rate as "Устранено за срок, доля", window_months as "Срок, мес.",
                median_lifetime_days as "Медианное время жизни, дней"
                from mag.fact_register_health where {where} order by project_id"""
                )
            ],
            fieldConfig={"defaults": {"decimals": 2}, "overrides": []},
        ),
    ]
    return dashboard(
        "mag-register",
        "MAG · Реестр дрейфов",
        panels,
        [WORKSPACE_VAR, SNAPSHOT_VAR],
        "Дрейфы и хаки: проценты, окупаемость, просрочки, классы H1–H9.",
    )


def agents() -> dict:
    where = f"snapshot_date = {SNAP}"
    panels = [
        panel(
            "table",
            "Агенты и модели",
            0,
            0,
            24,
            9,
            [
                sql(
                    f"""select project_id as "Проект", agent as "Агент", model as "Модель",
                tasks as "Задач", closed_tasks as "Закрыто", runs as "Запусков",
                failed_runs as "Неудачных", cost as "Токены, ₽",
                cost_per_closed_task as "₽ на закрытую задачу", waste as "Потери, ₽",
                cache_hit_ratio as "Доля чтения кэша",
                cache_write_share as "Запись в кэш, доля стоимости", hint as "Подсказка"
                from mag.fact_agent where {where}
                order by cost_per_closed_task desc nulls last"""
                )
            ],
            fieldConfig=table_field(
                2,
                percents=("Доля чтения кэша", "Запись в кэш, доля стоимости"),
                counts=("Задач", "Закрыто", "Запусков", "Неудачных"),
            ),
        ),
        panel(
            "barchart",
            "₽ на закрытую задачу по агентам",
            0,
            9,
            12,
            8,
            [
                sql(
                    f"""select project_id || ' · ' || replace(agent, 'claude-code/', '')
                || ' · ' || replace(model, 'claude-', '') as "Агент",
                cost_per_closed_task as "₽"
                from mag.fact_agent where {where} and cost_per_closed_task is not null
                order by 2 desc"""
                )
            ],
            fieldConfig=rub_field(),
            options=BAR_LABELS,
        ),
        panel(
            "barchart",
            "Эффективность кэша",
            12,
            9,
            12,
            8,
            [
                sql(
                    f"""select project_id || ' · ' || replace(agent, 'claude-code/', '')
                || ' · ' || replace(model, 'claude-', '') as "Агент",
                cache_hit_ratio as "Доля чтения кэша",
                cache_write_share as "Запись в кэш, доля стоимости"
                from mag.fact_agent where {where} and cache_hit_ratio is not null"""
                )
            ],
            fieldConfig=percent_field(),
            options=BAR_LABELS,
        ),
        panel(
            "timeseries",
            "₽ на закрытую задачу по снимкам",
            0,
            17,
            24,
            8,
            [
                sql(
                    f"""select snapshot_date::timestamp as time, agent || ' · ' || model as metric,
               cost_per_closed_task as value from mag.fact_agent
               where cost_per_closed_task is not null and {WS} order by 1""",
                    fmt="time_series",
                )
            ],
            fieldConfig=rub_field(),
        ),
    ]
    return dashboard(
        "mag-agents",
        "MAG · Агенты",
        panels,
        [WORKSPACE_VAR, SNAPSHOT_VAR],
        "Себестоимость по агентам и моделям, неудачные запуски, эффективность кэша.",
    )


def health() -> dict:
    panels = [
        panel(
            "stat",
            "Возраст последнего снимка, дней",
            0,
            0,
            6,
            4,
            [
                sql(
                    f"select current_date - max(snapshot_date) as days from mag.dim_snapshot where {WS}"
                )
            ],
            fieldConfig={
                "defaults": {
                    "thresholds": {
                        "mode": "absolute",
                        "steps": [{"color": "green", "value": None}, {"color": "red", "value": 8}],
                    }
                },
                "overrides": [],
            },
        ),
        panel(
            "stat",
            "Неудачных запусков за 7 дней",
            6,
            0,
            6,
            4,
            [
                sql(
                    f"select count(*) from mag.run where result <> 'ok' and {WS} "
                    "and finished_at > now() - interval '7 days'"
                )
            ],
        ),
        panel(
            "stat",
            "Источников недоступно в последнем снимке",
            12,
            0,
            6,
            4,
            [
                sql(
                    f"""select count(*) from mag.source_status where run_id = (
                 select run_id from mag.run where command = 'snapshot' and {WS}
                 order by started_at desc limit 1) and status <> 'ok'"""
                )
            ],
        ),
        panel(
            "stat",
            "Записей без цены в последнем снимке",
            18,
            0,
            6,
            4,
            [
                sql(
                    f"""select count(*) from mag.dim_snapshot, jsonb_array_elements_text(warnings) w
                where snapshot_date = {LATEST} and w like 'Нет цены%'"""
                )
            ],
        ),
        panel(
            "table",
            "Запуски",
            0,
            4,
            14,
            9,
            [
                sql(
                    f"""select started_at as "Начало", command as "Команда", result as "Итог",
               duration_ms as "мс", records as "Записей", error as "Ошибка"
               from mag.run where {WS} order by started_at desc limit 100"""
                )
            ],
        ),
        panel(
            "table",
            "Источники по запускам",
            14,
            4,
            10,
            9,
            [
                sql(
                    f"""select r.started_at as "Запуск", s.source as "Источник", s.status as "Статус",
               s.records as "Записей", s.reason as "Причина"
               from mag.source_status s join mag.run r using (run_id)
               where r.{WS} order by r.started_at desc limit 100"""
                )
            ],
        ),
        panel(
            "timeseries",
            "Длительность запусков (VictoriaMetrics)",
            0,
            13,
            12,
            8,
            [
                {
                    "refId": "A",
                    "datasource": VM,
                    "expr": "max by (command) (mag_run_duration_ms_milliseconds)",
                    "legendFormat": "{{command}}",
                }
            ],
            fieldConfig={"defaults": {"unit": "ms"}, "overrides": []},
        ),
        panel(
            "logs",
            "Логи MAG (Loki)",
            12,
            13,
            12,
            8,
            [{"refId": "A", "datasource": LOKI, "expr": '{service_name="mag"}'}],
        ),
    ]
    return dashboard(
        "mag-health",
        "MAG · Здоровье",
        panels,
        [WORKSPACE_VAR],
        "Свежесть данных, запуски, источники, логи и метрики MAG.",
    )


# --- оповещения


def rule(uid, title, query, threshold, summary, severity, kind) -> dict:
    return {
        "uid": uid,
        "title": title,
        "condition": "C",
        "for": "0m",
        "noDataState": "OK",
        "execErrState": "Error",
        "annotations": {"summary": summary},
        "labels": {"severity": severity, "kind": kind, "service": "mag"},
        "data": [
            {
                "refId": "A",
                "datasourceUid": "mag-pg",
                "relativeTimeRange": {"from": 600, "to": 0},
                "model": {
                    "refId": "A",
                    "format": "table",
                    "rawQuery": True,
                    "editorMode": "code",
                    "rawSql": " ".join(query.split()),
                },
            },
            {
                "refId": "C",
                "datasourceUid": "__expr__",
                "model": {
                    "refId": "C",
                    "type": "threshold",
                    "expression": "A",
                    "conditions": [{"evaluator": {"type": "gt", "params": [threshold]}}],
                },
            },
        ],
    }


ALERT_RULES = [
    (
        "mag-margin-below-target",
        "Маржа проекта ниже целевой",
        f"""select workspace, project_id, (target_margin - margin_pct)::float as value
         from mag.fact_project_margin
         where {LATEST_PAIR} and below_target""",
        0,
        "Прогноз маржи проекта {{ $labels.project_id }} ниже целевой",
        "critical",
        "business",
    ),
    (
        "mag-drift-two-weeks",
        "Дрейф себестоимости две недели подряд",
        f"""select workspace, project_id, count(*)::float as value from (
           select workspace, project_id, is_drift,
                  row_number() over (partition by workspace, project_id
                                     order by week_start desc) as rn
           from mag.fact_week where {LATEST_PAIR}) w
         where rn <= 2 and is_drift group by workspace, project_id""",
        1,
        "Себестоимость задач выше огибающей × порог две недели подряд: проект {{ $labels.project_id }}",
        "warning",
        "business",
    ),
    (
        "mag-mlr-high",
        "MLR проекта выше порога",
        f"""select workspace, project_id, mlr::float as value from mag.fact_project_margin
         where {LATEST_PAIR} and mlr is not null""",
        0.05,
        "MLR проекта {{ $labels.project_id }} выше 5%",
        "warning",
        "business",
    ),
    (
        "mag-waiver-expired",
        "Просроченное исключение",
        f"""select workspace, project_id, count(*)::float as value from mag.fact_drift_entry
         where {LATEST_PAIR} and expired group by workspace, project_id""",
        0,
        "Есть просроченные записи реестра: проект {{ $labels.project_id }}",
        "warning",
        "business",
    ),
    (
        "mag-hack-cheaper-to-fix",
        "Хак дороже исправления",
        f"""select workspace, project_id, count(*)::float as value from mag.fact_drift_entry
         where {LATEST_PAIR} and cheaper_to_fix group by workspace, project_id""",
        0,
        "Накопленные проценты хака больше стоимости исправления: проект {{ $labels.project_id }}",
        "warning",
        "business",
    ),
    (
        "mag-data-stale",
        "Данные MAG устарели",
        "select workspace, (current_date - max(snapshot_date))::float as value "
        "from mag.dim_snapshot group by workspace",
        8,
        "Последний снимок старше 8 дней: дашборды показывают старые цифры",
        "critical",
        "technical",
    ),
    (
        "mag-run-failed",
        "Запуск MAG упал",
        """select workspace, command, count(*)::float as value from mag.run
        where result <> 'ok' and finished_at > now() - interval '1 day'
        group by workspace, command""",
        0,
        "Команда {{ $labels.command }} завершилась ошибкой за последние сутки",
        "critical",
        "technical",
    ),
    (
        "mag-source-down",
        "Источник недоступен два запуска подряд",
        """select workspace, source, count(*)::float as value from (
          select s.workspace, s.source, s.status,
                 row_number() over (partition by s.workspace, s.source order by r.started_at desc) as rn
          from mag.source_status s join mag.run r using (run_id)
          where r.command = 'snapshot') x
        where rn <= 2 and status <> 'ok' group by workspace, source""",
        1,
        "Источник {{ $labels.source }} недоступен два снимка подряд",
        "critical",
        "technical",
    ),
    (
        "mag-missing-price",
        "Нет цены для модели или роли",
        f"""select workspace, count(*)::float as value from mag.dim_snapshot,
           jsonb_array_elements_text(warnings) w
         where {LATEST_PAIR} and w like 'Нет цены%' group by workspace""",
        0,
        "В последнем снимке есть записи без цены — они не вошли в затраты",
        "warning",
        "technical",
    ),
]


def alerts() -> dict:
    groups = {}
    for uid, title, query, threshold, summary, severity, kind in ALERT_RULES:
        groups.setdefault(kind, []).append(
            rule(uid, title, query, threshold, summary, severity, kind)
        )
    return {
        "apiVersion": 1,
        "groups": [
            {"orgId": 1, "name": f"mag-{kind}", "folder": "MAG", "interval": "1m", "rules": rules}
            for kind, rules in groups.items()
        ],
    }


DASHBOARDS = {
    "agents.json": agents,
    "portfolio.json": portfolio,
    "project.json": project,
    "drift-register.json": drift_register,
    "health.json": health,
}


def render() -> dict[Path, str]:
    files = {
        OUT / name: json.dumps(build(), ensure_ascii=False, indent=2) + "\n"
        for name, build in DASHBOARDS.items()
    }
    sys.path.insert(0, str(ROOT / "src"))
    from mag import mart

    files[INIT_SQL] = (
        "-- Сгенерировано scripts/build_dashboards.py из mag.mart.MIGRATIONS — не править руками.\n"
        + "".join(
            f"\n-- миграция {n}\n{sql.strip()}\n"
            f"insert into mag.schema_version (version) values ({n}) on conflict do nothing;\n"
            for n, sql in enumerate(mart.MIGRATIONS, start=1)
        )
    )
    files[ALERTS] = (
        "# Сгенерировано scripts/build_dashboards.py — не править руками.\n"
        + yaml.safe_dump(alerts(), allow_unicode=True, sort_keys=False, width=1000)
    )
    return files


def main(argv: list[str]) -> int:
    files = render()
    if "--check" in argv:
        stale = [
            str(p.relative_to(ROOT))
            for p, text in files.items()
            if not p.exists() or p.read_text(encoding="utf-8") != text
        ]
        if stale:
            print(
                "Устарели (запустите scripts/build_dashboards.py): " + ", ".join(stale),
                file=sys.stderr,
            )
            return 1
        print(f"Дашборды и оповещения актуальны ({len(files)} файлов)")
        return 0
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"записан {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
