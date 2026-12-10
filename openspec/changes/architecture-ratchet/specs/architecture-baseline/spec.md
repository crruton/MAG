## ADDED Requirements

### Requirement: Baseline как код

The system SHALL read `architecture/baseline.yaml` with `elements` (name and
path globs), `rules` (`from`, `to`, `mode`: `forbid` | `warn`, optional
`adr` and `why`), frozen `edges` (`from -> to`) and the policy `new_edges`
(`forbid` | `warn`, default `forbid`). A file SHALL belong to the first
element whose glob matches it.

#### Scenario: Файл вне элементов

- **WHEN** файл не подходит ни под один glob
- **THEN** его рёбра не учитываются, а отчёт перечисляет такие файлы

### Requirement: Извлечение рёбер

The system SHALL extract file-level import edges from Python sources
(absolute and relative imports inside the project) and SHALL accept a JSON
edge list from other tools: dependency-cruiser output (`modules[].source`,
`dependencies[].resolved`) or `[{"from": path, "to": path}]`. File edges
SHALL be lifted to element edges; edges inside one element are ignored.

#### Scenario: Относительный импорт

- **WHEN** `src/mag/adapters/manual.py` делает `from ..schema import ENTITIES`
- **THEN** получено ребро файлов `adapters/manual.py → schema.py`

### Requirement: Храповик

`mag arch init` SHALL freeze the current element graph into `edges`.
`mag arch check` SHALL report observed element edges absent from `edges`
as new edges, failing when `new_edges` is `forbid`. `mag arch accept` SHALL
replace `edges` with the observed graph minus forbidden edges.

#### Scenario: Новое ребро

- **WHEN** после `init` появляется импорт из ядра в адаптер
- **THEN** `check` сообщает новое ребро с файлами и завершается с кодом 1

#### Scenario: Ребро исчезло

- **WHEN** замороженное ребро больше не наблюдается
- **THEN** `check` проходит, а `accept` удаляет ребро: храповик затягивается

### Requirement: Правила

An observed edge matching a `forbid` rule SHALL fail the check even if it is
frozen; a `warn` rule SHALL only be reported. Each violation message SHALL
name the files, the rule, its ADR and the way out: remove the dependency or
record a decision (ADR) and accept the edge.

#### Scenario: Запрещённая связь

- **WHEN** ядро импортирует модуль адаптеров, а правило `core → adapters` — `forbid` по ADR-0001
- **THEN** проверка падает с сообщением: файлы, правило, ADR-0001, что сделать

### Requirement: EdgeDrift

The system SHALL compute EdgeDrift = (|U| + 0.5·|M|) / |D|, where D are
frozen edges, U observed edges not frozen, M frozen edges not observed.
Without frozen edges the value MUST be «нет данных».

#### Scenario: Пример слайда 18

- **WHEN** заморожено 24 ребра, новых 5, исчезнувших 2
- **THEN** EdgeDrift равен 0,25
