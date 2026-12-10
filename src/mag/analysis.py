"""Расчёт модели отчёта по снимку (спецификации margin-report и drift-register).

Результат — словарь, который читают отчёт, витрина и выгрузка FOCUS.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from mag import register
from mag.cost import PriceBook, as_date
from mag.provenance import ASSUMED, ESTIMATED, MEASURED, NO_DATA, Value, dec, total, weakest
from mag.snapshot import Snapshot

CHANNELS = ("tokens", "ci", "people", "infra")
FAILED = {"failed", "error", "cancelled", "timeout"}
OPEN_EXCLUDED = {"done", "cancelled"}
ETC_METHODS = ("manual", "run_rate", "tasks")
# Какой канал затрат пропадает, если источник этого типа недоступен.
SOURCE_CHANNEL = {
    "multica": "tokens",
    "claude_code": "tokens",
    "ci_postgres": "ci",
    "github_actions": "ci",
    "manual": "people",
}


def percentile(values: list[Decimal], q: float) -> Decimal | None:
    """Ближайший ранг: p95 из 20 значений — 19-е по возрастанию."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(q * len(ordered)))
    return ordered[rank - 1]


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _project_label(project: dict) -> str:
    return project.get("label") or ASSUMED


def _contract_months(project: dict) -> Decimal | None:
    start, end = as_date(project.get("started_at")), as_date(project.get("ends_at"))
    if not start or not end or end <= start:
        return None
    months = register.months_between(start, end + timedelta(days=1))
    return months if months > 0 else None


