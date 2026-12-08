# MAG — My Architecture Guide

Инструмент архитектора. Показывает, сколько маржи проекта съедают архитектурные
дрейфы в поставке, и на каких задачах это происходит.

> **Статус:** спецификация v0.1. Функциональности пока нет: код пишется после
> утверждения изменения [`openspec/changes/mvp-margin-report`](openspec/changes/mvp-margin-report/proposal.md).

## Зачем

Дрейф архитектуры — это не только «некрасивый код». Это деньги: переделки,
лишние токены агентов, лишние прогоны CI. На проекте с фиксированной ценой
каждый такой рубль вычитается из маржи. Линтеры находят нарушения, но не
говорят, сколько они стоят и что исправлять первым. MAG отвечает на эти
вопросы.

## Как будет работать

```
источники ──► адаптеры ──► канонический слой (JSONL/CSV) ──► ядро ──► отчёт
```

1. `mag snapshot` — адаптеры читают источники (только чтение) и пишут снимок
   в каноническом формате.
2. `mag report` — офлайн-отчёт по снимку: маржа проектов, себестоимость задачи
   и её дрейф, реестр дрейфов и хаков с процентами, MLR.
3. `mag publish` — запись в витрину PostgreSQL для дашбордов и оповещений
   Grafana (запланировано, ADR-0004).
4. `mag export focus` — выгрузка затрат в FinOps компании в стандарте FOCUS
   (запланировано, ADR-0006).

Если адаптера для вашей системы нет, выгрузите CSV по
[канонической схеме](openspec/changes/mvp-margin-report/specs/canonical-data/spec.md):
адаптер — удобство, а не условие.

| Что нужно ядру | Адаптеры v0.1 | Позже |
|---|---|---|
| Задачи, проекты, связь с PR | Multica | Jira, YouTrack, GitLab/GitHub Issues |
| Токены агентов по задачам, перезапуски | Multica | логи Claude Code, Codex, OTel GenAI |
| Минуты и ресурсы CI | база аналитики CI (PostgreSQL) | GitLab CI API, GitHub Actions |
| Часы людей | ручной ввод, CSV | ворклоги трекера |
| Цены | `prices.yaml` | — |

## Документы

- [PRD](docs/PRD.md) — проблема, пользователи, объём v0.1, формулы.
- [Бэклог](docs/BACKLOG.md) — эпики E0–E14 и дорожная карта v0.1 → v1.0.
- [Архитектурные решения](docs/adr/index.md).
- [Оглавление документации](docs/SUMMARY.md).
- [Правила для агентов и людей](AGENTS.md).
- [Изменения](CHANGELOG.md).

## Разработка

Ветки: `dev` — разработка, `prod` — только проверенное, только через pull
request `dev → prod` ([ADR-0003](docs/adr/0003-vetki-i-ci-geyty.md)).

```
python -m pip install -e ".[dev]"
python scripts/install_hooks.py        # запрет push в prod
python -m ruff check . && python -m ruff format --check .
python -m pytest -q
python scripts/check_docs.py
openspec validate --all --strict
```

## Лицензия

[MIT](LICENSE).
