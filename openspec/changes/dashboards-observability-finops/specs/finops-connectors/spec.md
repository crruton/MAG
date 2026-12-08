## ADDED Requirements

### Requirement: Экспорт в формате FOCUS

The system SHALL provide `mag export focus` that writes delivery costs (agent
tokens, CI, optionally people hours) as FOCUS-conformant CSV or Parquet. Each
row SHALL carry tags `project`, `cost_center`, `task` and the provenance
label. The FOCUS version SHALL be stated in the file metadata and in the
documentation.

#### Scenario: Выгрузка за месяц

- **WHEN** пользователь выгружает затраты за ноябрь
- **THEN** файл проходит проверку колонок и типов FOCUS
- **AND** сумма затрат в файле равна сумме затрат поставки в отчёте за ноябрь

### Requirement: Unit-метрики для FinOps

The system SHALL export per project and period: cost per closed task, MLR,
total interest of open drift entries, with provenance labels.

#### Scenario: Unit-метрики

- **WHEN** пользователь выгружает unit-метрики за неделю
- **THEN** у каждой метрики есть проект, период, значение и метка происхождения

### Requirement: Импорт счетов FOCUS

The system SHALL import billing data in FOCUS format and allocate costs to
projects by configurable tag rules. Allocated CI costs SHALL replace the
assumed price per CI minute and SHALL be labelled `измерено`.

#### Scenario: Стоимость CI по счетам

- **WHEN** импортирован счёт за раннеры CI с тегом проекта
- **THEN** затраты CI проекта берутся из счёта с меткой «измерено»

#### Scenario: Строка без тега

- **WHEN** строка счёта не подходит ни под одно правило
- **THEN** затрата попадает в «нераспределённое», а не исчезает

### Requirement: Финансовые данные проекта

The system SHALL import contract price, billed hours (T&M) and cost center
per project from CSV matching the canonical schema. Imported values SHALL
take precedence over `projects.yaml` and SHALL be labelled `измерено`.

#### Scenario: Цена договора из учётной системы

- **WHEN** выгрузка финансов содержит цену договора проекта
- **THEN** расчёт маржи использует её, а не значение из `projects.yaml`

### Requirement: Центры затрат

Every project SHALL map to a cost center. A project without a cost center
MUST appear in exports under `unassigned` with a warning.

#### Scenario: Проект без центра затрат

- **WHEN** у проекта не указан `cost_center`
- **THEN** выгрузка содержит его под `unassigned`, а отчёт выводит предупреждение
