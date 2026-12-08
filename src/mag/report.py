"""Отчёт по портфелю: Markdown и один HTML-файл без внешних запросов."""

from __future__ import annotations

import html
from decimal import Decimal

from mag.provenance import NO_DATA, Value

CONTRACT = {"fixed_price": "fixed price", "tm": "T&M"}
CHANNEL = {"tokens": "токены", "ci": "CI", "people": "люди", "infra": "инфраструктура"}


def rub(value: Value | None, label: bool = True) -> str:
    if value is None or not value.known:
        return NO_DATA
    text = f"{value.amount:,.0f}".replace(",", " ") + " ₽"
    return f"{text} ({value.label})" if label else text


def pct(value: Value | None) -> str:
    if value is None or not value.known:
        return NO_DATA
    return f"{value.amount * 100:.1f}% ({value.label})"


def num(value: Decimal | None, places: int = 1) -> str:
    return NO_DATA if value is None else f"{value:,.{places}f}".replace(",", " ")


def plain(value: Value | None, places: int = 2) -> str:
    if value is None or not value.known:
        return NO_DATA
    return f"{value.amount:.{places}f}"


def _breakdown(parts: dict) -> str:
    if not parts:
        return "—"
    return " + ".join(f"{ch} {rub(v, label=False)}" for ch, v in parts.items())


def _calibration(r: dict) -> str:
    ratio = r["calibration_ratio"]
    if ratio is None or not ratio.known:
        return "—"
    return f"измерено {rub(r['measured_monthly'], label=False)}/мес (×{ratio.amount:.2f})"


def _target(p: dict) -> str:
    if p.get("target_margin") is None:
        return "не задана"
    text = f"{p['target_margin'] * 100:.0f}%"
    return f"{text} — ниже цели" if p["below_target"] else f"{text} — в норме"


