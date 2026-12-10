## Context

v0.2: E7.5, E8.1, E8.2. Основа — изменение `architecture-ratchet`.

## Decisions

- **Action composite**, без контейнера: `pip install` MAG из тега Action,
  затем `mag arch check --out`.
- **Один комментарий**: ищется по маркеру `<!-- mag-arch -->`, обновляется.
- **Без токена** комментарий не пишется, отчёт уходит в job summary.
- **Дата проверки** для planned — текущая дата UTC; тесты задают дату явно.
- **Самопроверка** — workflow MAG запускает Action на себе (`uses: ./`).

## Risks / Trade-offs

- [Комментарий из форка без прав] → только job summary, проверка всё равно падает.
