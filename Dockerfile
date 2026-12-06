# syntax=docker/dockerfile:1.7
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN groupadd --gid 10001 sentinel \
    && useradd --uid 10001 --gid sentinel --create-home --shell /bin/bash sentinel

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:0.5.14 /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
COPY alembic.ini ./
COPY alembic ./alembic

RUN uv sync --frozen --no-dev --no-editable \
    && chown -R sentinel:sentinel /app

ENV PATH="/app/.venv/bin:$PATH"

USER sentinel

ENTRYPOINT ["tasksentinel"]
CMD ["--help"]
