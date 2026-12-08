## ADDED Requirements

### Requirement: ETC по темпу затрат

For a `fixed_price` project with `ends_at`, the system SHALL compute
`etc_run_rate` as the average weekly delivery cost over the last forecast
window (default 4 weeks) times the weeks remaining until `ends_at`, labelled
`оценка` or weaker when its inputs are weaker (an assumed hour price makes it
`допущение`). Without `ends_at` or without costs in the window, the value MUST be
«нет данных».

#### Scenario: Темп затрат

- **WHEN** за последние 4 недели затраты 400 000 ₽, до конца договора 10 недель
- **THEN** `etc_run_rate` равен 1 000 000 ₽ с меткой не сильнее «оценка»

### Requirement: ETC по задачам

The system SHALL compute `etc_tasks` as the number of open tasks (status not
`done` and not `cancelled`) times the median cost of tasks closed in the
forecast window, labelled `оценка`. Without closed tasks in the window the
value MUST be «нет данных».

#### Scenario: Открытые задачи

- **WHEN** открыто 12 задач, медиана себестоимости закрытых за окно — 25 000 ₽
- **THEN** `etc_tasks` равен 300 000 ₽

### Requirement: Выбор способа ETC

The project field `etc_method` (`manual`, `run_rate`, `tasks`) SHALL choose
the ETC used for EAC and forecast margin. When it is not set, the system
SHALL use `manual` if `etc_rub` is given, otherwise `run_rate`. The report
MUST show all three ETC values side by side.

#### Scenario: Ручной ETC расходится с темпом

- **WHEN** `etc_rub` = 500 000 ₽, а `etc_run_rate` = 1 000 000 ₽
- **THEN** отчёт показывает обе цифры, а EAC считается по выбранному способу

### Requirement: Что, если

For a `fixed_price` project, the system SHALL report the forecast margin when
the remaining cost (ETC) grows 1.2 and 1.5 times. Without ETC the values MUST
be «нет данных».

#### Scenario: Рост оставшихся затрат в 1,5 раза

- **WHEN** цена 10 000 000 ₽, факт 6 000 000 ₽, ETC 2 000 000 ₽
- **THEN** маржа при ×1,5 равна 1 000 000 ₽

### Requirement: Целевая маржа

The project field `target_margin` (fraction, e.g. 0.25) SHALL be compared
with the forecast margin percent; the project SHALL be flagged «ниже цели»
when it is lower. The repository SHALL contain a Grafana alert rule for it.

#### Scenario: Маржа ниже цели

- **WHEN** `target_margin` = 0.30, прогноз маржи — 27,8%
- **THEN** проект помечен «ниже цели» и срабатывает оповещение
