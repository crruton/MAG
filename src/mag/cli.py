"""Командная строка MAG.

Пока только заготовка: команды snapshot и report появятся после утверждения
изменения OpenSpec ``mvp-margin-report``.
"""

from __future__ import annotations

import argparse
import sys

from mag import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mag",
        description="My Architecture Guide: сколько маржи проекта съедают дрейфы.",
    )
    parser.add_argument("--version", action="version", version=f"mag {__version__}")
    return parser


def _utf8_streams() -> None:
    # На Windows вывод в файл или канал идёт в кодировке ANSI: кириллица ломается.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
