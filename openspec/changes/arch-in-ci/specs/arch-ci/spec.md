## ADDED Requirements

### Requirement: Planned-рёбра

The baseline MAY list `planned` edges with `edge`, `adr` and `until` (date).
An observed planned edge SHALL pass the check while `until` is not in the
past. A planned edge without `adr` SHALL be a baseline error. An observed
planned edge after `until` SHALL be a violation «просроченное planned-ребро»
naming the ADR.

#### Scenario: Ребро по ADR до реализации

- **WHEN** в baseline planned `core -> billing` по ADR-0042 до 2027-01-31, а код уже импортирует
- **THEN** проверка проходит, отчёт показывает ребро как planned

#### Scenario: Срок вышел

- **WHEN** дата проверки позже `until`, ребро всё ещё не принято
- **THEN** проверка падает: «просроченное planned-ребро … ADR-0042: примите ребро или уберите зависимость»

### Requirement: Цена в сообщении

A rule or planned edge MAY have `price_rub_month`. A violation message SHALL
show it as «цена хака ≈ N ₽/мес».

#### Scenario: Запрет с ценой

- **WHEN** правило `adapters -> payments_db` forbid с `price_rub_month: 85800`
- **THEN** сообщение содержит «цена хака ≈ 85 800 ₽/мес»

### Requirement: GitHub Action

The repository SHALL provide a composite GitHub Action that installs MAG,
runs `mag arch check` on the checked-out repository, writes the report to the
job summary, posts or updates one comment in the pull request when a token
with `pull-requests: write` is given, and fails the job when the check fails.

#### Scenario: Нарушение в PR

- **WHEN** PR добавляет запрещённое ребро
- **THEN** job падает, в PR один комментарий MAG с нарушением, повторный прогон обновляет тот же комментарий
