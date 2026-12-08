## Что и зачем

<!-- Одно-два предложения. Ссылка на изменение OpenSpec, если есть. -->

## Relevant ADRs

<!-- ID из docs/adr/index.md или «нет релевантных ADR». -->

## Changes an accepted decision?

- [ ] No
- [ ] Yes — какое условие `Reconsider When` сработало и чем это подтверждено:
- [ ] Not sure — нужен человек до одобрения

## Проверка

- [ ] `python -m ruff check . && python -m ruff format --check .`
- [ ] `python -m pytest -q`
- [ ] `python scripts/check_docs.py`
- [ ] `openspec validate --all --strict`
- [ ] Запись в `CHANGELOG.md`, если менялось поведение
- [ ] Нет реальных данных проектов, секретов, внутренних адресов
