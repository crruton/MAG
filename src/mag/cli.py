"""Командная строка MAG."""

from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from mag import __version__, analysis, logs, mart, report
from mag.adapters import run_sources
from mag.config import ConfigError, load_workspace
from mag.finops import deliver, focus
from mag.pseudonym import Pseudonymizer
from mag.schema import ENTITIES, ValidationError
from mag.snapshot import latest_snapshot, load_snapshot, write_snapshot

log = logging.getLogger(logs.LOGGER)


class CommandError(Exception):
    pass


def _utf8_streams() -> None:
    # На Windows вывод в файл или канал идёт в кодировке ANSI: кириллица ломается.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _workspace(args):
    return load_workspace(Path(args.workspace))


def _snapshot(args, ws):
    path = Path(args.snapshot) if getattr(args, "snapshot", None) else latest_snapshot(ws.snapshots)
    if path is None:
        raise CommandError(f"В {ws.snapshots} нет снимков. Запустите «mag snapshot».")
    return load_snapshot(path)


def _model(args, ws):
    snap = _snapshot(args, ws)
    return snap, analysis.build(snap, ws.settings, ws.drifts)


def cmd_snapshot(args, ws, run) -> None:
    pseudonymize = Pseudonymizer(ws.state)
    data = run_sources(ws, run, pseudonymize)
    pseudonymize.save()
    day = args.date or datetime.now(UTC).strftime("%Y%m%d")
    path = write_snapshot(ws.snapshots, day, data, run.sources)
    load_snapshot(path)  # проверка схемы сразу после записи
    print(f"Снимок: {path}")


def cmd_validate(args, ws, run) -> None:
    snap = _snapshot(args, ws)
    from mag.register import validate as validate_register

    problems = validate_register(ws.drifts)
    if problems:
        raise ValidationError(problems)
    counts = {name: len(rows) for name, rows in snap.data.items() if rows}
    run.records = sum(counts.values())
    print(f"Снимок {snap.path}: OK, " + ", ".join(f"{k} {v}" for k, v in counts.items()))


def cmd_report(args, ws, run) -> None:
    snap, model = _model(args, ws)
    out = Path(args.out) if args.out else ws.out
    out.mkdir(parents=True, exist_ok=True)
    md = out / f"mag-{snap.date}.md"
    page = out / f"mag-{snap.date}.html"
    md.write_text(report.to_markdown(model), encoding="utf-8")
    page.write_text(report.to_html(model), encoding="utf-8")
    run.records = len(model["tasks"])
    for warning in model["warnings"]:
        log.warning(warning, extra={"event": "report_warning"})
    print(f"Отчёт: {md}\nОтчёт: {page}")


def cmd_publish(args, ws, run) -> None:
    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        raise CommandError(f"Не задана переменная окружения {args.dsn_env} (строка подключения)")
    snap, model = _model(args, ws)
    runs = logs.read_runs(ws.logs)
    counts = mart.publish(model, runs, dsn, workspace=ws.workspace_id)
    run.records = sum(counts.values())
    print(
        f"Витрина: снимок {model['snapshot_date']} — "
        + ", ".join(f"{k} {v}" for k, v in counts.items())
    )


def _period(args, snap) -> tuple[date, date]:
    end = (
        date.fromisoformat(args.to)
        if args.to
        else date.fromisoformat(f"{snap.date[:4]}-{snap.date[4:6]}-{snap.date[6:8]}")
    )
    start = date.fromisoformat(args.from_) if args.from_ else end.replace(day=1)
    return start, end


def _deliver(files: list[Path], target: str | None) -> None:
    if target:
        for key in deliver.upload(files, target):
            print(f"Загружено: {key}")


def cmd_export_focus(args, ws, run) -> None:
    snap = _snapshot(args, ws)
    start, end = _period(args, snap)
    rows = focus.export_rows(snap, start, end, include_people=args.include_people)
    problems = focus.validate_rows(rows)
    if problems:
        raise ValidationError(problems)
    out = Path(args.out) if args.out else ws.out
    name = f"mag-focus-{start:%Y%m%d}-{end:%Y%m%d}"
    if args.format == "parquet":
        path = focus.write_parquet(rows, out / f"{name}.parquet")
    else:
        path = focus.write_csv(rows, out / f"{name}.csv")
    run.records = len(rows)
    print(f"FOCUS {focus.FOCUS_VERSION}: {path} ({len(rows)} строк)")
    _deliver([path], args.s3)


def cmd_export_units(args, ws, run) -> None:
    snap, model = _model(args, ws)
    rows = focus.unit_rows(model)
    out = Path(args.out) if args.out else ws.out
    path = focus.write_csv(rows, out / f"mag-units-{snap.date}.csv", focus.UNIT_COLUMNS)
    run.records = len(rows)
    print(f"Unit-метрики: {path} ({len(rows)} строк)")
    _deliver([path], args.s3)


