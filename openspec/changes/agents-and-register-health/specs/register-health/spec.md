## ADDED Requirements

### Requirement: Метрики процесса реестра

The system SHALL report per project: open entries, entries fixed
(`status: fixed`), entries accepted as a waiver (`status: accepted` or
`resolution: waiver`), the fix rate within 4 months (entries fixed within
4 months of `opened_at` divided by entries opened at least 4 months before
the snapshot) and the median lifetime in days (closed: `closed_at` −
`opened_at`; open: snapshot date − `opened_at`).

#### Scenario: Доля устранённых за 4 месяца

- **WHEN** 4 записи открыты больше 4 месяцев назад, 1 из них устранена за 2 месяца
- **THEN** доля устранённых за 4 месяца — 25%

#### Scenario: Без закрытых записей

- **WHEN** записей старше 4 месяцев нет
- **THEN** доля устранённых — «нет данных», а не 0
