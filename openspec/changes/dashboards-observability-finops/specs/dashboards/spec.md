## ADDED Requirements

### Requirement: Публикация в витрину

The system SHALL provide `mag publish` that writes a computed snapshot into
a PostgreSQL schema `mag`. Every row SHALL carry the snapshot date and the
provenance label of each number. Publishing the same snapshot twice MUST NOT
duplicate rows.

#### Scenario: Повторная публикация

- **WHEN** пользователь дважды публикует снимок от 08.12.2026
- **THEN** в витрине одна версия данных этого снимка

#### Scenario: История для трендов

- **WHEN** в витрине снимки за 6 недель
- **THEN** дашборд строит тренд маржи и себестоимости задачи по неделям

### Requirement: Версия схемы витрины

The system SHALL version the mart schema with migrations and SHALL refuse to
publish into a mart with a newer unknown schema version.

#### Scenario: Старая версия MAG

- **WHEN** витрина уже на версии схемы 3, а MAG знает только версию 2
- **THEN** публикация отклоняется с сообщением о версиях

### Requirement: Дашборды как код

The repository SHALL contain Grafana dashboards as provisioning files that
use only the standard PostgreSQL data source: «Портфель», «Проект»,
«Реестр дрейфов», «Здоровье MAG».

#### Scenario: Портфель

- **WHEN** пользователь открывает дашборд «Портфель»
- **THEN** видит по проектам: тип договора, маржу или прогноз маржи, затраты
  поставки, затраты на дрейф, MLR и тренд
- **AND** у каждого числа видна метка происхождения

#### Scenario: Проект

- **WHEN** пользователь выбирает проект
- **THEN** видит себестоимость задачи против огибающей, всплески со списком
  задач и PR, каналы затрат, долю перезапусков и минуты CI на MR

#### Scenario: Реестр дрейфов

- **WHEN** пользователь открывает дашборд «Реестр дрейфов»
- **THEN** видит записи по приоритету, флаги «дешевле исправить» и
  «просрочено», разбивку по классам и осям

### Requirement: Деловые оповещения

The repository SHALL contain Grafana alert rules as code for: task cost above
envelope × threshold for two consecutive weeks, project MLR above threshold,
expired waiver, hack accrued interest above principal. Thresholds SHALL be
configurable.

#### Scenario: Дрейф себестоимости

- **WHEN** себестоимость задач проекта выше огибающей × 1,2 две недели подряд
- **THEN** срабатывает оповещение с проектом и ссылкой на дашборд проекта

### Requirement: Локальный стенд

The repository SHALL provide a compose file that starts PostgreSQL and
Grafana with provisioned dashboards, and a published example snapshot MUST
render on every dashboard.

#### Scenario: Демо за 5 минут

- **WHEN** пользователь поднимает стенд и публикует `examples/workspace`
- **THEN** все четыре дашборда показывают данные без ручной настройки

### Requirement: Доступ к данным

Dashboards and the mart SHALL expose people only as pseudonyms and MUST NOT
contain hourly data per person.

#### Scenario: Нет почасовых данных человека

- **WHEN** пользователь ищет на дашборде часы конкретного человека
- **THEN** таких данных нет: только агрегаты по проекту и задаче