def build(snapshot: Snapshot, settings: dict, drifts: list[dict]) -> dict:
    data = snapshot.data
    report_date = as_date(f"{snapshot.date[:4]}-{snapshot.date[4:6]}-{snapshot.date[6:8]}")
    prices = PriceBook(data.get("price", []))
    drift_cfg = settings.get("drift", {})
    warnings: list[str] = []
    lost = {
        SOURCE_CHANNEL[s.get("type", name)]
        for name, s in snapshot.source_status().items()
        if s.get("status") != "ok" and s.get("type", name) in SOURCE_CHANNEL
    }
    for name, s in snapshot.source_status().items():
        if s.get("status") != "ok":
            warnings.append(
                f"Источник «{name}» недоступен: {s.get('reason') or 'причина не указана'}"
            )

    tasks = {t["id"]: t for t in data.get("task", [])}
    pr_task = {pr["id"]: pr.get("task_id") for pr in data.get("pull_request", [])}

    # --- себестоимость задач по каналам
    task_cost: dict[str, dict[str, list[Value]]] = defaultdict(lambda: defaultdict(list))
    task_runs: dict[str, dict] = defaultdict(lambda: {"runs": 0, "reruns": 0, "aggregate": False})
    project_cost: dict[str, dict[str, list[Value]]] = defaultdict(lambda: defaultdict(list))
    project_of_task = {tid: t["project_id"] for tid, t in tasks.items()}
    # Затраты с датой — для темпа затрат (ETC по темпу).
    dated: dict[str, list[tuple[date, Value]]] = defaultdict(list)
    failed_cost: dict[str, list[Value]] = defaultdict(list)
    run_facts: list[dict] = []  # для разреза по агентам и моделям

    for run in data.get("agent_run", []):
        value = prices.token_cost(run)
        tid = run["task_id"]
        run_facts.append(
            {
                "task": tid,
                "agent": run.get("agent") or "без агента",
                "model": str(run.get("model") or "unknown"),
                "aggregate": bool(run.get("is_aggregate")),
                "failed": str(run.get("status") or "").lower() in FAILED,
                "breakdown": prices.token_breakdown(run),
                "tokens": {
                    k: int(run.get(f"{k}_tokens") or 0)
                    for k in ("input", "output", "cache_read", "cache_write")
                },
            }
        )
        task_cost[tid]["tokens"].append(value)
        stats = task_runs[tid]
        if run.get("is_aggregate"):
            stats["aggregate"] = True
        else:
            stats["runs"] += 1
            stats["reruns"] += 1 if run.get("is_rerun") else 0
            if str(run.get("status") or "").lower() in FAILED:
                stats["failed"] = stats.get("failed", 0) + 1
                if value.known and value.amount:
                    failed_cost[tid].append(value)
        if tid in project_of_task:
            project_cost[project_of_task[tid]]["tokens"].append(value)
            dated[project_of_task[tid]].append((as_date(run.get("started_at")), value))

    ci_lines = defaultdict(list)
    known_projects = {p["id"] for p in data.get("project", [])}
    stray = sum(
        (
            dec(line["rub"])
            for line in data.get("cost_line", [])
            if line["project_id"] not in known_projects
        ),
        Decimal(0),
    )
    if stray:
        warnings.append(f"Нераспределённые затраты из счетов: {stray:,.0f} ₽".replace(",", " "))
    for line in data.get("cost_line", []):
        channel = "ci" if line["category"] == "ci" else "infra"
        if channel == "ci":
            ci_lines[line["project_id"]].append(Value(dec(line["rub"]), MEASURED))
        else:
            project_cost[line["project_id"]]["infra"].append(Value(dec(line["rub"]), MEASURED))
        dated[line["project_id"]].append((as_date(line["date"]), Value(dec(line["rub"]), MEASURED)))

    ci_minutes: dict[str, Decimal] = defaultdict(Decimal)
    task_minutes: dict[str, Decimal] = defaultdict(Decimal)
    for job in data.get("ci_job", []):
        minutes = dec(job.get("duration_s")) / Decimal(60)
        ci_minutes[job["project_id"]] += minutes
        tid = job.get("task_id") or pr_task.get(job.get("pull_request_id"))
        if tid:
            task_minutes[tid] += minutes
        if job["project_id"] not in ci_lines:
            value = prices.ci_cost(job)
            project_cost[job["project_id"]]["ci"].append(value)
            dated[job["project_id"]].append((as_date(job.get("started_at")), value))
            if tid:
                task_cost[tid]["ci"].append(value)
    for project_id, lines in ci_lines.items():
        billed = total(lines)
        project_cost[project_id]["ci"].append(billed)
        minutes = ci_minutes.get(project_id) or Decimal(0)
        for tid, used in task_minutes.items():
            if project_of_task.get(tid) == project_id and minutes:
                share = billed.scale(used / minutes)
                task_cost[tid]["ci"].append(Value(share.amount, weakest(share.label, ESTIMATED)))

    hours = defaultdict(lambda: {"billable": Decimal(0), "non_billable": Decimal(0)})
    for log in data.get("worklog", []):
        value = prices.hour_cost(log)
        project_cost[log["project_id"]]["people"].append(value)
        dated[log["project_id"]].append((as_date(log.get("date")), value))
        if log.get("task_id"):
            task_cost[log["task_id"]]["people"].append(value)
        bucket = "non_billable" if log.get("billable") is False else "billable"
        hours[log["project_id"]][bucket] += dec(log.get("hours"))

    warnings.extend(prices.warnings())
    for task in data.get("task", []):
        if task.get("usage_unreported_runs"):
            warnings.append(
                f"Задача {task['id']}: {task['usage_unreported_runs']} запусков без данных "
                "о токенах — затраты по ней занижены"
            )

    # --- строки задач
    task_rows = []
    task_total: dict[str, Value] = {}
    for tid, task in tasks.items():
        channels = {
            c: Value.missing() if c in lost else total(task_cost[tid][c])
            for c in ("tokens", "ci", "people")
        }
        value = total(list(channels.values()))
        task_total[tid] = value
        stats = task_runs[tid]
        waste = _waste(stats, failed_cost.get(tid, []), channels["tokens"])
        task_rows.append(
            {
                "id": tid,
                "project_id": task["project_id"],
                "title": task.get("title") or "",
                "status": task.get("status"),
                "url": task.get("url"),
                "created_at": task.get("created_at"),
                "closed_at": task.get("closed_at"),
                "closed": as_date(task.get("closed_at")),
                "channels": channels,
                "total": value,
                "runs": stats["runs"],
                # Перезапуски считаются по записям запусков; если их нет — «нет данных».
                "reruns": stats["reruns"] if stats["runs"] else None,
                "aggregate": stats["aggregate"],
                "failed_runs": stats.get("failed", 0),
                "waste": waste,
                "pull_requests": [
                    pr.get("url") or pr["id"]
                    for pr in data.get("pull_request", [])
                    if pr.get("task_id") == tid
                ],
                "is_drift": False,
            }
        )

    # --- реестр
    problems = register.validate(drifts)
    warnings.extend(problems)
    entries = (
        register.evaluate(
            drifts,
            report_date,
            task_total,
            hour_price=lambda role: (
                prices.lookup("hour", role, report_date)
                or prices.lookup("hour", "default", report_date)
            ),
        )
        if not problems
        else []
    )
    for entry in entries:
        warnings.extend(entry["warnings"])

    # --- проекты
    projects_out = []
    for project in data.get("project", []):
        pid = project["id"]
        label = _project_label(project)
        costs = {c: Value.missing() if c in lost else total(project_cost[pid][c]) for c in CHANNELS}
        actual = total(list(costs.values()))
        rate = project.get("client_rate_per_hour")
        open_entries = [e for e in entries if e["project_id"] == pid and e["is_open"]]
        interest = total([e["interest"] for e in open_entries], ASSUMED)
        drift_task_ids = {t for e in open_entries for t in e["task_ids"]}
        drift_cost = total([task_total[t] for t in drift_task_ids if t in task_total])
        project_tasks = [t for t in task_rows if t["project_id"] == pid]
        runs_total = sum(t["runs"] for t in project_tasks)
        failed_total = sum(t["failed_runs"] for t in project_tasks)
        row = {
            "id": pid,
            "name": project.get("name"),
            "waste": total([t["waste"] for t in project_tasks]),
            "failed_runs": failed_total,
            "failed_share": (
                Value(Decimal(failed_total) / Decimal(runs_total), MEASURED)
                if runs_total
                else Value.missing()
            ),
            "contract": project["contract"],
            "cost_center": project.get("cost_center") or "unassigned",
            "costs": costs,
            "actual": actual,
            "drift_cost": drift_cost,
            "interest": interest,
            "open_entries": len(open_entries),
        }
        if not project.get("cost_center"):
            warnings.append(f"Проект «{pid}» без центра затрат: в выгрузках — unassigned")
        if project["contract"] == "fixed_price":
            price = Value(dec(project.get("price")), label) if project.get("price") else None
            etc = (
                Value(dec(project["etc_rub"]), ASSUMED)
                if project.get("etc_rub") is not None
                else None
            )
            forecast = _forecast(
                project,
                project_tasks,
                dated[pid],
                report_date,
                int(drift_cfg.get("forecast_weeks", 4)),
            )
            forecast["manual"] = etc or Value.missing()
            method = project.get("etc_method") or ("manual" if etc else "run_rate")
            chosen = forecast[method]
            eac = actual + chosen if chosen.known else Value.missing()
            margin = (price - eac) if price else Value.missing()
            months = _contract_months(project)
            monthly = price.scale(Decimal(1) / months) if price and months else Value.missing()

            row.update(
                revenue=price or Value.missing(),
                etc=chosen,
                etc_method=method,
                etc_options=forecast,
                eac=eac,
                margin=margin,
                margin_pct=margin.ratio(price) if price else Value.missing(),
                margin_x1_2=_what_if(price, actual, chosen, "1.2"),
                margin_x1_5=_what_if(price, actual, chosen, "1.5"),
                monthly_revenue=monthly,
                write_off_risk=Value.missing(),
                pass_through=Value.missing(),
            )
        else:
            invoices = [i for i in data.get("invoice", []) if i["project_id"] == pid]
            if invoices:
                revenue = total([Value(dec(i["amount_rub"]), MEASURED) for i in invoices])
                months_seen = {as_date(i["period_start"]).strftime("%Y-%m") for i in invoices}
            elif rate:
                revenue = Value(hours[pid]["billable"] * dec(rate), weakest(MEASURED, label))
                months_seen = {
                    as_date(w["date"]).strftime("%Y-%m")
                    for w in data.get("worklog", [])
                    if w["project_id"] == pid and w.get("billable") is not False
                }
            else:
                revenue, months_seen = Value.missing(), set()
            agent = costs["tokens"] + costs["ci"] + costs["infra"]
            passed = bool(project.get("pass_through_agent_costs"))
            margin = revenue - (costs["people"] if passed else actual)
            write_off = (
                Value(hours[pid]["non_billable"] * dec(rate), weakest(MEASURED, label))
                if rate
                else Value.missing()
            )
            monthly = (
                revenue.scale(Decimal(1) / Decimal(len(months_seen)))
                if revenue.known and months_seen
                else Value.missing()
            )
            row.update(
                revenue=revenue,
                etc=Value.missing(),
                etc_method=None,
                etc_options={m: Value.missing() for m in ETC_METHODS},
                margin_x1_2=Value.missing(),
                margin_x1_5=Value.missing(),
                eac=Value.missing(),
                margin=margin,
                margin_pct=margin.ratio(revenue),
                monthly_revenue=monthly,
                write_off_risk=write_off,
                pass_through=agent if passed else Value(Decimal(0), MEASURED),
                client_drift_money=drift_cost,
            )
        row["mlr"] = (
            interest.ratio(row["monthly_revenue"]) if open_entries else Value(Decimal(0), ASSUMED)
        )
        if open_entries and not row["monthly_revenue"].known:
            row["mlr"] = Value.missing()
        target = project.get("target_margin")
        row["target_margin"] = dec(target) if target is not None else None
        row["below_target"] = bool(
            target is not None
            and row["margin_pct"].known
            and row["margin_pct"].amount < dec(target)
        )
        row["drift"] = _drift(pid, task_rows, data, report_date, drift_cfg)
        projects_out.append(row)

    agents_out = _agents(run_facts, task_rows, settings.get("agents") or {})
    for row in projects_out:
        ratios = [
            e["calibration_ratio"].amount
            for e in entries
            if e["project_id"] == row["id"]
            and e["calibration_ratio"] is not None
            and e["calibration_ratio"].known
        ]
        row["calibration"] = (
            Value(sum(ratios, Decimal(0)) / Decimal(len(ratios)), ESTIMATED)
            if ratios
            else Value.missing()
        )
        row["register_health"] = register.health(
            [e for e in entries if e["project_id"] == row["id"]],
            report_date,
            int((settings.get("register") or {}).get("fix_window_months", 4)),
        )
    totals = {
        key: total([p[key] for p in projects_out])
        for key in ("revenue", "actual", "drift_cost", "interest")
    }
    return {
        "snapshot_date": report_date.isoformat(),
        "captured_at": snapshot.manifest.get("captured_at"),
        "sources": snapshot.source_status(),
        "warnings": warnings,
        "projects": projects_out,
        "tasks": task_rows,
        "register": entries,
        "agents": agents_out,
        "totals": totals,
        "settings": drift_cfg,
    }