def sections(model: dict) -> list[tuple[str, list[str], list[list[str]]]]:
    """Разделы отчёта как таблицы: (заголовок, колонки, строки)."""
    out = []
    out.append(
        (
            "Портфель",
            [
                "Проект",
                "Договор",
                "Выручка",
                "Затраты поставки",
                "Маржа",
                "Маржа, %",
                "Затраты на дрейф",
                "MLR",
                "Цель",
            ],
            [
                [
                    p["name"] or p["id"],
                    CONTRACT[p["contract"]],
                    rub(p["revenue"]),
                    rub(p["actual"]),
                    rub(p["margin"]),
                    pct(p["margin_pct"]),
                    rub(p["drift_cost"]),
                    pct(p["mlr"]),
                    _target(p),
                ]
                for p in model["projects"]
            ],
        )
    )
    register = [r for r in model["register"] if r["is_open"]][:5]
    out.append(
        (
            "Что исправлять первым",
            [
                "Запись",
                "Проект",
                "Interest, ₽/мес",
                "Principal",
                "Окупаемость, мес",
                "Накоплено",
                "Владелец",
                "Флаги",
            ],
            [
                [
                    f"{r['id']}: {r['title']}",
                    r["project_id"],
                    rub(r["interest"], label=False),
                    rub(r["principal"], label=False),
                    plain(r["payback_months"]),
                    rub(r["accrued"], label=False),
                    r["owner"],
                    ", ".join(
                        flag
                        for flag, on in (
                            ("дешевле исправить", r["cheaper_to_fix"]),
                            ("просрочено", r["expired"]),
                        )
                        if on
                    ),
                ]
                for r in register
            ],
        )
    )
    for p in model["projects"]:
        d = p["drift"]
        rows = [[CHANNEL[c], rub(v)] for c, v in p["costs"].items()]
        if p["contract"] == "fixed_price":
            opts = p["etc_options"]
            names = {
                "manual": "вручную",
                "run_rate": "по темпу затрат",
                "tasks": "по открытым задачам",
            }
            rows += [
                [f"ETC {names[m]}" + (" — выбран" if m == p["etc_method"] else ""), rub(opts[m])]
                for m in ("manual", "run_rate", "tasks")
            ]
            rows += [
                ["EAC", rub(p["eac"])],
                ["Маржа, если остаток вырастет ×1,2", rub(p["margin_x1_2"])],
                ["Маржа, если остаток вырастет ×1,5", rub(p["margin_x1_5"])],
            ]
        else:
            rows += [
                ["Риск списания", rub(p["write_off_risk"])],
                ["Перевыставлено клиенту", rub(p["pass_through"])],
                ["Деньги клиента на дрейф", rub(p.get("client_drift_money"))],
            ]
        rows += [
            ["Калибровка Interest: измерено / заявлено, среднее", plain(p["calibration"])],
            ["Целевая маржа", _target(p)],
            [
                "Потери на неудачных запусках",
                f"{rub(p['waste'])}; неудачных запусков {p['failed_runs']}"
                + (f" ({plain(p['failed_share'])})" if p["failed_share"].known else ""),
            ],
        ]
        envelope = (
            f"{num(d['envelope'], 0)} ₽ × {d['threshold']} = {num(d['limit'], 0)} ₽"
            if d["envelope"] is not None
            else d["note"]
        )
        rows += [
            ["Огибающая себестоимости задачи (p95)", envelope],
            ["Задачи выше огибающей", ", ".join(d["drift_tasks"]) or "нет"],
            [
                "Доля перезапусков: база → сейчас",
                f"{plain(d['rerun_share']['base'])} → {plain(d['rerun_share']['eval'])}",
            ],
            [
                "Минуты CI на смёрженный MR: база → сейчас",
                f"{plain(d['ci_per_pr']['base'], 1)} → {plain(d['ci_per_pr']['eval'], 1)}",
            ],
        ]
        out.append((f"Проект «{p['name'] or p['id']}»", ["Показатель", "Значение"], rows))
    drift_ids = {t for p in model["projects"] for t in p["drift"]["drift_tasks"]}
    spikes = [t for t in model["tasks"] if t["id"] in drift_ids]
    if spikes:
        out.append(
            (
                "Всплески себестоимости",
                ["Задача", "Проект", "Себестоимость", "Токены", "CI", "Люди", "Перезапуски", "PR"],
                [
                    [
                        f"{t['id']}: {t['title']}",
                        t["project_id"],
                        rub(t["total"]),
                        rub(t["channels"]["tokens"], label=False),
                        rub(t["channels"]["ci"], label=False),
                        rub(t["channels"]["people"], label=False),
                        NO_DATA if t["reruns"] is None else str(t["reruns"]),
                        ", ".join(t["pull_requests"]),
                    ]
                    for t in spikes
                ],
            )
        )
    if model.get("agents"):
        out.append(
            (
                "Агенты и модели",
                [
                    "Проект",
                    "Агент",
                    "Модель",
                    "Задач (закрыто)",
                    "Запусков (неудачных)",
                    "Токены",
                    "₽ на закрытую задачу",
                    "Потери",
                    "Доля чтения кэша",
                    "Запись в кэш, доля стоимости",
                    "Подсказка",
                ],
                [
                    [
                        a["project_id"],
                        a["agent"],
                        a["model"],
                        f"{a['tasks']} ({a['closed_tasks']})",
                        f"{a['runs']} ({a['failed_runs']})",
                        rub(a["cost"]),
                        rub(a["cost_per_closed_task"]),
                        rub(a["waste"], label=False),
                        NO_DATA if a["cache_hit_ratio"] is None else f"{a['cache_hit_ratio']:.2f}",
                        NO_DATA
                        if a["cache_write_share"] is None
                        else f"{a['cache_write_share'] * 100:.0f}%",
                        a["hint"] or "",
                    ]
                    for a in model["agents"]
                ],
            )
        )
    out.append(
        (
            "Здоровье реестра",
            [
                "Проект",
                "Открыто",
                "Устранено",
                "Исключений",
                "Устранено за срок",
                "Медианное время жизни, дней",
            ],
            [
                [
                    p["id"],
                    str(h["open"]),
                    str(h["fixed"]),
                    str(h["waivers"]),
                    f"{pct(h['fix_rate'])} за {h['window_months']} мес.",
                    NO_DATA
                    if h["median_lifetime_days"] is None
                    else f"{h['median_lifetime_days']:.0f}",
                ]
                for p in model["projects"]
                for h in [p["register_health"]]
            ],
        )
    )
    out.append(
        (
            "Реестр дрейфов и хаков",
            [
                "Запись",
                "Тип",
                "Статус",
                "Interest, ₽/мес",
                "Приоритет",
                "Тяжесть",
                "Измерено по задачам",
                "Interest из частей",
                "Калибровка",
                "Срок",
            ],
            [
                [
                    f"{r['id']}: {r['title']}",
                    f"{r['kind']} {r['hack_class'] or ''}".strip(),
                    r["status"],
                    rub(r["interest"], label=False),
                    plain(r["priority"], 3),
                    f"{r['severity']} — {r['severity_band']}" if r["severity"] else "—",
                    f"{rub(r['measured_cost'])} по {r['measured_tasks']} задачам"
                    if r["measured_cost"]
                    else "—",
                    _breakdown(r["interest_breakdown"]),
                    _calibration(r),
                    r["expires_at"] or "—",
                ]
                for r in model["register"]
            ],
        )
    )
    out.append(
        (
            "Источники",
            ["Источник", "Статус", "Записей", "Причина"],
            [
                [name, s.get("status"), str(s.get("records", 0)), s.get("reason") or ""]
                for name, s in model["sources"].items()
            ],
        )
    )
    return out


