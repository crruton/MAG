"""Проверка документации.

- Внутренние ссылки в README, AGENTS, CHANGELOG, SECURITY, docs/ и openspec/
  ведут на существующие файлы.
- Каждая страница docs/ (кроме SUMMARY, README и ADR) упомянута в docs/SUMMARY.md.
- Каждый ADR из docs/adr/ (кроме шаблона и индекса) есть в docs/adr/index.md.
- Нет пустых markdown-файлов.

Код в блоках ``` игнорируется.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE_RE = re.compile(r"```.*?```", re.S)
EXTERNAL = ("http:", "https:", "mailto:", "tel:", "data:")
SKIP_DIRS = {".git", ".claude", ".opencode", ".agents", "node_modules", ".venv"}


def markdown_files(root: Path) -> list[Path]:
    files = [root / name for name in ("README.md", "AGENTS.md", "CHANGELOG.md", "SECURITY.md")]
    for base in ("docs", "openspec"):
        for path in sorted((root / base).rglob("*.md")):
            if not SKIP_DIRS.intersection(path.relative_to(root).parts):
                files.append(path)
    return [f for f in files if f.exists()]


def check(root: Path) -> list[str]:
    problems: list[str] = []
    files = markdown_files(root)
    for file in files:
        rel = file.relative_to(root).as_posix()
        content = file.read_text(encoding="utf-8")
        if not content.strip():
            problems.append(f"{rel}: пустой файл")
        for target in LINK_RE.findall(FENCE_RE.sub("", content)):
            if target.lower().startswith(EXTERNAL) or target.startswith("#"):
                continue
            clean = unquote(target.split("#")[0].split("?")[0])
            if clean and not (file.parent / clean).exists():
                problems.append(f"{rel}: битая ссылка → {target}")

    docs = root / "docs"
    summary = docs / "SUMMARY.md"
    if summary.exists():
        text = summary.read_text(encoding="utf-8")
        for page in sorted(docs.rglob("*.md")):
            rel = page.relative_to(docs).as_posix()
            if rel in ("SUMMARY.md", "README.md") or rel.startswith("adr/"):
                continue
            if rel not in text:
                problems.append(f"docs/SUMMARY.md: нет страницы {rel}")

    adr_dir = docs / "adr"
    index = adr_dir / "index.md"
    if index.exists():
        text = index.read_text(encoding="utf-8")
        for adr in sorted(adr_dir.glob("[0-9][0-9][0-9][0-9]-*.md")):
            if adr.name.startswith("0000-"):
                continue
            if adr.name not in text:
                problems.append(f"docs/adr/index.md: нет ADR {adr.name}")
    return problems


def main() -> int:
    problems = check(ROOT)
    if problems:
        print(f"Проверка документации: {len(problems)} проблем", file=sys.stderr)
        for problem in problems:
            print(f"- {problem}", file=sys.stderr)
        return 1
    print(f"Проверка документации: OK ({len(markdown_files(ROOT))} файлов)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
