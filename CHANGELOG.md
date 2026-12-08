# Changelog

Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версии —
[SemVer](https://semver.org/lang/ru/).

## [Unreleased]

### Added

- Ядро v0.1: каноническая схема и снимок с манифестом, импорт CSV,
  псевдонимизация людей, адаптеры `manual`, `multica` (через CLI, разбор
  терпим к формату — сверка с реальным выводом впереди, E2.1) и `ci_postgres`.
- Расчёты: цены по дате, себестоимость задачи по каналам, маржа fixed price
  (факт, EAC, прогноз) и T&M (выручка, риск списания, перевыставленное),
  метки происхождения, огибающая p95 с порогом и минимальной выборкой,
  доля перезапусков, минуты CI на MR, реестр дрейфов (Interest, Payback,
  приоритет, накоплено, «дешевле исправить», «просрочено», тяжесть B×E×I, MLR).
- Отчёт Markdown и автономный HTML; витрина PostgreSQL (`mag publish`);
  выгрузка FOCUS 1.5 и unit-метрик (`mag export`), импорт счетов FOCUS и
  финансов (`mag import`), доставка в S3 (SeaweedFS).
- JSON-логи с маскированием секретов, журнал запусков, экспорт по OTLP.
- Синтетический пример `examples/workspace` (кейс хака слайдов 8 и 12).
- Стенд `deploy/docker-compose.yml`: PostgreSQL, Grafana, Loki,
  VictoriaMetrics, OpenTelemetry Collector, SeaweedFS. Четыре дашборда и
  восемь правил оповещений как код (`scripts/build_dashboards.py`), примеры
  расписания (cron, Kubernetes CronJob).
- CI: задание `mart` (витрина и каждый SQL дашбордов на PostgreSQL) и
  `stand` (стенд в Docker, проверка через API Grafana, Loki, VictoriaMetrics,
  SeaweedFS). Документация: `docs/usage.md`, `docs/deploy.md`,
  `docs/finops-focus.md`.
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

- Экспорт логов и метрик по OTLP не включался с OpenTelemetry SDK 1.46
  (`LoggingHandler` убран из SDK). MAG отправляет OTLP/HTTP JSON сам, без
  зависимостей; группа `mag[otel]` удалена (уточнение ADR-0005).
- Оповещения Grafana уходили в ошибку на свежем стенде до первой
  публикации: PostgreSQL стенда теперь создаёт схему витрины при первом
  запуске (`deploy/postgres/init`, генерируется из миграций).
- Ошибки внешних систем (S3, база) в командах `mag` дают понятное сообщение
  и запись в журнал запусков вместо трассировки.
- Проверка секретов запускает gitleaks напрямую по всей истории: gitleaks-action
  падал на первом push с корневым коммитом.
