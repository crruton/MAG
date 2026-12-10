# Как пользоваться MAG

## Установка

```
python -m pip install -e ".[publish,s3]"   # без групп работает офлайн-отчёт
```

Группы: `publish` — витрина PostgreSQL, `s3` — выгрузка в SeaweedFS,
`parquet` — FOCUS в Parquet. Экспорт логов и метрик по OTLP работает без
дополнительных пакетов: достаточно переменной `OTEL_EXPORTER_OTLP_ENDPOINT`.

## Рабочий каталог

Реальные данные живут вне git, в каталоге `workspace/` (или в `$MAG_WORKSPACE`).
Полный синтетический пример — [`examples/workspace`](../examples/workspace).

| Файл | Что в нём |
|---|---|
| `mag.yaml` | источники, окна и пороги огибающей, правила импорта FOCUS |
| `projects.yaml` | проекты: договор, цена или ставка, ETC и способ прогноза `etc_method` (`manual`, `run_rate`, `tasks`), целевая маржа `target_margin`, даты, центр затрат, ручные часы |
| `prices.yaml` | ₽ за 1 млн токенов по модели, минута CI, себестоимость часа по ролям |
| `drifts.yaml` | реестр дрейфов и хаков; для метрик процесса — `closed_at` и `resolution` (`fix`, `waiver`); Interest можно задать частями `interest_parts` по каналам C1–C4 (пример — запись D-1 в `examples/workspace/drifts.yaml`) |
| `inputs/*.csv` | данные без адаптера по [канонической схеме](canonical-schema.md) |

Доступы к источникам — только переменные окружения (`MAG_CI_DSN`,
`MAG_PG_DSN`, …). Поле, похожее на пароль или токен, в конфигурации MAG
отклоняет.

## Команды

| Команда | Что делает |
|---|---|
| `mag snapshot` | читает источники в `snapshots/<дата>/`; сбой источника — пометка, не падение |
| `mag validate` | проверяет снимок и реестр |
| `mag report` | Markdown и HTML в `out/` |
| `mag publish` | снимок и журнал запусков — в витрину PostgreSQL (`$MAG_PG_DSN`) |
| `mag export focus [--from --to] [--format parquet] [--include-people] [--s3 s3://bucket/prefix]` | затраты поставки в формате FOCUS |
| `mag export units [--s3 …]` | unit-метрики: ₽ на задачу, MLR, проценты дрейфов, маржа |
| `mag import focus <счёт.csv>` | счёт FOCUS → затраты по проектам (`inputs/cost_line.csv`) |
| `mag import finance <файл.csv> --kind projects\|invoices` | цена договора, центр затрат, выставленные счета |
| `mag mcp` | сервер MCP для Claude Code и других клиентов |

Публикация снимка заменяет в витрине снимок той же даты того же каталога
(`workspace_id`); другие каталоги не затрагиваются.

Порядок еженедельного запуска: `snapshot` → `report` → `publish` →
`export focus` → `export units`. Примеры расписания — в [стенде](deploy.md).

## Архитектурный храповик

`architecture/baseline.yaml` в проверяемом репозитории — элементы (glob путей),
правила `forbid`/`warn` со ссылкой на ADR и замороженные рёбра.

```
mag arch init --repo . --roots src      # заморозить текущий граф (храповик)
mag arch check --repo .                 # новые рёбра, нарушения, EdgeDrift; код 1 — не пройдено
mag arch accept --repo .                # принять граф после решения (ADR); исчезнувшие рёбра удаляются
mag arch check --repo . --edges deps.json   # другие языки: вывод dependency-cruiser или [{from, to}]
```

**Planned-рёбра** — решение до реализации (слайд 24): ребро проходит до
срока, после — нарушение, пока не выполнен `accept`:

```yaml
planned:
- {edge: core -> billing, adr: ADR-0042, until: 2027-01-31, price_rub_month: 160000}
rules:
- {from: adapters, to: payments_db, mode: forbid, adr: ADR-0001, price_rub_month: 85800}
```

`price_rub_month` попадает в сообщение: «цена хака ≈ 85 800 ₽/мес».

**В CI любого репозитория** — GitHub Action MAG:

```yaml
permissions:
  contents: read
  pull-requests: write
steps:
  - uses: actions/checkout@v4
  - uses: crruton/MAG@prod          # или тег версии
    with:
      github-token: ${{ secrets.GITHUB_TOKEN }}
```

Отчёт уходит в job summary и в один комментарий PR (обновляется при
повторном прогоне); при нарушении job падает.

Python разбирается встроенно. Для JS/TS: `depcruise src --output-type json > deps.json`.
Пример правил — `architecture/baseline.yaml` самого MAG: границы ADR-0001
проверяются в его CI.

