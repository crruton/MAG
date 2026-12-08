# Каноническая схема данных

Версия схемы: 1. Это контракт между адаптерами и ядром (ADR-0001). Любой
источник можно выгрузить в JSONL или CSV с этими полями без кода.
Требования к поведению — в спецификации
[`canonical-data`](../openspec/changes/mvp-margin-report/specs/canonical-data/spec.md).

## Поля

| Сущность | Обязательные поля | Необязательные поля |
|---|---|---|
| `project` | `id`, `name`, `contract` (`fixed_price` \| `tm`), `currency` | `price`, `etc_rub`, `client_rate_per_hour`, `pass_through_agent_costs`, `started_at`, `ends_at` |
| `task` | `id`, `project_id`, `title`, `status`, `created_at` | `closed_at`, `url` |
| `agent_run` | `id`, `task_id`, `started_at`, `model`, `input_tokens`, `output_tokens` | `cache_read_tokens`, `cache_write_tokens`, `is_rerun`, `is_aggregate`, `agent` |
| `ci_job` | `id`, `project_id`, `started_at`, `duration_s` | `pipeline_id`, `pull_request_id`, `task_id`, `runner`, `status` |
| `worklog` | `project_id`, `person`, `date`, `hours` | `task_id`, `billable`, `role` |
| `pull_request` | `id`, `project_id`, `created_at` | `task_id`, `merged_at`, `url` |
| `price` | `kind` (`token` \| `ci_minute` \| `hour`), `key`, `rub`, `valid_from` | `token_type` (`input` \| `output` \| `cache_read` \| `cache_write`) |

## Соглашения

- Даты и время — ISO 8601, UTC.
- Деньги — рубли, десятичная точка.
- Люди (`person`) — только псевдонимы.
- Цена часа: `price.kind = hour`, `key` — роль из `worklog.role` или `default`.
- Неизвестные поля сохраняются и игнорируются ядром.