def to_markdown(model: dict) -> str:
    def cell(text: str) -> str:
        return str(text).replace("|", "\\|").replace("\n", " ")

    lines = [
        "# MAG: маржа и дрейфы",
        "",
        f"Снимок: **{model['snapshot_date']}** (собран {model.get('captured_at') or '—'}). "
        "Метки: измерено — из источника, оценка — расчёт, допущение — ввёл человек.",
        "",
    ]
    if model["warnings"]:
        lines += ["## Предупреждения", ""] + [f"- {w}" for w in model["warnings"]] + [""]
    for title, head, rows in sections(model):
        lines += [f"## {title}", ""]
        if not rows:
            lines += ["Нет записей.", ""]
            continue
        lines.append("| " + " | ".join(head) + " |")
        lines.append("|" + "---|" * len(head))
        lines += ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]
        lines.append("")
    return "\n".join(lines)


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6b6b70;--line:#e3e3e8;--warn:#9a3412;--head:#f5f5f7}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--muted:#a0a0a8;
--line:#2c2c31;--warn:#fdba74;--head:#1c1c20}}
body{background:var(--bg);color:var(--fg);font:15px/1.5 system-ui,sans-serif;margin:0;
padding:24px 16px;max-width:1200px;margin-inline:auto}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:32px 0 8px}
.meta{color:var(--muted)}.warn{color:var(--warn)}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:var(--head);font-weight:600}td{font-variant-numeric:tabular-nums}
"""


def to_html(model: dict) -> str:
    esc = html.escape
    parts = [
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>MAG — {esc(model['snapshot_date'])}</title><style>{CSS}</style></head><body>",
        "<h1>MAG: маржа и дрейфы</h1>",
        f"<p class='meta'>Снимок {esc(model['snapshot_date'])}. Метки: измерено — из источника, "
        "оценка — расчёт, допущение — ввёл человек.</p>",
    ]
    if model["warnings"]:
        parts.append("<h2>Предупреждения</h2><ul class='warn'>")
        parts += [f"<li>{esc(w)}</li>" for w in model["warnings"]]
        parts.append("</ul>")
    for title, head, rows in sections(model):
        parts.append(f"<h2>{esc(title)}</h2>")
        if not rows:
            parts.append("<p class='meta'>Нет записей.</p>")
            continue
        parts.append("<div class='scroll'><table><thead><tr>")
        parts += [f"<th>{esc(h)}</th>" for h in head]
        parts.append("</tr></thead><tbody>")
        for row in rows:
            parts.append("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in row) + "</tr>")
        parts.append("</tbody></table></div>")
    parts.append("</body></html>")
    return "".join(parts)
