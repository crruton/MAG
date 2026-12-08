import shutil
from pathlib import Path

import pytest

from mag.snapshot import write_snapshot

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "workspace"

PRICES = [
    {"kind": "token", "key": "m", "token_type": "input", "rub": 1000, "valid_from": "2026-01-01"},
    {"kind": "token", "key": "m", "token_type": "output", "rub": 2000, "valid_from": "2026-01-01"},
    {"kind": "ci_minute", "key": "default", "rub": 2, "valid_from": "2026-01-01"},
    {"kind": "hour", "key": "default", "rub": 1000, "valid_from": "2026-01-01"},
]


def make_snapshot(tmp_path: Path, data: dict, day: str = "20261208", sources=None) -> Path:
    base = {"price": list(PRICES)}
    base.update(data)
    return write_snapshot(tmp_path / "snapshots", day, base, sources or {})


@pytest.fixture
def example_ws(tmp_path):
    target = tmp_path / "ws"
    shutil.copytree(EXAMPLE, target, ignore=shutil.ignore_patterns("out", "logs", ".mag"))
    return target
