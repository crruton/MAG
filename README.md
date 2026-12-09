# MAG — My Architecture Guide

Показывает в рублях, сколько маржи проекта съедают архитектурные дрейфы:
переделки, лишние токены агентов, лишние прогоны CI. И на каких задачах это
происходит.

- **Руководителю и финансисту:** прогноз маржи и MLR по портфелю, выгрузка
  затрат в FinOps компании в стандарте FOCUS 1.5.
- **Архитектору:** реестр дрейфов с ценой в месяц, стоимостью исправления и
  сроком; цена хака в комментарии к PR.
- **Команде:** сколько стоит запрос к агенту, какие запросы выше нормы, где
  кэш не работает.

![Портфель: прогноз маржи, затраты, дрейф (синтетический пример)](docs/img/portfolio.png)

## Установка

| | Команда | Что получите |
|---|---|---|
| **Демо за 5 минут** (Docker) | `docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.demo.yml up -d` | Grafana на http://127.0.0.1:3000 с синтетическим примером |
| **Свои данные за час** (Python 3.11+) | `pipx install mag-architecture-guide`, затем `mag snapshot -w ws && mag report -w ws` | отчёт по журналам Claude Code и GitHub Actions |
| **Команда платформы** | образ `ghcr.io/crruton/mag`, CronJob, внешний PostgreSQL | регулярный сбор по портфелю |

Подробно, с восстановлением из резервной копии и замерами, — [docs/install.md](docs/install.md).
Шаблон для своих данных — [examples/sources/](examples/sources/).

> **Статус:** v0.2. Адаптеры Claude Code, GitHub Actions, Multica, CI-база
> PostgreSQL и CSV проверены на реальных данных: портфель автора, 7
> репозиториев, 126 запросов к агенту, 2 301 задание CI. Приёмка на проекте
> с договором и бухгалтерией впереди (E5.6).

## Зачем

Дрейф архитектуры — это не только «некрасивый код». Это деньги: переделки,
лишние токены агентов, лишние прогоны CI. На проекте с фиксированной ценой
каждый такой рубль вычитается из маржи. Линтеры находят нарушения, но не
говорят, сколько они стоят и что исправлять первым. MAG отвечает на эти
вопросы.

## Как работает

```
источники ──► адаптеры ──► канонический слой (JSONL/CSV) ──► ядро ──► отчёт
```

1. `mag snapshot` — адаптеры читают источники (только чтение) и пишут снимок
   в каноническом формате.
2. `mag report` — офлайн-отчёт по снимку: маржа проектов, себестоимость задачи
   и её дрейф, реестр дрейфов и хаков с процентами, MLR.
3. `mag publish` — запись в витрину PostgreSQL для дашбордов и оповещений
   Grafana (ADR-0004).
4. `mag export focus` — выгрузка затрат в FinOps компании в стандарте FOCUS
   1.5, `mag import focus` — импорт счетов (ADR-0006).

Если адаптера для вашей системы нет, выгрузите CSV по
[канонической схеме](openspec/changes/mvp-margin-report/specs/canonical-data/spec.md):
адаптер — удобство, а не условие.

| Что нужно ядру | Адаптеры | Позже |
|---|---|---|
| Задачи, проекты, связь с PR | Claude Code (запрос = задача), Multica | Jira, YouTrack, GitLab/GitHub Issues |
| Токены агентов по задачам, перезапуски | Claude Code, Multica | Codex, OTel GenAI |
| Минуты и ресурсы CI | GitHub Actions, база аналитики CI (PostgreSQL) | GitLab CI API |
| Часы людей | ручной ввод, CSV | ворклоги трекера |
| Цены | `prices.yaml` | — |

## Документы

- [Установка](docs/install.md) — демо, CLI, контейнер, Kubernetes, резервная копия.
- [Как пользоваться](docs/usage.md) — рабочий каталог, команды, источники.
- [Стенд](docs/deploy.md) — Grafana, PostgreSQL, Loki, VictoriaMetrics, SeaweedFS.
- [Обмен с FinOps](docs/finops-focus.md) — FOCUS, импорт счетов и финансов.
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
