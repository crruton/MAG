"""Стабильные псевдонимы людей. Ключ и таблица соответствий — только в workspace/."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from pathlib import Path


class Pseudonymizer:
    def __init__(self, state_dir: Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        key_file = self.state_dir / "pseudonym.key"
        if not key_file.exists():
            key_file.write_text(secrets.token_hex(32), encoding="utf-8")
        self._key = bytes.fromhex(key_file.read_text(encoding="utf-8").strip())
        self._map_file = self.state_dir / "people.json"
        self._map: dict[str, str] = {}
        if self._map_file.exists():
            self._map = json.loads(self._map_file.read_text(encoding="utf-8"))

    def __call__(self, name: str | None) -> str | None:
        if not name:
            return name
        if name.startswith("person-"):
            return name
        digest = hmac.new(self._key, name.strip().lower().encode("utf-8"), hashlib.sha256)
        alias = f"person-{digest.hexdigest()[:8]}"
        self._map[alias] = name
        return alias

    def save(self) -> None:
        self._map_file.write_text(
            json.dumps(self._map, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