def _agents(run_facts: list[dict], task_rows: list[dict], cfg: dict) -> list[dict]:
    """Разрез по проекту, агенту и модели (спецификация agent-efficiency)."""
    write_limit = Decimal(str(cfg.get("cache_write_share", 0.5)))
    hit_limit = Decimal(str(cfg.get("cache_hit_ratio", 0.8)))
    tasks = {t["id"]: t for t in task_rows}
    keys_of_task: dict[str, set] = defaultdict(set)
    groups: dict[tuple, dict] = {}
    for fact in run_facts:
        task = tasks.get(fact["task"])
        if task is None:
            continue
        key = (task["project_id"], fact["agent"], fact["model"])
        if fact["aggregate"] and fact["model"] == "provider-priced":
            # Цена провайдера не говорит о модели: относим к агенту с его основной моделью.
            continue
        keys_of_task[fact["task"]].add(key)
        g = groups.setdefault(
            key,
            {"runs": 0, "failed": 0, "tokens": defaultdict(int), "cost": defaultdict(list)},
        )
        if not fact["aggregate"]:
            g["runs"] += 1
            g["failed"] += 1 if fact["failed"] else 0
        for k, v in fact["tokens"].items():
            g["tokens"][k] += v
        for k, v in fact["breakdown"].items():
            g["cost"][k].append(v)
    out = []
    for key, g in sorted(groups.items()):
        project_id, agent, model = key
        mine = [t for tid, keys in keys_of_task.items() if key in keys for t in [tasks[tid]]]

        def share(t: dict) -> Decimal:
            return Decimal(1) / Decimal(len(keys_of_task[t["id"]]))

        split = any(len(keys_of_task[t["id"]]) > 1 for t in mine)
        label = ESTIMATED if split else MEASURED
        cost = total([t["channels"]["tokens"].scale(share(t)) for t in mine])
        closed = [t for t in mine if t["closed"]]
        closed_cost = total([t["channels"]["tokens"].scale(share(t)) for t in closed])
        per_closed = (
            Value(closed_cost.amount / Decimal(len(closed)), weakest(closed_cost.label, label))
            if closed
            else Value.missing()
        )
        tok = g["tokens"]
        context = tok["input"] + tok["cache_read"] + tok["cache_write"]
        hit = Decimal(tok["cache_read"]) / Decimal(context) if context else None
        costs = {k: total(v) for k, v in g["cost"].items()}
        all_cost = sum((v.amount for v in costs.values() if v.known), Decimal(0))
        write_share = (
            costs["cache_write"].amount / all_cost
            if all_cost and "cache_write" in costs and costs["cache_write"].known
            else None
        )
        hint = None
        if write_share is not None and hit is not None:
            if write_share > write_limit and hit < hit_limit:
                hint = (
                    "контекст плохо переиспользуется: запись в кэш — "
                    f"{write_share * 100:.0f}% стоимости при доле чтения {hit:.2f}"
                )
        out.append(
            {
                "project_id": project_id,
                "agent": agent,
                "model": model,
                "tasks": len(mine),
                "closed_tasks": len(closed),
                "runs": g["runs"],
                "failed_runs": g["failed"],
                "cost": Value(cost.amount, weakest(cost.label, label)),
                "cost_per_closed_task": per_closed,
                "waste": total([t["waste"].scale(share(t)) for t in mine]),
                "cache_hit_ratio": hit,
                "cache_write_share": write_share,
                "hint": hint,
            }
        )
    return out


