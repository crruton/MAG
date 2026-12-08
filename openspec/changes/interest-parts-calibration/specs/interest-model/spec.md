## ADDED Requirements

### Requirement: Interest из частей

A register entry MAY have `interest_parts`, a list of parts with `channel`
(`C1`…`C4`) and `kind`: `hours` (`hours_per_event` × `events_per_month` ×
hour price of `role`, default `default`), `risk` (`probability` ×
`impact_rub`), `rub` (`rub_month`), `tasks` (measured monthly cost of the
entry's `task_ids`). When parts are given, the entry's Interest SHALL be
their sum, labelled with the weakest label of the parts, and the report SHALL
show the breakdown by channel.

#### Scenario: Кейс слайда 8

- **WHEN** части: 4 релиза × 5 ч × 2 190 ₽, риск 0,1 × 300 000 ₽, нагрузка 12 000 ₽
- **THEN** Interest равен 85 800 ₽/мес, расшифровка: C2 43 800, C3 30 000, C1 12 000

#### Scenario: Части и число расходятся

- **WHEN** задан и `interest_rub_month`, и части, и они отличаются больше чем на 10%
- **THEN** берётся сумма частей, а отчёт выводит предупреждение с обеими цифрами

### Requirement: Калибровка Interest

For an entry with `task_ids`, the system SHALL compute the measured monthly
cost as the measured cost of those tasks divided by the entry age in months
(at least one month), and the calibration ratio as measured monthly cost
divided by Interest, labelled with the weakest label of its inputs (at most
`оценка`; `допущение` while Interest is entered by a person). The report SHALL show the average
ratio per project.

#### Scenario: Заявлено больше, чем измерено

- **WHEN** Interest 40 000 ₽/мес, связанные задачи стоили 20 000 ₽ за 2 месяца
- **THEN** измерено 10 000 ₽/мес, калибровка ×0,25 с меткой «допущение»
