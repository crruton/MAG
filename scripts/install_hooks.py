"""Установка git-хуков проекта: копирует scripts/hooks/* в .git/hooks.

Запуск: python scripts/install_hooks.py
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    git_dir = subprocess.run(
        ["git", "rev-parse", "--git-dir"], capture_output=True, text=True, check=True, cwd=ROOT
    ).stdout.strip()
    dst_dir = (ROOT / git_dir).resolve() / "hooks"
    dst_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted((ROOT / "scripts" / "hooks").iterdir()):
        if src.suffix == ".md":
            continue
        content = src.read_text(encoding="utf-8").replace("\r\n", "\n")
        dst = dst_dir / src.name
        if dst.exists() and dst.read_text(encoding="utf-8").replace("\r\n", "\n") == content:
            print(f"без изменений: {src.name}")
            continue
        dst.write_bytes(content.encode("utf-8"))
        dst.chmod(0o755)
        print(f"установлен: {src.name}")
    print(f"Хуки в {dst_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
