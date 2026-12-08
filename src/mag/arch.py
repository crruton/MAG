"""Архитектурный храповик: baseline как код, правила, EdgeDrift (спецификация
architecture-baseline, слайды 14, 18, 29).
"""

from __future__ import annotations

import ast
import fnmatch
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import yaml

BASELINE = Path("architecture") / "baseline.yaml"
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist"}


class ArchError(Exception):
    pass


@dataclass
class Baseline:
    elements: list[dict]
    rules: list[dict] = field(default_factory=list)
    edges: set[tuple[str, str]] = field(default_factory=set)
    new_edges: str = "forbid"
    language: str = "python"
    roots: list[str] = field(default_factory=lambda: ["src"])
    # Решение до реализации (слайд 24): ребро, ADR, срок, цена.
    planned: list[dict] = field(default_factory=list)

    def element_of(self, path: str) -> str | None:
        for element in self.elements:
            if any(fnmatch.fnmatch(path, pattern) for pattern in element["paths"]):
                return element["name"]
        return None

    header: str | None = None

    def to_yaml(self) -> str:
        data = {
            "version": 1,
            "language": self.language,
            "roots": self.roots,
            "new_edges": self.new_edges,
            "elements": self.elements,
            "rules": self.rules,
            "planned": [
                {
                    "edge": f"{p['edge'][0]} -> {p['edge'][1]}",
                    "adr": p["adr"],
                    "until": p["until"].isoformat(),
                    **(
                        {"price_rub_month": p["price_rub_month"]}
                        if p.get("price_rub_month")
                        else {}
                    ),
                }
                for p in self.planned
            ],
            "edges": [f"{a} -> {b}" for a, b in sorted(self.edges)],
        }
        header = self.header or (
            "# Архитектурный baseline (MAG, спецификация architecture-baseline).\n"
            "# edges — замороженный граф: новое ребро без решения не проходит (храповик).\n"
            "# Менять edges — только командой «mag arch accept» после решения (ADR).\n"
        )
        return header + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)


def _parse_edge(text: str) -> tuple[str, str]:
    left, sep, right = str(text).partition("->")
    if not sep or not left.strip() or not right.strip():
        raise ArchError(f"Ребро «{text}»: ожидается «элемент -> элемент»")
    return left.strip(), right.strip()


def load(repo: Path) -> Baseline:
    path = Path(repo) / BASELINE
    if not path.exists():
        raise ArchError(f"Нет {BASELINE}: запустите «mag arch init»")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    elements = raw.get("elements") or []
    names = {e.get("name") for e in elements}
    problems = []
    for e in elements:
        if not e.get("name") or not e.get("paths"):
            problems.append(f"элемент {e}: нужны name и paths")
    for r in raw.get("rules") or []:
        if r.get("from") not in names or r.get("to") not in names:
            problems.append(f"правило {r.get('from')} -> {r.get('to')}: неизвестный элемент")
        if r.get("mode") not in ("forbid", "warn"):
            problems.append(f"правило {r.get('from')} -> {r.get('to')}: mode — forbid или warn")
    planned = []
    for item in raw.get("planned") or []:
        try:
            edge = _parse_edge(item.get("edge", ""))
        except ArchError as exc:
            problems.append(str(exc))
            continue
        if not item.get("adr"):
            problems.append(f"planned {item.get('edge')}: нужен adr — решение до реализации")
        if not item.get("until"):
            problems.append(f"planned {item.get('edge')}: нужен until — срок решения")
            continue
        planned.append(
            {
                "edge": edge,
                "adr": item.get("adr"),
                "until": date.fromisoformat(str(item["until"])),
                "price_rub_month": item.get("price_rub_month"),
            }
        )
    if raw.get("new_edges", "forbid") not in ("forbid", "warn"):
        problems.append("new_edges — forbid или warn")
    if problems:
        raise ArchError("baseline.yaml:\n- " + "\n- ".join(problems))
    text = path.read_text(encoding="utf-8")
    comments = []
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        comments.append(line)
    return Baseline(
        header="\n".join(comments) + "\n" if comments else None,
        elements=elements,
        rules=raw.get("rules") or [],
        edges={_parse_edge(e) for e in raw.get("edges") or []},
        new_edges=raw.get("new_edges", "forbid"),
        language=raw.get("language", "python"),
        roots=raw.get("roots") or ["src"],
        planned=planned,
    )


