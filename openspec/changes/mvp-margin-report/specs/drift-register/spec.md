## ADDED Requirements

### Requirement: Запись реестра

The system SHALL read a drift register `drifts.yaml` where each entry has
`id`, `project_id`, `kind` (`drift` | `hack`), `title`, `owner`, `opened_at`,
`interest_rub_month`, `principal_rub`, and optional `adr`, `task_ids`,
`expires_at`, `status` (`open` | `planned` | `fixed` | `accepted`).

#### Scenario: Неполная запись

- **WHEN** у записи нет `owner` или `interest_rub_month`
- **THEN** проверка сообщает id записи и недостающее поле

### Requirement: Окупаемость и приоритет

For each open entry, the system SHALL compute payback in months as
`principal_rub / interest_rub_month`, priority as
`interest_rub_month / principal_rub`, and accrued interest since `opened_at`.
The register MUST be sorted by priority, highest first.

#### Scenario: Хак со слайда

- **WHEN** Interest 85 800 ₽/мес, Principal 87 600 ₽, запись открыта 2 месяца назад
- **THEN** окупаемость ≈ 1,02 месяца
- **AND** накопленные проценты ≈ 171 600 ₽

### Requirement: Хак дороже исправления

The system SHALL flag an open `hack` entry whose accrued interest exceeds its
principal.

#### Scenario: Хак пережил точку безубыточности

- **WHEN** накопленные проценты хака больше стоимости исправления
- **THEN** запись помечена «дешевле исправить» в начале реестра

### Requirement: Просроченные исключения

The system SHALL flag an entry whose `expires_at` is in the past and whose
status is not `fixed`.

#### Scenario: Истёк срок

- **WHEN** у записи `expires_at` вчера и статус `accepted`
- **THEN** запись помечена «просрочено» с именем владельца

### Requirement: MLR

The system SHALL compute MLR per project as the sum of `interest_rub_month`
of open entries divided by the project's monthly revenue, and SHALL label it
`допущение` while interest values are entered manually. For a `fixed_price`
project, monthly revenue SHALL be the contract price divided by the number
of contract months between `started_at` and `ends_at`; without these dates
MLR MUST be shown as «нет данных».

#### Scenario: MLR проекта

- **WHEN** открытые записи дают 350 000 ₽/мес, выручка проекта 10 000 000 ₽/мес
- **THEN** MLR проекта равен 3,5% с меткой «допущение»

#### Scenario: MLR fixed price

- **WHEN** договор на 12 000 000 ₽ на 6 месяцев, открытые записи дают 100 000 ₽/мес
- **THEN** месячная выручка равна 2 000 000 ₽, MLR — 5%

### Requirement: Связь с измеренными затратами

When an entry lists `task_ids`, the system SHALL show next to it the measured
delivery cost of those tasks.

#### Scenario: Запись с задачами

- **WHEN** запись связана с двумя задачами с себестоимостью 40 000 ₽ и 25 000 ₽
- **THEN** рядом с записью показано «измерено: 65 000 ₽ по 2 задачам»
