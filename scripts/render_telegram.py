"""Включить канал Telegram: шаблон → deploy/grafana/provisioning/alerting/telegram.yaml.

Grafana подставляет переменные окружения в provisioning и заново определяет
тип значения: id чата «-100123» становится числом, а Telegram-интеграция
ждёт строку. Поэтому значения вписываются в файл буквально, строкой в
кавычках. Файл с токеном исключён из git (.gitignore).

    MAG_TELEGRAM_BOT_TOKEN=... MAG_TELEGRAM_CHAT_ID=... python scripts/render_telegram.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "deploy" / "grafana" / "optional" / "telegram.yaml"
TARGET = ROOT / "deploy" / "grafana" / "provisioning" / "alerting" / "telegram.yaml"


def render(token: str, chat: str) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    # json.dumps даёт строку в двойных кавычках с экранированием — валидный YAML.
    text = text.replace('"__MAG_TELEGRAM_BOT_TOKEN__"', json.dumps(token))
    return text.replace('"__MAG_TELEGRAM_CHAT_ID__"', json.dumps(chat))


def main() -> int:
    token = os.environ.get("MAG_TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("MAG_TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        TARGET.unlink(missing_ok=True)
        print("Канал Telegram выключен: нет MAG_TELEGRAM_BOT_TOKEN или MAG_TELEGRAM_CHAT_ID.")
        return 0
    TARGET.write_text(render(token, chat), encoding="utf-8")
    print(f"Канал Telegram включён: {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