def _what_if(price: Value | None, actual: Value, etc: Value, factor: str) -> Value:
    """Маржа, если оставшиеся затраты вырастут в factor раз (слайд 9)."""
    if not price or not etc.known:
        return Value.missing()
    return price - (actual + etc.scale(Decimal(factor)))


def _waste(stats: dict, failed: list[Value], tokens: Value) -> Value:
    """Потери на неудачных запусках задачи (спецификация agent-waste)."""
    if failed:
        return total(failed)
    if stats.get("failed") and stats["runs"] and tokens.known:
        share = Decimal(stats["failed"]) / Decimal(stats["runs"])
        return Value(tokens.amount * share, weakest(tokens.label, ESTIMATED))
    return Value(Decimal(0), MEASURED)


def _forecast(
    project: dict, tasks: list[dict], dated: list, report_date: date, weeks: int
) -> dict[str, Value]:
    """ETC по темпу затрат и по открытым задачам (спецификация margin-forecast)."""
    start = report_date - timedelta(weeks=weeks)
    window = [(d, v) for d, v in dated if d and start < d <= report_date and v.known]
    run_rate = Value.missing()
    ends = as_date(project.get("ends_at"))
    if window and ends:
        # Окно — полные weeks недель; короче только если договор начался внутри окна.
        began = as_date(project.get("started_at"))
        span_start = max(start, began - timedelta(days=1)) if began else start
        span_days = max((report_date - span_start).days, 7)
        spent = total([v for _, v in window])
        weekly = spent.scale(Decimal(7) / Decimal(span_days))
        remaining_weeks = Decimal(max((ends - report_date).days, 0)) / Decimal(7)
        run_rate = Value(weekly.amount * remaining_weeks, weakest(weekly.label, ESTIMATED))
    closed = [
        t["total"].amount
        for t in tasks
        if t["closed"] and start < t["closed"] <= report_date and t["total"].known
    ]
    open_count = sum(1 for t in tasks if str(t.get("status") or "").lower() not in OPEN_EXCLUDED)
    by_tasks = Value(percentile(closed, 0.5) * open_count, ESTIMATED) if closed else Value.missing()
    return {"run_rate": run_rate, "tasks": by_tasks}


