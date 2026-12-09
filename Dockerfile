# Образ CLI MAG: mag snapshot / report / publish / export в контейнере (CI, CronJob, demo).
#   docker build -t mag .
#   docker run --rm -v "$PWD/workspace:/ws" mag report -w /ws
FROM python:3.13-slim

LABEL org.opencontainers.image.source="https://github.com/crruton/MAG" \
      org.opencontainers.image.description="MAG: сколько маржи проекта съедают архитектурные дрейфы" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[publish,parquet,s3]" \
 && useradd --create-home --uid 10001 mag
COPY examples ./examples
RUN chown -R mag /app/examples

USER mag
ENTRYPOINT ["mag"]
CMD ["--help"]
