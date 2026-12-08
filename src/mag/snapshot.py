"""Снимок источников: каталог с файлами сущностей и манифестом (ADR-0002)."""

from __future__ import annotations

import csv
import json
import os
import shutil
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from mag.schema import ENTITIES, SCHEMA_VERSION, ValidationError, coerce

MANIFEST = "manifest.json"


@dataclass
class Snapshot:
    path: Path
    data: dict[str, list[dict]]
    manifest: dict = field(default_factory=dict)

    @property
    def date(self) -> str:
        return self.manifest.get("snapshot_date") or self.path.name

    def source_status(self) -> dict[str, dict]:
        return self.manifest.get("sources", {})


def write_snapshot(
    root: Path,
    snapshot_date: str,
    data: dict[str, list[dict]],
    sources: dict[str, dict],
) -> Path:
    """Записать снимок атомарно: сначала во временный каталог, потом переименовать."""
    root.mkdir(parents=True, exist_ok=True)
    target = root / snapshot_date
    tmp = root / f".{snapshot_date}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    counts = {}
    for entity, records in data.items():
        if entity not in ENTITIES:
            continue
        with (tmp / f"{entity}.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
            for record in records:
                fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        counts[entity] = len(records)
    manifest = {
        "snapshot_date": snapshot_date,
        "schema_version": SCHEMA_VERSION,
        "captured_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sources": sources,
        "counts": counts,
    }
    (tmp / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _replace_dir(tmp, target)
    return target


def _replace_dir(tmp: Path, target: Path, attempts: int = 8) -> None:
    """Заменить каталог. На Windows антивирус или индексатор ненадолго держат
    только что записанные файлы (WinError 5), поэтому — повтор с паузой."""
    for attempt in range(attempts):
        try:
            if target.exists():
                shutil.rmtree(target)
            os.replace(tmp, target)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.1 * (attempt + 1))


def _read_jsonl(path: Path) -> list[tuple[int, dict]]:
    rows = []
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            if line.strip():
                rows.append((number, json.loads(line)))
    return rows


def _read_csv(path: Path) -> list[tuple[int, dict]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return [(number, dict(row)) for number, row in enumerate(csv.DictReader(fh), start=2)]


def load_snapshot(path: Path) -> Snapshot:
    """Прочитать снимок: JSONL и CSV одной сущности складываются. Ошибки — все сразу."""
    path = Path(path)
    if not path.is_dir():
        raise ValidationError([f"{path}: каталог снимка не найден"])
    manifest = {}
    if (path / MANIFEST).exists():
        manifest = json.loads((path / MANIFEST).read_text(encoding="utf-8"))
        version = manifest.get("schema_version", SCHEMA_VERSION)
        if version > SCHEMA_VERSION:
            raise ValidationError(
                [f"{path}: схема снимка {version} новее, чем знает MAG ({SCHEMA_VERSION})"]
            )
    data: dict[str, list[dict]] = {name: [] for name in ENTITIES}
    problems: list[str] = []
    for entity in ENTITIES:
        for suffix, reader in ((".jsonl", _read_jsonl), (".csv", _read_csv)):
            file = path / f"{entity}{suffix}"
            if not file.exists():
                continue
            for number, record in reader(file):
                clean, errors = coerce(entity, record, f"{file.name}:{number}")
                problems.extend(errors)
                data[entity].append(clean)
    if problems:
        raise ValidationError(problems)
    return Snapshot(path=path, data=data, manifest=manifest)


def latest_snapshot(root: Path) -> Path | None:
    if not root.is_dir():
        return None
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and p.name[:1].isdigit())
    return dirs[-1] if dirs else None
