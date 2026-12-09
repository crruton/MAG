## ADDED Requirements

### Requirement: Адаптер Claude Code

The `claude_code` adapter SHALL read Claude Code JSONL session logs read-only
and produce one `task` per session and project and aggregated `agent_run`
records per model. Usage of one API response MUST be counted once even when
the log repeats it. Prompt and answer text MUST NOT leave the adapter.

#### Scenario: Повторы ответа в журнале

- **WHEN** журнал содержит три записи с одним `message.id`
- **THEN** токены этого ответа учтены один раз

#### Scenario: Сессия в двух проектах

- **WHEN** рабочий каталог сессии сменился с одного проекта на другой
- **THEN** токены разделены на две задачи по проектам

#### Scenario: Каталог вне проектов

- **WHEN** рабочий каталог не совпадает ни с одним проектом из конфигурации
- **THEN** проект берётся по путям в вызовах инструментов этого ответа или по последнему проекту сессии
- **AND** если проекта нет, токены не попадают в снимок

### Requirement: Адаптер GitHub Actions

The `github_actions` adapter SHALL read workflow runs and their jobs through
the GitHub REST API read-only and produce `ci_job` records with duration,
runner, status and the pull request key `<project>!<number>`. The token MUST
come from an environment variable named in the configuration.

#### Scenario: Перезапуск workflow

- **WHEN** у запуска `run_attempt` больше 1
- **THEN** задания помечены статусом с признаком перезапуска

#### Scenario: Нет токена

- **WHEN** переменная окружения с токеном не задана
- **THEN** адаптер читает публичные репозитории без токена или источник помечается недоступным