def _window_stats(tasks: list[dict], prs: list[dict], jobs: list[dict], start: date, end: date):
    chosen = [t for t in tasks if t["closed"] and start < t["closed"] <= end]
    # Доля перезапусков = перезапуски / все запуски; агрегированные задачи не входят.
    with_runs = [t for t in chosen if t["reruns"] is not None and t["runs"]]
    runs = sum(t["runs"] for t in with_runs)
    reruns = (
        Value(Decimal(sum(t["reruns"] for t in with_runs)) / Decimal(runs), MEASURED)
        if runs
        else Value.missing()
    )
    merged = [
        p for p in prs if as_date(p.get("merged_at")) and start < as_date(p["merged_at"]) <= end
    ]
    minutes = sum(
        (
            dec(j.get("duration_s")) / Decimal(60)
            for j in jobs
            if as_date(j.get("started_at")) and start < as_date(j["started_at"]) <= end
        ),
        Decimal(0),
    )
    ci_per_pr = Value(minutes / Decimal(len(merged)), MEASURED) if merged else Value.missing()
    return chosen, reruns, ci_per_pr


def _drift(pid: str, task_rows: list[dict], data: dict, report_date: date, cfg: dict) -> dict:
    baseline_weeks = int(cfg.get("baseline_weeks", 4))
    eval_weeks = int(cfg.get("eval_weeks", 2))
    threshold = Decimal(str(cfg.get("threshold", 1.2)))
    min_sample = int(cfg.get("min_sample", 20))

    tasks = [t for t in task_rows if t["project_id"] == pid]
    prs = [p for p in data.get("pull_request", []) if p["project_id"] == pid]
    jobs = [j for j in data.get("ci_job", []) if j["project_id"] == pid]
    eval_start = report_date - timedelta(weeks=eval_weeks)
    base_start = eval_start - timedelta(weeks=baseline_weeks)

    base, base_reruns, base_ci = _window_stats(tasks, prs, jobs, base_start, eval_start)
    recent, eval_reruns, eval_ci = _window_stats(tasks, prs, jobs, eval_start, report_date)
    base_costs = [t["total"].amount for t in base if t["total"].known]
    envelope, note = None, None
    if len(base_costs) >= min_sample:
        envelope = percentile(base_costs, 0.95)
    else:
        note = f"мало данных для огибающей: {len(base_costs)} задач при минимуме {min_sample}"

    limit = envelope * threshold if envelope is not None else None
    drift_tasks = []
    if limit is not None:
        for task in recent:
            if task["total"].known and task["total"].amount > limit:
                task["is_drift"] = True
                drift_tasks.append(task["id"])

    weeks = []
    closed = [t for t in tasks if t["closed"]]
    if closed:
        first = week_start(min(t["closed"] for t in closed))
        current = first
        while current <= report_date:
            end = current + timedelta(days=7)
            chosen, reruns, ci_per_pr = _window_stats(
                tasks, prs, jobs, current - timedelta(days=1), end - timedelta(days=1)
            )
            costs = [t["total"].amount for t in chosen if t["total"].known]
            p95 = percentile(costs, 0.95)
            weeks.append(
                {
                    "week_start": current.isoformat(),
                    "tasks_closed": len(chosen),
                    "cost_p50": percentile(costs, 0.5),
                    "cost_p95": p95,
                    "rerun_share": reruns,
                    "ci_min_per_pr": ci_per_pr,
                    "is_drift": bool(limit is not None and p95 is not None and p95 > limit),
                }
            )
            current = end
    return {
        "envelope": envelope,
        "threshold": threshold,
        "limit": limit,
        "note": note,
        "baseline_tasks": len(base_costs),
        "drift_tasks": drift_tasks,
        "rerun_share": {"base": base_reruns, "eval": eval_reruns},
        "ci_per_pr": {"base": base_ci, "eval": eval_ci},
        "weeks": weeks,
        "label": ESTIMATED if envelope is not None else NO_DATA,
    }
