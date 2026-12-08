## Why

Этап v0.2 продолжается (бэклог E7.5, E8.1, E8.2). Храповик работает
локально и в CI самого MAG, но:
- слайд 24: решение до реализации оформляется planned-ребром с ADR, а
  просроченное planned становится дрейфом;
- слайд 17: обязательный контроль — серверная проверка в PR;
- слайд 29, лайфхак 2: ошибка должна подсказывать правильный путь и цену хака.

## What Changes

- `planned` в baseline: ребро, ADR, срок. Наблюдаемое planned-ребро
  проходит; без ADR — ошибка baseline; после срока — нарушение.
- Цена ребра в правиле или planned (`price_rub_month`): сообщение
  показывает её.
- GitHub Action (`action.yml` в корне MAG): ставит MAG, запускает
  `mag arch check`, публикует отчёт комментарием в PR и падает при
  нарушениях.

## Capabilities

### New Capabilities

- `arch-ci`: planned-рёбра, цена в сообщении, GitHub Action.

### Modified Capabilities

—

## Impact

- `architecture/baseline.yaml`: поле `planned`, `price_rub_month` в правилах.
- `action.yml` в корне репозитория; самопроверка Action в CI MAG.
