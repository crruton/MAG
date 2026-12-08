"""Конфигурация рабочего каталога (design.md): mag.yaml, projects.yaml, prices.yaml, drifts.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SECRET_KEY = re.compile(
    r"^(.*[_-])?(token|password|passwd|pwd|secret|api_?key|dsn|credentials?)$", re.I
)

DEFAULTS = {
    "drift": {
        "baseline_weeks": 4,
        "eval_weeks": 2,
        "threshold": 1.2,
        "min_sample": 20,
    },
    "sources": {},
}


class ConfigError(Exception):
    pass


def _load_yaml(path: Path) -> object:
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def find_secrets(obj: object, path: str = "") -> list[str]:
    """Пути полей, похожих на учётные данные со значением.

    Ссылка на переменную окружения (поле *_env) разрешена.
    """
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            where = f"{path}.{key}" if path else str(key)
            if (
                SECRET_KEY.search(str(key))
                and not str(key).endswith("_env")
                and isinstance(value, str | int)
                and value
            ):
                found.append(where)
            found.extend(find_secrets(value, where))
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            found.extend(find_secrets(value, f"{path}[{index}]"))
    return found


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


@dataclass
class Workspace:
    root: Path
    settings: dict = field(default_factory=dict)
    projects: list[dict] = field(default_factory=list)
    prices: list[dict] = field(default_factory=list)
    drifts: list[dict] = field(default_factory=list)

    @property
    def workspace_id(self) -> str:
        """Ключ каталога в витрине: несколько каталогов в одной витрине (E22.1)."""
        return str(self.settings.get("workspace_id") or "default")

    @property
    def snapshots(self) -> Path:
        return self.root / "snapshots"

    @property
    def out(self) -> Path:
        return self.root / "out"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def state(self) -> Path:
        return self.root / ".mag"


def load_workspace(root: Path) -> Workspace:
    root = Path(root)
    if not root.is_dir():
        raise ConfigError(f"Рабочий каталог не найден: {root}")
    raw = {
        name: _load_yaml(root / f"{name}.yaml") for name in ("mag", "projects", "prices", "drifts")
    }
    leaks = []
    for name, value in raw.items():
        leaks.extend(f"{name}.yaml: {where}" for where in find_secrets(value))
    if leaks:
        raise ConfigError(
            "В конфигурации похоже на учётные данные. Перенесите их в переменные окружения "
            "и укажите имя переменной в поле *_env:\n- " + "\n- ".join(leaks)
        )
    settings = _merge(DEFAULTS, raw["mag"] or {})
    return Workspace(
        root=root,
        settings=settings,
        projects=(raw["projects"] or {}).get("projects", []),
        prices=(raw["prices"] or {}).get("prices", []),
        drifts=(raw["drifts"] or {}).get("drifts", []),
    )
