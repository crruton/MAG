"""Доставка выгрузок в S3-совместимое хранилище (SeaweedFS, ADR-0006).

Адрес — переменная MAG_S3_ENDPOINT, ключи — AWS_ACCESS_KEY_ID и
AWS_SECRET_ACCESS_KEY. Нужна группа mag[s3] (boto3).
"""

from __future__ import annotations

import os
from pathlib import Path


def parse_target(target: str) -> tuple[str, str]:
    if not target.startswith("s3://"):
        raise ValueError("Ожидается адрес вида s3://bucket/prefix")
    bucket, _, prefix = target[5:].partition("/")
    if not bucket:
        raise ValueError("В адресе s3:// нет имени bucket")
    return bucket, prefix.strip("/")


def upload(files: list[Path], target: str, client=None) -> list[str]:
    bucket, prefix = parse_target(target)
    if client is None:
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("Для S3 нужна группа mag[s3] (boto3)") from exc
        endpoint = os.environ.get("MAG_S3_ENDPOINT")
        if not endpoint:
            raise RuntimeError("Не задана переменная окружения MAG_S3_ENDPOINT")
        client = boto3.client("s3", endpoint_url=endpoint)
    try:
        client.head_bucket(Bucket=bucket)
    except Exception:  # noqa: BLE001 — нет bucket или нет прав на чтение: пробуем создать
        client.create_bucket(Bucket=bucket)
    keys = []
    for file in files:
        key = f"{prefix}/{file.name}" if prefix else file.name
        client.upload_file(str(file), bucket, key)
        keys.append(f"s3://{bucket}/{key}")
    return keys
