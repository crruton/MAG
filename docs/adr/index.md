# Реестр архитектурных решений

Перед изменением кода сопоставьте затронутые пути с колонкой `Applies To` и
прочитайте все подходящие ADR со статусом APPROVED или LOCKED. История только
дополняется: старый ADR помечается `SUPERSEDED by ADR-XXXX`, но не
удаляется. Шаблон — [0000-template.md](0000-template.md).

| ID | Статус | Суть | Applies To |
|---|---|---|---|
| [ADR-0001](0001-porty-adaptery-kanonicheskiy-format.md) | APPROVED | Ядро работает только с открытым каноническим форматом; источники подключаются адаптерами только на чтение | `src/mag/**`, `examples/**` |
| [ADR-0002](0002-python-cli-snapshot-report.md) | APPROVED, частично заменён ADR-0004 | Python CLI, модель snapshot → report, отчёт одним HTML без сети | `src/mag/**`, `pyproject.toml` |
| [ADR-0003](0003-vetki-i-ci-geyty.md) | APPROVED | Ветки `dev` и `prod`, единая обязательная проверка `gate`, защита веток | `.github/**`, `scripts/**` |
| [ADR-0004](0004-vitrina-postgres-i-grafana.md) | APPROVED | Витрина PostgreSQL, `mag publish`, дашборды и оповещения Grafana как код; заменяет часть ADR-0002 | `src/mag/**`, `deploy/**`, `dashboards/**` |
| [ADR-0005](0005-logirovanie-i-monitoring.md) | APPROVED | JSON-логи с маскированием, журнал запусков в витрине, оповещения о тишине, необязательный OTLP | `src/mag/**`, `deploy/**`, `dashboards/**` |
| [ADR-0006](0006-konnektory-finops-focus.md) | APPROVED | Обмен с FinOps через стандарт FOCUS: экспорт затрат и unit-метрик, импорт счетов и финансов, центры затрат | `src/mag/finops/**`, `src/mag/adapters/**`, `examples/**` |
| [ADR-0008](0008-sposoby-postavki.md) | APPROVED | Три способа установки: демо-профиль compose, PyPI, образ GHCR; отказоустойчивость стенда | `Dockerfile`, `deploy/**`, `.github/workflows/release.yml`, `docs/install.md` |
| [ADR-0007](0007-mcp-server-bez-sdk.md) | APPROVED | MAG как MCP-сервер на stdio без SDK: пять инструментов только на чтение | `src/mag/mcp_server.py`, `src/mag/cli.py` |
| [ADR-0009](0009-chistka-trejlerov-avtora.md) | PROPOSED | Разовая чистка трейлеров `Co-Authored-By` из истории и один force-push; дальше запрет ADR-0003 действует | `.git/**` (история веток), `AGENTS.md` |