## Вопросы из Claude Code (MCP)

`mag mcp` — сервер MCP на stdio ([ADR-0007](adr/0007-mcp-server-bez-sdk.md)).
Подключение — файл `.mcp.json` в проекте или `claude mcp add`:

```json
{
  "mcpServers": {
    "mag": {
      "command": "mag",
      "args": ["mcp"],
      "env": {"MAG_WORKSPACE": "C:/work/MAG/workspace"}
    }
  }
}
```

Инструменты (только чтение последнего снимка): `portfolio`, `project_margin`,
`task_cost`, `top_drifts`, `agents`. Примеры вопросов: «сколько стоила
задача MAI-1», «какие дрейфы дороже исправить сейчас», «какой агент дешевле
на закрытую задачу».

## Несколько рабочих каталогов

Поле `workspace_id` в `mag.yaml` — ключ каталога в витрине. Каталоги с
разными `workspace_id` публикуются в одну витрину и не затирают друг друга;
в дашбордах каталог выбирается переменной «Рабочий каталог». Без поля —
`default`.

## Источники

```yaml
sources:
  multica:
    type: multica
    projects: {"<id проекта в Multica>": alpha}
    model: claude-sonnet-5-5           # запасная модель, если у агента в Multica её нет
    models_by_agent: {"<id агента>": claude-opus-4-1}   # если агенты на разных моделях
  ci:
    type: ci_postgres
    dsn_env: MAG_CI_DSN
    projects: {"group/alpha": alpha}   # путь проекта в CI → проект MAG
    # query: свой SQL, если схема базы CI другая
```

Адаптер Multica вызывает уже авторизованный CLI `multica … --output json`.
Формат сверен по исходному коду Multica (коммит `b86ef79c9`):

- `issue usage` отдаёт токены задачи суммой, без модели. Часть, которую
  оценил сам провайдер (`cost_usd_ticks`), переводится в рубли по курсу
  `fx/USD` из `prices.yaml`. Остальные токены считаются по модели из
  `model` или `models_by_agent`.
- `issue runs` даёт запуски без токенов; по ним считается доля перезапусков.
- Даты закрытия у задачи нет: для `done` берётся `updated_at`.
- PR связываются с заданиями CI по ключу `проект!номер`.

08.12.2026 адаптер проверен на живой Multica 0.4.21 (задача MAI-1 в MAI
Code). Реальный ответ совпал с форматом из кода, плюс поле
`unreported_task_count`: если оно больше нуля, отчёт предупреждает, что
затраты по задаче занижены. Агент Claude Code не сообщает свою стоимость
(`cost_usd_ticks` = 0), поэтому все его токены считаются по цене модели.

### Claude Code и GitHub Actions

Готовый шаблон — [`examples/sources/mag.yaml`](../examples/sources/mag.yaml).
Multica не нужна.

```yaml
sources:
  claude_code:
    type: claude_code
    paths: [~/.claude/projects]          # журналы Claude Code на этой машине
    since: 2026-11-01
    projects:                            # подстрока пути → проект MAG
      work/alpha: alpha
    repos: {acme/alpha: alpha}           # PR из записей pr-link
  github_actions:
    type: github_actions
    token_env: GITHUB_TOKEN              # без токена — 60 запросов в час
    since: 2026-11-01
    repos: {acme/alpha: alpha}
```

**Claude Code.** Задача — один запрос человека к агенту: от промпта до
следующего промпта в той же сессии (`task_unit: session` — вся сессия одной
задачей). Ответ модели пишется в журнал несколько раз, токены считаются один
раз на `message.id`. Проект берётся по рабочему каталогу; если каталог вне
проектов — по путям в вызовах инструментов, затем по последнему проекту
сессии. Субагенты — отдельный агент `claude-code/subagent`. Текст промптов и
ответов адаптер не сохраняет. Журналы хранятся на машине около 30 дней:
запускайте снимок хотя бы раз в неделю.

**GitHub Actions.** Одно задание workflow — одна запись `ci_job` с раннером,
длительностью, статусом и ключом PR `проект!номер`. Перезапуск помечается
статусом `…:rerun`. Задания читаются в 8 потоков: 7 репозиториев и 2 300
заданий — около 2 минут. Минута считается по `prices.yaml` с ключом раннера
(`ubuntu-latest`, `windows-latest`, `macos-latest`) или `default`.

## Метки чисел

Каждое число в отчёте, витрине и выгрузке несёт метку: **измерено** (из
источника), **оценка** (расчёт по данным), **допущение** (ввёл человек).
Результат расчёта получает самую слабую метку входов. «Нет данных» — это не
ноль: источник был недоступен.
