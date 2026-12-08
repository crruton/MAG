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
| `projects.yaml` | проекты: договор, цена или ставка, ETC, даты, центр затрат, ручные часы |
| `prices.yaml` | ₽ за 1 млн токенов по модели, минута CI, себестоимость часа по ролям |
| `drifts.yaml` | реестр дрейфов и хаков |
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

Порядок еженедельного запуска: `snapshot` → `report` → `publish` →
`export focus` → `export units`. Примеры расписания — в [стенде](deploy.md).

## Источники

```yaml
sources:
  multica:
    type: multica
    projects: {"<id проекта в Multica>": alpha}
  ci:
    type: ci_postgres
    dsn_env: MAG_CI_DSN
    projects: {"group/alpha": alpha}   # путь проекта в CI → проект MAG
    # query: свой SQL, если схема базы CI другая
```

Адаптер Multica вызывает уже авторизованный CLI `multica … --output json`.
Его разбор терпим к формату, но на реальном выводе ещё не сверен (E2.1).

## Метки чисел

Каждое число в отчёте, витрине и выгрузке несёт метку: **измерено** (из
источника), **оценка** (расчёт по данным), **допущение** (ввёл человек).
Результат расчёта получает самую слабую метку входов. «Нет данных» — это не
ноль: источник был недоступен.
