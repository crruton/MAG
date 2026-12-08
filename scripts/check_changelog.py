"""Гейт changelog: изменение кода или формата данных требует записи в CHANGELOG.md.

Запуск: python scripts/check_changelog.py <base-ref>
Сравнивает HEAD с merge-base от base-ref.
"""

from __future__ import annotations

import subprocess
import sys

# Пути, изменение которых меняет поведение для пользователя.
TRACKED = ("src/", "pyproject.toml", "examples/")


def changed_files(base: str) -> list[str]:
    out = subprocess.run(
        ["git", "diff", "--name-only", f"{base}...HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [line.strip() for line in out.splitlines() if line.strip()]


def needs_entry(files: list[str]) -> bool:
    return any(f.startswith(TRACKED) or f in TRACKED for f in files)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("Использование: check_changelog.py <base-ref>", file=sys.stderr)
        return 2
    files = changed_files(argv[1])
    if needs_entry(files) and "CHANGELOG.md" not in files:
        print(
            "Изменены src/, pyproject.toml или examples/, но нет записи в CHANGELOG.md "
            "(раздел [Unreleased]).",
            file=sys.stderr,
        )
        return 1
    print("Changelog: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
