"""Ручной ввод: projects.yaml, prices.yaml и CSV-файлы в workspace/inputs/.

CSV в inputs/ называются по сущности (worklog.csv, task.csv, invoice.csv ...)
и имеют колонки канонической схемы. Так подключается любой трекер без адаптера.

inputs/project_finance.csv — данные учётной системы (``mag import finance``):
цена договора, ставка, центр затрат, даты. Они приоритетнее projects.yaml и
получают метку «измерено».
"""

from __future__ import annotations

import csv
from pathlib import Path

from mag.schema import ENTITIES

PROJECT_FIELDS = set(ENTITIES["project"].required + ENTITIES["project"].optional)


def _project(raw: dict) -> dict:
    record = {k: v for k, v in raw.items() if k in PROJECT_FIELDS}
    record.setdefault("currency", "RUB")
    return record


def _worklogs(raw: dict) -> list[dict]:
    rows = []
    for item in raw.get("worklogs") or []:
        rows.append({"project_id": raw["id"], **item})
    return rows


def read(cfg: dict, workspace) -> dict[str, list[dict]]:
    data: dict[str, list[dict]] = {"project": [], "price": [], "worklog": []}
    for raw in workspace.projects:
        data["project"].append(_project(raw))
        data["worklog"].extend(_worklogs(raw))
    for price in workspace.prices:
        data["price"].append(dict(price))
    inputs = Path(cfg.get("inputs") or workspace.root / "inputs")
    finance = inputs / "project_finance.csv"
    if finance.exists():
        by_id = {p["id"]: p for p in data["project"]}
        with finance.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.DictReader(fh):
                project = by_id.get(row.get("id") or row.get("project_id"))
                if project is None:
                    continue
                for key, value in row.items():
                    if key in PROJECT_FIELDS and key != "id" and value not in (None, ""):
                        project[key] = value
                project["label"] = "измерено"
    if inputs.is_dir():
        for entity in ENTITIES:
            file = inputs / f"{entity}.csv"
            if file.exists() and entity != "project":
                with file.open(encoding="utf-8-sig", newline="") as fh:
                    data.setdefault(entity, []).extend(dict(row) for row in csv.DictReader(fh))
    return data
