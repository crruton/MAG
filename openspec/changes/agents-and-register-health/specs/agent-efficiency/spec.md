## ADDED Requirements

### Requirement: Стоимость по агенту и модели

The system SHALL report per project, agent and model: tasks, closed tasks,
runs, failed runs, token cost, cost per closed task and waste. A task SHALL
be attributed to the agent and model of its runs.

#### Scenario: Два агента в проекте

- **WHEN** агент A закрыл 2 задачи на 100 ₽, агент B — 1 задачу на 90 ₽
- **THEN** ₽ на закрытую задачу: A — 50 ₽, B — 90 ₽

### Requirement: Имя и модель агента из источника

When the source reports agents with names and models, the adapter SHALL use
the agent's own model to price its tokens and its name as the agent label.
The configured `model` SHALL be used only for agents without a model.

#### Scenario: Модель агента в Multica

- **WHEN** `multica agent list` отдаёт агента `mai-reader` с моделью `claude-sonnet-5-5`
- **THEN** токены его задач считаются по цене `claude-sonnet-5-5`, а агент в отчёте — `mai-reader`

### Requirement: Эффективность кэша

The system SHALL report per agent the cache hit ratio (cache read tokens
divided by input, cache read and cache write tokens) and the share of cost
spent on cache writes. When the cache write share is above 50% and the hit
ratio is below 0.8, the report SHALL show a hint that the agent re-sends
context instead of reusing it.

#### Scenario: Плохое переиспользование

- **WHEN** запись в кэш — 65% стоимости, доля чтения кэша — 0,7
- **THEN** у агента подсказка «контекст плохо переиспользуется»
