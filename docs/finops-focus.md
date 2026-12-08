# Обмен с FinOps: FOCUS

Решение — [ADR-0006](adr/0006-konnektory-finops-focus.md). Код —
`src/mag/finops/`.

## Версия и что сверено

Целевая версия — **FOCUS 1.5**, последняя на 08.12.2026 по сайту
спецификации и странице релизов. Сверено:

- имена колонок по списку колонок спецификации;
- допустимые значения `ChargeCategory` (Usage, Purchase, Tax, Credit,
  Adjustment), `ChargeFrequency` (One-Time, Recurring, Usage-Based),
  `ServiceCategory` (19 значений);
- `Tags` — JSON-объект, сериализованный в строку.

**Не сверено построчно:** тип и обязательность каждой колонки, формат даты и
чисел (MAG пишет ISO 8601 UTC вида `2026-12-01T00:00:00Z` и десятичную
точку). Перед подключением к конкретному инструменту FinOps сверьте эти
пункты с разделами спецификации «Date/Time Format» и «Numeric Format». Это
открытая часть задачи E17.1.

## Выгрузка: `mag export focus`

Одна строка — затраты одного дня по проекту, задаче и каналу.

| Колонка | Значение |
|---|---|
| `BilledCost`, `EffectiveCost`, `ListCost`, `ContractedCost` | ₽, одинаковые: у MAG нет скидок |
| `BillingCurrency` | `RUB` |
| `ChargePeriodStart` / `End` | сутки, UTC |
| `BillingPeriodStart` / `End` | месяц |
| `ChargeCategory` / `ChargeFrequency` | `Usage` / `Usage-Based` |
| `ServiceCategory` / `ServiceName` | токены: `AI and Machine Learning` / `AI coding agents`; CI: `Developer Tools` / `CI pipelines`; часы: `Business Applications` / `Delivery staff` |
| `ConsumedQuantity` / `ConsumedUnit` | млн токенов, минуты, часы |
| `SubAccountId` | проект |
| `ResourceId` | задача (или проект, если задачи нет) |
| `SkuId` | модель, раннер или роль |
| `Tags` | `{"project", "cost_center", "task"}` |
| `x_ProvenanceLabel`, `x_CostCenter`, `x_FocusVersion` | собственные колонки MAG |

Часы людей в выгрузку не входят без `--include-people`: это решение о
раскрытии себестоимости персонала.

## Unit-метрики: `mag export units`

CSV: `snapshot_date, project_id, cost_center, metric, value, unit, label`.
Метрики: `cost_per_closed_task`, `mlr`, `open_drift_interest`, `margin`,
`delivery_cost`.

## Импорт счетов: `mag import focus`

Строки счёта распределяются по проектам по тегу (`finops.import.tag_key`,
по умолчанию `project`) и по правилам категорий:

```yaml
finops:
  import:
    tag_key: project
    projects: {"grp-alpha": alpha}     # значение тега → проект MAG
    rules:
      - match: {ServiceCategory: "Developer Tools"}
        category: ci                   # заменяет допущение «цена минуты CI»
      - match: {ServiceCategory: Compute}
        category: infra
```

Строка без тега проекта попадает в «нераспределённое» и в предупреждение
отчёта, а не теряется. Затраты CI из счёта получают метку «измерено» и
распределяются по задачам пропорционально минутам (метка «оценка»).

## Финансы проекта: `mag import finance`

- `--kind projects`: `id, price, client_rate_per_hour, cost_center,
  started_at, ends_at, etc_rub` — приоритетнее `projects.yaml`, метка
  «измерено»;
- `--kind invoices`: `project_id, period_start, period_end, amount_rub,
  hours, id` — выручка T&M по выставленным счетам.

## Доставка

`--s3 s3://bucket/prefix` загружает файл в SeaweedFS или другое
S3-совместимое хранилище (`MAG_S3_ENDPOINT`, `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`). Bucket создаётся, если его нет.
