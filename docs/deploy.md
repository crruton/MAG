# Стенд: Grafana, витрина, логи, метрики, хранилище

Решения: [ADR-0004](adr/0004-vitrina-postgres-i-grafana.md),
[ADR-0005](adr/0005-logirovanie-i-monitoring.md),
[ADR-0006](adr/0006-konnektory-finops-focus.md).

```
mag ──OTLP──► OpenTelemetry Collector ──► Loki (логи)
 │                                    └─► VictoriaMetrics (метрики, совместим с Prometheus)
 ├── publish ──► PostgreSQL (витрина mag) ◄── Grafana: 5 дашбордов + 9 оповещений
 └── export ──► SeaweedFS (S3) ──► FinOps компании
```

## Локально одной командой (Windows)

```
$env:MAG_MULTICA_DIR = "C:\work\multica"     # клон multica-ai/multica с .env
powershell -File deploy/local.ps1 up       # Docker Desktop, Multica, стенд MAG
powershell -File deploy/local.ps1 status
powershell -File deploy/local.ps1 down     # остановить; данные остаются в томах
powershell -File deploy/local.ps1 down -StopDocker
```

Скрипт запускает Docker Desktop, если он выключен, при первом запуске
создаёт `deploy/.env` со случайными паролями (не печатает их) и ждёт
готовности Multica (API 8085, веб 4500) и Grafana (3000). Без
`MAG_MULTICA_DIR` поднимается только стенд MAG.

## Запуск вручную

```
cp deploy/.env.example deploy/.env        # задайте пароли
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d

export MAG_PG_DSN=postgresql://mag:<пароль>@127.0.0.1:5432/mag
export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318
export MAG_S3_ENDPOINT=http://127.0.0.1:8333 AWS_ACCESS_KEY_ID=local AWS_SECRET_ACCESS_KEY=local

mag publish -w examples/workspace
mag export focus -w examples/workspace --from 2026-10-01 --s3 s3://mag-exports/demo
```

Grafana: http://127.0.0.1:3000 (admin и пароль из `deploy/.env`), папка
**MAG**. Удалить стенд вместе с данными:
`docker compose -f deploy/docker-compose.yml down -v`. Все ресурсы помечены
`mag.stand=1`; порты открыты только на 127.0.0.1.

## Дашборды

| Дашборд | Что показывает |
|---|---|
| MAG · Портфель | маржа, затраты, дрейф, проценты, MLR по проектам и по снимкам; предупреждения |
| MAG · Проект | себестоимость задачи по неделям против огибающей, каналы, перезапуски, CI на MR, задачи выше огибающей |
| MAG · Реестр дрейфов | реестр по приоритету, «дешевле исправить», просрочки, проценты по классам и проектам |
| MAG · Агенты | ₽ на закрытую задачу по агентам и моделям, неудачные запуски, эффективность кэша и подсказки |
| MAG · Здоровье | возраст снимка, неудачные запуски, источники, записи без цены, логи (Loki), длительность (VictoriaMetrics) |

Дашборды и правила оповещений генерируются `scripts/build_dashboards.py`;
руками JSON не правится. CI проверяет актуальность файлов и выполняет каждый
SQL-запрос на витрине.

## Оповещения

| Правило | Срабатывает, когда |
|---|---|
| Дрейф себестоимости две недели подряд | p95 недели выше огибающей × порог в двух последних неделях |
| MLR проекта выше порога | MLR > 5% |
| Просроченное исключение | у открытой записи реестра истёк срок |
| Хак дороже исправления | накопленные проценты > стоимости исправления |
| Данные MAG устарели | последний снимок старше 8 дней |
| Запуск MAG упал | неудачный запуск за сутки |
| Источник недоступен два запуска подряд | два последних снимка без источника |
| Нет цены для модели или роли | в последнем снимке есть записи без цены |
| Маржа проекта ниже целевой | прогноз маржи, % < `target_margin` |

Пороги — стартовые гипотезы (калибровка — E13.6).

**Telegram (E22.3).** Задайте в `deploy/.env`:

```
MAG_TELEGRAM_BOT_TOKEN=<токен бота от @BotFather>
MAG_TELEGRAM_CHAT_ID=<id чата или группы>
```

и выполните `deploy/local.ps1 up`: скрипт включит канал
(`deploy/grafana/optional/telegram.yaml` → `provisioning/alerting/`), Grafana
подставит значения из окружения. Без значений канал не включается.

## Расписание

MAG — пакетный запуск, не сервис. Примеры:

- cron — [`deploy/schedule/mag-weekly.sh`](../deploy/schedule/mag-weekly.sh);
- Kubernetes — [`deploy/schedule/cronjob.yaml`](../deploy/schedule/cronjob.yaml).

## Общий стенд

Для стенда, которым пользуются несколько человек:

- задайте учётные записи S3 в SeaweedFS (`-s3.config` с identities) вместо
  анонимного доступа;
- ограничьте папку **MAG** в Grafana ролями: в витрине маржа проектов;
- держите стенд во внутренней сети компании.
