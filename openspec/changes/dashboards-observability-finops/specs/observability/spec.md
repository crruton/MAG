## ADDED Requirements

### Requirement: Структурированные логи

Every command SHALL write JSON log lines with `ts`, `level`, `run_id`,
`command`, `source`, `event`, `duration_ms`, `records`, `error` to stderr and
to `workspace/logs/`.

#### Scenario: Сбой источника в логе

- **WHEN** адаптер Multica завершился ошибкой
- **THEN** в логе строка уровня `error` с `source: multica`, `run_id` и текстом ошибки

### Requirement: Маскирование

Logs MUST NOT contain tokens, passwords, connection strings with credentials
or real person names.

#### Scenario: DSN в ошибке подключения

- **WHEN** ошибка подключения к базе содержит строку подключения с паролем
- **THEN** в логе пароль заменён на `***`

### Requirement: Журнал запусков

The system SHALL record every run in the mart (`mag.run`, `mag.source_status`)
with command, start, duration, result, record counts and the status of each
source.

#### Scenario: Запуск записан

- **WHEN** завершился `mag snapshot`
- **THEN** в журнале запись с итогом и статусом каждого источника

### Requirement: Технические оповещения

The repository SHALL contain alert rules as code for: failed run, data older
than a freshness threshold (default 8 days), a source unavailable for two
consecutive runs, a model or role without price.

#### Scenario: Тихий сбой расписания

- **WHEN** последний успешный снимок старше 8 дней
- **THEN** срабатывает оповещение «данные устарели»
- **AND** дашборды показывают дату снимка рядом с цифрами

### Requirement: Экспорт по OTLP

When `OTEL_EXPORTER_OTLP_ENDPOINT` is set, the system SHALL export logs and
run metrics over OTLP. Without it, the system MUST work with no network
calls for telemetry.

#### Scenario: Без внешнего стека

- **WHEN** переменная не задана
- **THEN** логи пишутся в файл, телеметрия наружу не отправляется
