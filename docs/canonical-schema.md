# Каноническая схема данных

Версия схемы: 1. Это контракт между адаптерами и ядром (ADR-0001). Любой
источник можно выгрузить в JSONL или CSV с этими полями без кода.
Требования к поведению — в спецификации
[`canonical-data`](../openspec/changes/mvp-margin-report/specs/canonical-data/spec.md).

## Поля

| Сущность | Обязательные поля | Необязательные поля |
|---|---|---|
| `project` | `id`, `name`, `contract` (`fixed_price` \| `tm`), `currency` | `price`, `etc_rub`, `client_rate_per_hour`, `pass_through_agent_costs`, `started_at`, `ends_at`, `cost_center`, `label`, `etc_method`, `target_margin` |
| `task` | `id`, `project_id`, `title`, `status`, `created_at` | `closed_at`, `url` |
| `agent_run` | `id`, `task_id`, `started_at`, `model`, `input_tokens`, `output_tokens` | `cache_read_tokens`, `cache_write_tokens`, `is_rerun`, `is_aggregate`, `agent`, `cost_usd`, `status` |
| `ci_job` | `id`, `project_id`, `started_at`, `duration_s` | `pipeline_id`, `pull_request_id`, `task_id`, `runner`, `status` |
| `worklog` | `project_id`, `person`, `date`, `hours` | `task_id`, `billable`, `role` |
| `pull_request` | `id`, `project_id`, `created_at` | `task_id`, `merged_at`, `url` |
| `price` | `kind` (`token` \| `ci_minute` \| `hour` \| `fx`), `key`, `rub`, `valid_from` | `token_type` (`input` \| `output` \| `cache_read` \| `cache_write`), `label` |
| `cost_line` | `project_id`, `date`, `category` (`ci` \| `infra` \| `other`), `rub`, `source` | `task_id`, `description` |
| `invoice` | `project_id`, `period_start`, `period_end`, `amount_rub` | `hours`, `id` |

## Соглашения

- `cost_line` и `invoice` приходят из FinOps и учётной системы
  ([обмен с FinOps](finops-focus.md)).
- `label` — метка происхождения (`измерено`, `оценка`, `допущение`). Цена
  токена по умолчанию «измерено», цена минуты CI и часа — «допущение».

- Даты и время — ISO 8601, UTC.
- Деньги — рубли, десятичная точка.
- Люди (`person`) — только псевдонимы.
- Цена часа: `price.kind = hour`, `key` — роль из `worklog.role` или `default`.
- Курс: `price.kind = fx`, `key = USD` — ₽ за доллар; переводит `agent_run.cost_usd`
  (цену, которую посчитал провайдер) в рубли.
- Неизвестные поля сохраняются и игнорируются ядром.
