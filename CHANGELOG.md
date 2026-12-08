# Changelog

Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версии —
[SemVer](https://semver.org/lang/ru/).

## [Unreleased]

### Added

- Каркас репозитория: ветки `dev` и `prod`, CI-гейты (ruff, pytest на Linux и
  Windows, проверка документации, OpenSpec, секреты, changelog, пробелы),
  хук запрета push в `prod`.
- PRD v0.1 и ADR-0001…0003: порты и адаптеры с открытым каноническим
  форматом, Python CLI с моделью snapshot → report, ветки и гейты.
- Изменение OpenSpec `mvp-margin-report`: канонические данные, отчёт о марже,
  реестр дрейфов.
- CLI-заготовка `mag --version`.
- Бэклог `docs/BACKLOG.md`: 15 эпиков по фазам v0.1 → v1.0 со ссылками на
  слайды презентации, критериями готовности и списком «вне объёма».
- Предложенные решения по открытым вопросам (PRD, раздел 9) и поправки
  спецификации: агрегированные запуски агента, цена часа по ролям, MLR для
  fixed price.
- ADR-0004…0006 и изменение OpenSpec `dashboards-observability-finops`
  (на утверждении): витрина PostgreSQL и дашборды Grafana, логирование и
  мониторинг, коннекторы FinOps через FOCUS. Эпики E15–E17 в бэклоге.

### Changed

- ADR-0001…0003 и спецификация `mvp-margin-report` утверждены 08.12.2026,
  вместе с решениями по открытым вопросам PRD.

### Fixed

- Проверка секретов запускает gitleaks напрямую по всей истории: gitleaks-action
  падал на первом push с корневым коммитом.