def _merge_input(path: Path, rows: list[dict], columns: list[str], key) -> int:
    """Записать строки в inputs/*.csv, заменив строки с тем же ключом."""
    existing = []
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as fh:
            existing = list(csv.DictReader(fh))
    new_keys = {key(r) for r in rows}
    kept = [r for r in existing if key(r) not in new_keys]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(kept + rows)
    return len(rows)


def cmd_import_focus(args, ws, run) -> None:
    cfg = (ws.settings.get("finops") or {}).get("import") or {}
    rows, unallocated = focus.import_rows(
        Path(args.file),
        cfg.get("rules") or [],
        cfg.get("projects") or {},
        cfg.get("tag_key", "project"),
    )
    columns = list(ENTITIES["cost_line"].required + ENTITIES["cost_line"].optional)
    count = _merge_input(
        ws.root / "inputs" / "cost_line.csv", rows, columns, key=lambda r: r["source"]
    )
    run.records = count
    print(f"Импорт FOCUS: {count} строк в inputs/cost_line.csv")
    if unallocated:
        log.warning(f"Нераспределено: {unallocated:.2f} ₽", extra={"event": "unallocated"})


def cmd_import_finance(args, ws, run) -> None:
    with Path(args.file).open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if args.kind == "projects":
        columns = [
            "id",
            "price",
            "client_rate_per_hour",
            "cost_center",
            "started_at",
            "ends_at",
            "etc_rub",
        ]
        missing = [i for i, r in enumerate(rows, 2) if not (r.get("id") or r.get("project_id"))]
        if missing:
            raise ValidationError([f"{args.file}:{i}: нет поля «id»" for i in missing])
        for row in rows:
            row["id"] = row.get("id") or row.get("project_id")
        count = _merge_input(
            ws.root / "inputs" / "project_finance.csv", rows, columns, key=lambda r: r["id"]
        )
    else:
        spec = ENTITIES["invoice"]
        columns = list(spec.required + spec.optional)
        from mag.schema import coerce

        problems = []
        for i, row in enumerate(rows, 2):
            problems.extend(coerce("invoice", row, f"{args.file}:{i}")[1])
        if problems:
            raise ValidationError(problems)
        count = _merge_input(
            ws.root / "inputs" / "invoice.csv",
            rows,
            columns,
            key=lambda r: (r["project_id"], r["period_start"], r.get("id") or ""),
        )
    run.records = count
    print(f"Импорт финансов: {count} строк")


def cmd_arch(args) -> int:
    """Архитектурный храповик: не требует рабочего каталога MAG."""
    from mag import arch

    repo = Path(args.repo)
    edges_file = Path(args.edges) if getattr(args, "edges", None) else None
    try:
        if args.what == "init":
            baseline = arch.init(repo, args.roots, force=args.force, edges_file=edges_file)
            print(
                f"{arch.BASELINE}: элементов {len(baseline.elements)}, "
                f"рёбер заморожено {len(baseline.edges)}"
            )
            return 0
        if args.what == "accept":
            _, added, removed = arch.accept(repo, edges_file)
            print(f"Принято рёбер: {len(added)}, удалено: {len(removed)}")
            for a, b in added:
                print(f"  + {a} -> {b}")
            for a, b in removed:
                print(f"  - {a} -> {b}")
            return 0
        baseline = arch.load(repo)
        file_edges = (
            arch.json_edges(edges_file) if edges_file else arch.python_edges(repo, baseline.roots)
        )
        result = arch.check(baseline, file_edges)
        text = arch.to_json(result) if args.format == "json" else arch.to_markdown(result, baseline)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        print(text)
        return 1 if result.failed else 0
    except arch.ArchError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2