# --- извлечение рёбер файлов


def _py_files(repo: Path, roots: list[str]) -> list[Path]:
    files = []
    for root in roots:
        base = repo / root
        if not base.exists():
            continue
        for path in base.rglob("*.py"):
            if not SKIP_DIRS.intersection(path.relative_to(repo).parts):
                files.append(path)
    return sorted(files)


def _module_index(repo: Path, files: list[Path], roots: list[str]) -> dict[str, str]:
    """Имя модуля → путь файла от корня репозитория."""
    index = {}
    for file in files:
        rel = file.relative_to(repo).as_posix()
        for root in roots:
            prefix = root.rstrip("/") + "/"
            if rel.startswith(prefix):
                parts = rel[len(prefix) :][:-3].split("/")
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                if parts:
                    index[".".join(parts)] = rel
    return index


def _resolve(name: str, index: dict[str, str]) -> str | None:
    while name:
        if name in index:
            return index[name]
        name = name.rpartition(".")[0]
    return None


def python_edges(repo: Path, roots: list[str]) -> list[tuple[str, str]]:
    """Рёбра «файл → файл» внутри проекта по импортам Python."""
    repo = Path(repo)
    files = _py_files(repo, roots)
    index = _module_index(repo, files, roots)
    by_path = {v: k for k, v in index.items()}
    edges = set()
    for file in files:
        rel = file.relative_to(repo).as_posix()
        module = by_path.get(rel, "")
        package = module if rel.endswith("__init__.py") else module.rpartition(".")[0]
        try:
            tree = ast.parse(file.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError as exc:
            raise ArchError(f"{rel}: не разбирается ({exc.msg})") from exc
        for node in ast.walk(tree):
            found: set[str] = set()
            if isinstance(node, ast.Import):
                for alias in node.names:
                    resolved = _resolve(alias.name, index)
                    if resolved:
                        found.add(resolved)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    base = package.split(".") if package else []
                    base = base[: len(base) - (node.level - 1)] if node.level > 1 else base
                    prefix = ".".join(base)
                    mod = f"{prefix}.{node.module}" if node.module else prefix
                else:
                    mod = node.module or ""
                # «from pkg import a, b»: каждое имя-модуль даёт своё ребро,
                # остальные имена — ребро на сам модуль pkg.
                plain_names = False
                for alias in node.names:
                    exact = index.get(f"{mod}.{alias.name}" if mod else alias.name)
                    if exact:
                        found.add(exact)
                    else:
                        plain_names = True
                if plain_names:
                    resolved = _resolve(mod, index)
                    if resolved:
                        found.add(resolved)
            for target in found:
                if target != rel:
                    edges.add((rel, target))
    return sorted(edges)


def json_edges(path: Path) -> list[tuple[str, str]]:
    """Рёбра из JSON: dependency-cruiser (modules/dependencies) или [{from, to}]."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    edges = set()
    if isinstance(data, dict) and isinstance(data.get("modules"), list):
        for module in data["modules"]:
            for dep in module.get("dependencies") or []:
                if dep.get("resolved") and not dep.get("coreModule"):
                    edges.add((module["source"], dep["resolved"]))
    elif isinstance(data, list):
        for item in data:
            edges.add((item["from"], item["to"]))
    else:
        raise ArchError(f"{path}: ожидается вывод dependency-cruiser или список рёбер")
    return sorted(edges)


# --- анализ


@dataclass
class Result:
    observed: dict[tuple[str, str], list[tuple[str, str]]]
    unmapped: list[str]
    new: list[tuple[str, str]]
    missing: list[tuple[str, str]]
    violations: list[dict]
    warnings: list[dict]
    edge_drift: Decimal | None
    failed: bool
    planned_ok: list[tuple[str, str]] = field(default_factory=list)


def lift(baseline: Baseline, file_edges: list[tuple[str, str]]):
    observed: dict[tuple[str, str], list[tuple[str, str]]] = {}
    unmapped = set()
    for src, dst in file_edges:
        a, b = baseline.element_of(src), baseline.element_of(dst)
        if a is None:
            unmapped.add(src)
        if b is None:
            unmapped.add(dst)
        if a and b and a != b:
            observed.setdefault((a, b), []).append((src, dst))
    return observed, sorted(unmapped)


def check(
    baseline: Baseline, file_edges: list[tuple[str, str]], today: date | None = None
) -> Result:
    today = today or datetime.now(UTC).date()
    observed, unmapped = lift(baseline, file_edges)
    seen = set(observed)
    planned = {p["edge"]: p for p in baseline.planned}
    planned_ok = sorted(
        e for e in seen - baseline.edges if e in planned and planned[e]["until"] >= today
    )
    new = sorted(seen - baseline.edges - set(planned_ok))
    missing = sorted(baseline.edges - seen)
    violations, warnings = [], []
    for edge in sorted(seen):
        for rule in baseline.rules:
            if (rule["from"], rule["to"]) != edge:
                continue
            item = {"edge": edge, "rule": rule, "files": observed[edge]}
            (violations if rule["mode"] == "forbid" else warnings).append(item)
    forbidden = {v["edge"] for v in violations}
    for edge in new:
        if edge in planned and edge not in forbidden:
            # Срок решения вышел, а ребро не принято: planned становится дрейфом (слайд 24).
            item = {"edge": edge, "rule": None, "planned": planned[edge], "files": observed[edge]}
            violations.append(item)
        elif edge not in forbidden:
            item = {"edge": edge, "rule": None, "files": observed[edge]}
            (violations if baseline.new_edges == "forbid" else warnings).append(item)
    drift = (
        (Decimal(len(new)) + Decimal("0.5") * Decimal(len(missing))) / Decimal(len(baseline.edges))
        if baseline.edges
        else None
    )
    return Result(
        observed, unmapped, new, missing, violations, warnings, drift, bool(violations), planned_ok
    )


def default_elements(repo: Path, roots: list[str]) -> list[dict]:
    """Элементы по умолчанию — модули и пакеты первого уровня под корнем пакета."""
    elements = []
    for root in roots:
        base = Path(repo) / root
        if not base.exists():
            continue
        packages = [p for p in sorted(base.iterdir()) if (p / "__init__.py").exists()]
        top = packages[0] if len(packages) == 1 else base
        for item in sorted(top.iterdir()):
            rel = item.relative_to(repo).as_posix()
            if item.is_dir() and (item / "__init__.py").exists():
                elements.append({"name": item.name, "paths": [f"{rel}/*"]})
            elif item.suffix == ".py" and item.name != "__init__.py":
                elements.append({"name": item.stem, "paths": [rel]})
        init = top / "__init__.py"
        if init.exists():
            elements.append(
                {"name": f"{top.name}-init", "paths": [init.relative_to(repo).as_posix()]}
            )
    return elements


def init(
    repo: Path, roots: list[str], force: bool = False, edges_file: Path | None = None
) -> Baseline:
    repo = Path(repo)
    path = repo / BASELINE
    if path.exists() and not force:
        raise ArchError(f"{BASELINE} уже есть; перезаписать — --force")
    baseline = Baseline(elements=default_elements(repo, roots), roots=roots)
    file_edges = json_edges(edges_file) if edges_file else python_edges(repo, roots)
    observed, _ = lift(baseline, file_edges)
    baseline.edges = set(observed)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(baseline.to_yaml(), encoding="utf-8")
    return baseline


def accept(repo: Path, edges_file: Path | None = None) -> tuple[Baseline, list, list]:
    repo = Path(repo)
    baseline = load(repo)
    file_edges = json_edges(edges_file) if edges_file else python_edges(repo, baseline.roots)
    observed, _ = lift(baseline, file_edges)
    forbidden = {(r["from"], r["to"]) for r in baseline.rules if r["mode"] == "forbid"}
    accepted = set(observed) - forbidden
    added = sorted(accepted - baseline.edges)
    removed = sorted(baseline.edges - accepted)
    baseline.edges = accepted
    # Принятое planned-ребро становится обычным: решение реализовано.
    baseline.planned = [p for p in baseline.planned if p["edge"] not in accepted]
    (repo / BASELINE).write_text(baseline.to_yaml(), encoding="utf-8")
    return baseline, added, removed


def to_markdown(result: Result, baseline: Baseline) -> str:
    def files(item) -> str:
        shown = ", ".join(f"`{a}` → `{b}`" for a, b in item["files"][:3])
        more = len(item["files"]) - 3
        return shown + (f" и ещё {more}" if more > 0 else "")

    def price(source: dict) -> str:
        value = source.get("price_rub_month")
        return f"; цена хака ≈ {int(value):,} ₽/мес".replace(",", " ") if value else ""

    lines = ["# Архитектурный контроль", ""]
    drift = "нет данных" if result.edge_drift is None else f"{result.edge_drift:.2f}"
    lines += [
        f"- Итог: **{'не пройдено' if result.failed else 'пройдено'}**",
        f"- EdgeDrift: {drift} (замороженных рёбер {len(baseline.edges)}, "
        f"новых {len(result.new)}, исчезнувших {len(result.missing)})",
        "",
    ]
    for title, items in (("Нарушения", result.violations), ("Предупреждения", result.warnings)):
        if not items:
            continue
        lines += [f"## {title}", ""]
        for item in items:
            a, b = item["edge"]
            rule = item["rule"]
            plan = item.get("planned")
            if plan:
                lines.append(
                    f"- **{a} → {b}**: просроченное planned-ребро ({plan['adr']}, срок "
                    f"{plan['until'].isoformat()}){price(plan)}. {files(item)}."
                )
                lines.append(
                    "  Что сделать: решение реализовано — «mag arch accept»; нет — уберите "
                    "зависимость или продлите срок в ADR."
                )
            elif rule:
                why = f" — {rule['why']}" if rule.get("why") else ""
                adr = f" ({rule['adr']})" if rule.get("adr") else ""
                lines.append(
                    f"- **{a} → {b}**: правило {rule['mode']}{adr}{why}{price(rule)}. "
                    f"{files(item)}."
                )
                lines.append(
                    "  Что сделать: убрать зависимость или принять новое решение (ADR, "
                    "заменяющий прежний) и изменить правило."
                )
            else:
                lines.append(
                    f"- **{a} → {b}**: новое ребро, которого нет в baseline. {files(item)}."
                )
                lines.append(
                    "  Что сделать: убрать зависимость или записать решение (ADR) и выполнить "
                    "«mag arch accept»."
                )
        lines.append("")
    if result.planned_ok:
        lines += ["## Planned-рёбра (решение принято, срок не вышел)", ""]
        for a, b in result.planned_ok:
            plan = next(p for p in baseline.planned if p["edge"] == (a, b))
            lines.append(f"- {a} → {b}: {plan['adr']}, до {plan['until'].isoformat()}")
        lines.append("")
    if result.missing:
        lines += ["## Исчезнувшие рёбра", ""]
        lines += [f"- {a} → {b}: «mag arch accept» затянет храповик" for a, b in result.missing]
        lines.append("")
    if result.unmapped:
        lines += ["## Файлы вне элементов", ""] + [f"- `{p}`" for p in result.unmapped] + [""]
    return "\n".join(lines)


def to_json(result: Result) -> str:
    def item(i):
        plan = i.get("planned")
        return {
            "edge": list(i["edge"]),
            "rule": i["rule"],
            "planned": {**plan, "edge": list(plan["edge"]), "until": plan["until"].isoformat()}
            if plan
            else None,
            "files": [list(f) for f in i["files"]],
        }

    return json.dumps(
        {
            "failed": result.failed,
            "edge_drift": None if result.edge_drift is None else float(result.edge_drift),
            "new": [list(e) for e in result.new],
            "missing": [list(e) for e in result.missing],
            "violations": [item(i) for i in result.violations],
            "warnings": [item(i) for i in result.warnings],
            "unmapped": result.unmapped,
        },
        ensure_ascii=False,
        indent=2,
    )
