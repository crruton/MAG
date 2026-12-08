## ADDED Requirements

### Requirement: Статус запуска

The canonical `agent_run` SHALL accept an optional `status`; the values
`failed`, `error`, `cancelled` and `timeout` mean the run did not deliver a
result.

#### Scenario: Статус из Multica

- **WHEN** Multica отдаёт запуск со статусом `failed`
- **THEN** запись `agent_run` несёт `status: failed`

### Requirement: Стоимость неудачных запусков

The system SHALL report, per task and per project, the token cost of failed
runs. When a failed run carries its own tokens, its cost SHALL be labelled
`измерено`. When tokens are known only as a task total, the cost SHALL be
the task token cost times the share of failed runs, labelled `оценка`.

#### Scenario: Токены по каждому запуску

- **WHEN** у задачи два запуска с токенами на 300 ₽ и 200 ₽, первый неудачный
- **THEN** потери задачи — 300 ₽ с меткой «измерено»

#### Scenario: Токены суммой по задаче (Multica)

- **WHEN** токены задачи стоят 90 ₽ суммой, из трёх запусков один неудачный
- **THEN** потери задачи — 30 ₽ с меткой «оценка»

#### Scenario: Потери в отчёте и витрине

- **WHEN** в проекте есть неудачные запуски
- **THEN** отчёт, витрина и дашборд «Проект» показывают потери в ₽ и долю
  неудачных запусков