def cmd_mcp(args, ws, run) -> None:
    from mag import mcp_server

    mcp_server.serve(ws.root)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mag",
        description="My Architecture Guide: сколько маржи проекта съедают дрейфы.",
    )
    parser.add_argument("--version", action="version", version=f"mag {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-w",
        "--workspace",
        default=os.environ.get("MAG_WORKSPACE", "workspace"),
        help="рабочий каталог (по умолчанию $MAG_WORKSPACE или ./workspace)",
    )
    common.add_argument("-v", "--verbose", action="store_true", help="подробный лог")
    snap_opt = argparse.ArgumentParser(add_help=False)
    snap_opt.add_argument("--snapshot", help="каталог снимка (по умолчанию последний)")
    deliver_opt = argparse.ArgumentParser(add_help=False)
    deliver_opt.add_argument("--out", help="каталог для файлов (по умолчанию workspace/out)")
    deliver_opt.add_argument("--s3", help="загрузить в s3://bucket/prefix (SeaweedFS)")

    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("snapshot", parents=[common], help="прочитать источники в снимок")
    p.add_argument("--date", help="дата снимка YYYYMMDD (по умолчанию сегодня)")
    p.set_defaults(func=cmd_snapshot, name="snapshot")
    p = sub.add_parser("validate", parents=[common, snap_opt], help="проверить снимок и реестр")
    p.set_defaults(func=cmd_validate, name="validate")
    p = sub.add_parser("report", parents=[common, snap_opt], help="отчёт Markdown и HTML")
    p.add_argument("--out", help="каталог отчёта (по умолчанию workspace/out)")
    p.set_defaults(func=cmd_report, name="report")
    p = sub.add_parser("publish", parents=[common, snap_opt], help="записать снимок в витрину")
    p.add_argument("--dsn-env", default="MAG_PG_DSN", help="переменная со строкой подключения")
    p.set_defaults(func=cmd_publish, name="publish")

    export = sub.add_parser("export", help="выгрузки для FinOps")
    export_sub = export.add_subparsers(dest="what")
    p = export_sub.add_parser(
        "focus", parents=[common, snap_opt, deliver_opt], help="затраты поставки в формате FOCUS"
    )
    p.add_argument("--from", dest="from_", help="начало периода YYYY-MM-DD")
    p.add_argument("--to", help="конец периода YYYY-MM-DD (по умолчанию дата снимка)")
    p.add_argument("--format", choices=("csv", "parquet"), default="csv")
    p.add_argument("--include-people", action="store_true", help="добавить часы людей")
    p.set_defaults(func=cmd_export_focus, name="export focus")
    p = export_sub.add_parser(
        "units",
        parents=[common, snap_opt, deliver_opt],
        help="unit-метрики: ₽ на задачу, MLR, Interest",
    )
    p.set_defaults(func=cmd_export_units, name="export units")

    archp = sub.add_parser("arch", help="архитектурный храповик: baseline, правила, EdgeDrift")
    arch_sub = archp.add_subparsers(dest="what")
    arch_common = argparse.ArgumentParser(add_help=False)
    arch_common.add_argument("--repo", default=".", help="корень проверяемого репозитория")
    arch_common.add_argument("--edges", help="JSON рёбер (dependency-cruiser или [{from, to}])")
    p = arch_sub.add_parser("init", parents=[arch_common], help="заморозить текущий граф")
    p.add_argument("--roots", nargs="+", default=["src"], help="каталоги исходников")
    p.add_argument("--force", action="store_true")
    p = arch_sub.add_parser("check", parents=[arch_common], help="проверить граф против baseline")
    p.add_argument("--format", choices=("md", "json"), default="md")
    p.add_argument("--out", help="записать отчёт в файл")
    arch_sub.add_parser("accept", parents=[arch_common], help="принять текущий граф")
    archp.set_defaults(arch=True)

    p = sub.add_parser("mcp", parents=[common], help="MCP-сервер на stdio для Claude Code")
    p.set_defaults(func=cmd_mcp, name="mcp")

    imp = sub.add_parser("import", help="импорт из FinOps и учётной системы")
    imp_sub = imp.add_subparsers(dest="what")
    p = imp_sub.add_parser("focus", parents=[common], help="счёт FOCUS → затраты по проектам")
    p.add_argument("file")
    p.set_defaults(func=cmd_import_focus, name="import focus")
    p = imp_sub.add_parser("finance", parents=[common], help="финансы проекта из CSV")
    p.add_argument("file")
    p.add_argument("--kind", choices=("projects", "invoices"), required=True)
    p.set_defaults(func=cmd_import_finance, name="import finance")
    return parser


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "arch", False):
        if not args.what:
            parser.parse_args(["arch", "--help"])
        return cmd_arch(args)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    try:
        ws = _workspace(args)
    except ConfigError as exc:
        print(f"Ошибка конфигурации: {exc}", file=sys.stderr)
        return 2
    with logs.configure(args.name, ws.logs, args.verbose) as run:
        try:
            args.func(args, ws, run)
        except (
            ValidationError,
            CommandError,
            ConfigError,
            mart.MartError,
            RuntimeError,
            ValueError,
            OSError,
        ) as exc:
            run.finish("error", str(exc))
            print(f"Ошибка: {logs.mask(str(exc))}", file=sys.stderr)
            return 1
        except Exception as exc:  # noqa: BLE001 — сбой внешней системы (S3, БД): итог в журнал
            log.error(
                "команда завершилась ошибкой",
                extra={"event": "command_failed", "error": f"{type(exc).__name__}: {exc}"},
            )
            run.finish("error", f"{type(exc).__name__}: {exc}")
            print(f"Ошибка: {type(exc).__name__}: {logs.mask(str(exc))}", file=sys.stderr)
            return 1
        run.finish("ok")
    return 0
