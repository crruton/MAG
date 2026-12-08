#!/bin/sh
# Еженедельный запуск MAG. Пример crontab (понедельник, 05:17):
#   17 5 * * 1  /opt/mag/deploy/schedule/mag-weekly.sh >> /var/log/mag-weekly.log 2>&1
# Переменные окружения (MAG_WORKSPACE, MAG_PG_DSN, MAG_CI_DSN, OTEL_EXPORTER_OTLP_ENDPOINT,
# MAG_S3_ENDPOINT, AWS_*) задаются в /etc/mag.env — не в этом файле.
set -eu
[ -f /etc/mag.env ] && . /etc/mag.env

mag snapshot
mag report
mag publish
mag export focus --s3 "s3://mag-exports/$(date +%Y)"
mag export units --s3 "s3://mag-exports/$(date +%Y)"
