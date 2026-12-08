# Реестр архитектурных решений

Перед изменением кода сопоставьте затронутые пути с колонкой `Applies To` и
прочитайте все подходящие ADR со статусом APPROVED или LOCKED. История только
дополняется: старый ADR помечается `SUPERSEDED by ADR-XXXX`, но не
удаляется. Шаблон — [0000-template.md](0000-template.md).

| ID | Статус | Суть | Applies To |
|---|---|---|---|
| [ADR-0001](0001-porty-adaptery-kanonicheskiy-format.md) | PROPOSED | Ядро работает только с открытым каноническим форматом; источники подключаются адаптерами только на чтение | `src/mag/**`, `examples/**` |
| [ADR-0002](0002-python-cli-snapshot-report.md) | PROPOSED | Python CLI, модель snapshot → report, отчёт одним HTML без сети | `src/mag/**`, `pyproject.toml` |
| [ADR-0003](0003-vetki-i-ci-geyty.md) | PROPOSED | Ветки `dev` и `prod`, единая обязательная проверка `gate`, защита веток | `.github/**`, `scripts/**` |
