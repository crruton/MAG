## ADDED Requirements

### Requirement: Метки происхождения чисел

Every monetary or derived number in the report SHALL carry one provenance
label: `измерено` (from a source), `оценка` (computed from measured data) or
`допущение` (entered by a person). A number derived from inputs with
different labels MUST take the weakest label (`допущение` < `оценка` <
`измерено`).

#### Scenario: Маржа с ручным ETC

- **WHEN** прогноз маржи fixed price использует ETC из конфигурации
- **THEN** прогноз маржи помечен «допущение»

### Requirement: Себестоимость поставки

The system SHALL compute delivery cost per task and per project as the sum of
agent token cost, CI cost and people cost, using the price valid on the date
of each record.

#### Scenario: Смена цены модели

- **WHEN** цена модели изменилась 1-го числа
- **THEN** запуски до 1-го числа считаются по старой цене, после — по новой

#### Scenario: Нет цены для модели

- **WHEN** у запуска агента модель без цены в `prices.yaml`
- **THEN** отчёт выводит предупреждение с именем модели и числом запусков
- **AND** эти токены не включаются в сумму молча

### Requirement: Цена от провайдера

When an `agent_run` carries `cost_usd` (the provider's own price), the system
SHALL convert it to rubles with the `fx` price for `USD` valid on the run date
and label it `измерено`. Without an `fx` price the system MUST warn and MUST
NOT count the run as zero.

#### Scenario: Стоимость, посчитанная провайдером

- **WHEN** запуск несёт `cost_usd: 2.5`, а курс USD — 90 ₽
- **THEN** стоимость токенов запуска — 225 ₽ с меткой «измерено»

#### Scenario: Нет курса

- **WHEN** у запуска есть `cost_usd`, а курса USD в ценах нет
- **THEN** отчёт выводит предупреждение «Нет цены: курс «USD»»

### Requirement: Себестоимость часа по ролям

The system SHALL price a worklog hour by `price` with `kind: hour` and `key`
equal to the worklog `role`, falling back to `key: default`. A worklog
without a matching price MUST produce a warning and MUST NOT be counted as
zero cost.

#### Scenario: Роль без своей ставки

- **WHEN** у ворклога роль `qa`, а в ценах есть только `default`
- **THEN** часы считаются по ставке `default`

#### Scenario: Нет ни роли, ни ставки по умолчанию

- **WHEN** у ворклога нет подходящей цены часа
- **THEN** отчёт выводит предупреждение с проектом и числом часов

### Requirement: Маржа fixed price

For a `fixed_price` project, the system SHALL report actual cost to date,
estimate at completion (actual cost plus ETC) and forecast margin in rubles
and percent of contract price.

#### Scenario: Расчёт прогноза маржи

- **WHEN** цена договора 10 000 000 ₽, факт затрат 6 000 000 ₽, ETC 2 500 000 ₽
- **THEN** прогноз маржи равен 1 500 000 ₽ и 15%

### Requirement: Маржа T&M

For a `tm` project, the system SHALL report billed revenue, margin, the
write-off risk from non-billable hours, and the client money spent on tasks
marked as drift.

#### Scenario: Перевыставляемые затраты агентов

- **WHEN** у проекта `pass_through_agent_costs: true`
- **THEN** затраты на токены и CI не вычитаются из маржи
- **AND** отчёт показывает их отдельной строкой «перевыставлено клиенту»

### Requirement: Дрейф себестоимости задачи

The system SHALL compute, per project, an envelope equal to the p95 of closed
task cost over a baseline window (default 4 weeks) and SHALL flag tasks and
weeks whose cost exceeds the envelope times a threshold (default 1.2). With
fewer closed tasks than the minimum sample (default 20), the system MUST show
actual values without a drift verdict.

#### Scenario: Всплеск себестоимости

- **WHEN** за неделю себестоимость трёх задач превысила огибающую × 1,2
- **THEN** отчёт показывает эти задачи, их PR и долю каждого канала затрат

#### Scenario: Мало данных

- **WHEN** в базовом окне 8 закрытых задач
- **THEN** отчёт показывает факт и сообщение «мало данных для огибающей»

### Requirement: Сигналы переделок

The system SHALL report the agent rerun share per project and CI minutes per
merged pull request, with their change against the baseline window.

#### Scenario: Рост перезапусков

- **WHEN** доля перезапусков выросла с 10% до 25%
- **THEN** отчёт показывает рост и задачи с наибольшим числом перезапусков

### Requirement: Формат отчёта

The system SHALL produce a Markdown file and a single self-contained HTML
file that makes no network requests. The report MUST show the snapshot date,
the status of each source and the portfolio table: project, contract type,
margin, delivery cost, drift-affected cost, MLR.

#### Scenario: Отчёт офлайн

- **WHEN** пользователь открывает HTML без сети
- **THEN** отчёт отображается полностью

#### Scenario: Отчёт на синтетическом примере

- **WHEN** пользователь запускает `mag report` на снимке из `examples/`
- **THEN** отчёт строится без доступа к источникам и сети
