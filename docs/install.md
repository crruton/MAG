# Установка

Три способа, по глубине внедрения. Решение — [ADR-0008](adr/0008-sposoby-postavki.md).

| Способ | Что нужно | Сколько времени | Для чего |
|---|---|---|---|
| [Демо](#1-демо-за-5-минут) | Docker | 5 минут | посмотреть дашборды на синтетическом примере |
| [CLI](#2-свои-данные-за-час) | Python 3.11+ | час | свои журналы Claude Code и GitHub Actions |
| [Контейнер и Kubernetes](#3-команда-платформы) | Docker или Kubernetes, PostgreSQL | день | регулярный сбор для команды или портфеля |

## 1. Демо за 5 минут

```
git clone https://github.com/crruton/MAG && cd MAG
docker compose -f deploy/docker-compose.demo.yml up -d
```

Откройте http://127.0.0.1:3000 → папка **MAG**. Вход на чтение без пароля;
администратор — `admin` / `mag-demo`. Контейнер `mag-demo` один раз публикует
пример из `examples/workspace` в витрину и завершается.

Удалить демо вместе с данными:

```
docker compose -f deploy/docker-compose.demo.yml down -v
```

Демо — отдельный проект `mag-demo`: тома основного стенда оно не трогает. Порты
3000 и 5432 открыты только на 127.0.0.1; если их занимает основной стенд,
сначала остановите его. Пароли демо фиксированные: для своих данных
используйте `deploy/.env` (способ 3 или `deploy/local.ps1`).

## 2. Свои данные за час

```
pipx install mag-architecture-guide        # или: pip install mag-architecture-guide
mkdir ws && cp examples/sources/*.yaml ws/ # шаблон: Claude Code + GitHub Actions
# замените проекты и репозитории в ws/mag.yaml, лимиты в ws/projects.yaml
export GITHUB_TOKEN=...                    # read-only; без него — 60 запросов в час
mag snapshot -w ws
mag report -w ws                           # ws/out/mag-<дата>.html открывается без сети
```

Шаблон лежит в репозитории. Без клона его можно скачать:
`https://raw.githubusercontent.com/crruton/MAG/dev/examples/sources/mag.yaml`.

Нет адаптера для вашего трекера или CI — положите CSV по
[канонической схеме](canonical-schema.md) в `ws/inputs/`.

Группы зависимостей: `pip install "mag-architecture-guide[publish,s3,parquet]"`
— витрина PostgreSQL, выгрузка в S3, FOCUS в Parquet.

Дашборды на своих данных: поднимите стенд (`deploy/local.ps1 up` на Windows
или раздел «Запуск вручную» в [deploy.md](deploy.md)) и выполните
`mag publish -w ws`.

## 3. Команда платформы

### Образ контейнера

```
docker run --rm -v "$PWD/ws:/ws" -e GITHUB_TOKEN \
  -v "$HOME/.claude/projects:/claude:ro" \
  ghcr.io/crruton/mag:latest snapshot -w /ws
```

В контейнере путь к журналам Claude Code задайте в `ws/mag.yaml`:
`paths: [/claude]`.

### Kubernetes

[`deploy/schedule/cronjob.yaml`](../deploy/schedule/cronjob.yaml) — CronJob раз в
неделю: снимок, отчёт, публикация в витрину, выгрузка FOCUS в S3. Секреты
(`MAG_PG_DSN`, `GITHUB_TOKEN`, ключи S3) — в Secret `mag-env`.

- **Масштаб.** Одно рабочее пространство (`workspace_id`) — один CronJob.
  Витрина общая: несколько рабочих пространств пишут в одну базу, не мешая
  друг другу (E22.1). PostgreSQL лучше управляемый. Grafana без состояния:
  дашборды и оповещения приходят из `dashboards/` и `deploy/grafana/`.
- **Параллельные запуски.** `concurrencyPolicy: Forbid` в CronJob. Повторная
  публикация того же снимка не дублирует строки.
- **Сбой источника.** Источник получает статус «недоступен», снимок
  продолжается, в отчёте — «нет данных», а не ноль. Оповещение — после двух
  запусков подряд без источника.

## Резервная копия и восстановление

Сервис `pg-backup` стенда раз в сутки делает `pg_dump` витрины в том
`pgbackup`: 7 файлов `mag-Mon.dump` … `mag-Sun.dump`, каждый перезаписывается
через неделю.

Восстановление (пример — копия за понедельник):

```
docker compose -f deploy/docker-compose.yml --env-file deploy/.env \
  exec pg-backup sh -c 'pg_restore -h postgres -U mag -d mag --clean --if-exists /backup/mag-Mon.dump'
```

Витрину можно и пересобрать: снимки в `ws/snapshots/` не меняются, а
`mag publish -w ws --snapshot <каталог>` по очереди восстанавливает историю.

## Замеры

На портфеле автора 09.12.2026 (ноутбук, Windows 11, 7 репозиториев):

| Операция | Объём | Время |
|---|---|---|
| `mag snapshot` | 126 запросов Claude Code, 2 301 задание GitHub Actions | 1 мин 45 с |
| `mag report` | 7 проектов | < 2 с |
| `mag publish` | 169 строк витрины | 0,7 с |

Нагрузочный замер на 100 проектах — в [плане релиза](PLAN-release-0.2.md).
