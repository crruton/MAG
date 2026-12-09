## ADDED Requirements

### Requirement: Демо одной командой

The repository SHALL provide a `demo` compose profile that starts PostgreSQL,
Grafana and a one-shot MAG job publishing the example workspace, so that the
dashboards show data without manual steps.

#### Scenario: Чистая машина

- **WHEN** пользователь выполняет `docker compose --profile demo up -d`
- **THEN** дашборды MAG в Grafana показывают данные примера без ручного `mag publish`

### Requirement: Отказоустойчивость стенда

Every long-running stand service SHALL have a healthcheck and a restart
policy, and the stand SHALL provide a documented backup and restore of the
mart.

#### Scenario: Падение PostgreSQL

- **WHEN** контейнер PostgreSQL перезапускается
- **THEN** Grafana и следующий `mag publish` продолжают работу без ручных действий
