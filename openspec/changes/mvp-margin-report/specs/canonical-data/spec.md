## ADDED Requirements

### Requirement: Канонические сущности

The system SHALL accept data only as canonical entities: `project`, `task`,
`agent_run`, `ci_job`, `worklog`, `pull_request`, `price`.

Обязательные и необязательные поля каждой сущности перечислены в
[канонической схеме](../../../../../docs/canonical-schema.md).

#### Scenario: Запись без обязательного поля

- **WHEN** в файле `agent_run.jsonl` строка 12 не содержит `model`
- **THEN** проверка снимка сообщает файл, номер строки и имя поля
- **AND** отчёт не строится, пока ошибка не исправлена

#### Scenario: Неизвестное поле

- **WHEN** запись содержит поле, которого нет в схеме
- **THEN** поле сохраняется в снимке и игнорируется ядром без ошибки

### Requirement: Агрегированные запуски

When a source reports token usage only per task, the adapter SHALL write
the tokens as `agent_run` records with `is_aggregate: true`. When the source
also lists the runs of the task, the adapter SHALL write one `agent_run` per
run without tokens (`is_aggregate: false`) and the rerun share SHALL be
computed from them. Without run records the system MUST NOT compute the
rerun share and SHALL show it as «нет данных».

#### Scenario: Источник без детализации по запускам

- **WHEN** источник отдаёт токены задачи одной суммой по модели
- **THEN** в снимке одна запись `agent_run` с `is_aggregate: true`
- **AND** доля перезапусков по этой задаче в отчёте — «нет данных»

#### Scenario: Токены суммой, запуски списком (Multica)

- **WHEN** источник отдаёт токены задачи суммой и отдельно список из двух запусков
- **THEN** токены записаны агрегатом, а запуски — двумя записями без токенов
- **AND** доля перезапусков по задаче равна 1 из 2

### Requirement: Снимок

The system SHALL store each snapshot as a directory
`workspace/snapshots/<YYYYMMDD>/` with one file per entity and a manifest
`manifest.json` listing every source, its status (`ok` | `unavailable`),
record counts, schema version and capture time.

#### Scenario: Снимок создан

- **WHEN** пользователь запускает `mag snapshot`
- **THEN** создаётся каталог снимка с файлами сущностей и манифестом
- **AND** снимок предыдущей даты не изменяется

### Requirement: Импорт CSV

The system SHALL accept CSV files with the same columns as the canonical
fields, and a report built from CSV MUST equal a report built from the same
data in JSONL.

#### Scenario: Данные без адаптера

- **WHEN** пользователь кладёт `worklog.csv` по схеме в каталог снимка
- **THEN** `mag report` использует эти часы так же, как часы из адаптера

### Requirement: Адаптеры только читают

Adapters SHALL only read their sources, SHALL take credentials only from
environment variables, and MUST NOT write to any external system.

#### Scenario: Учётные данные в конфигурации

- **WHEN** файл конфигурации содержит поле, похожее на токен или пароль
- **THEN** команда завершается с ошибкой и просит перенести его в переменную
  окружения

### Requirement: Сбой адаптера не роняет снимок

When a source is unavailable, the system SHALL mark it `unavailable` in the
manifest with the reason and continue with the other sources. Missing data
MUST NOT be reported as zero.

#### Scenario: Нет доступа к базе CI

- **WHEN** база аналитики CI недоступна во время `mag snapshot`
- **THEN** манифест содержит `ci: unavailable` и причину
- **AND** отчёт показывает затраты на CI как «нет данных», а не 0 ₽

### Requirement: Псевдонимизация людей

The system SHALL replace person identifiers with stable pseudonyms before
writing a snapshot. The mapping MUST be stored only in `workspace/`.

#### Scenario: Отчёт без имён

- **WHEN** ворклоги содержат имена сотрудников
- **THEN** в снимке и отчёте вместо имён стоят псевдонимы вида `person-3f2a`
