# syntax=docker/dockerfile:1
# Tools API image for Render. Build from the repo root (the uv workspace and its lockfile):
#   docker build -f api/Dockerfile -t clinic-api .

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# --- build: install only the API package and its locked dependencies ---
FROM base AS build
WORKDIR /app
# uv needs every workspace member's manifest to read the lockfile; sources come later so
# dependency layers are reused when only code changes.
COPY pyproject.toml uv.lock ./
COPY agent/pyproject.toml agent/
COPY api/pyproject.toml api/
COPY worker/pyproject.toml worker/
RUN uv sync --locked --no-dev --package clinic-api --no-install-workspace
COPY api/ api/
RUN uv sync --locked --no-dev --package clinic-api

# --- runtime: no build tools, unprivileged user ---
FROM base
RUN adduser --disabled-password --gecos "" --home /app --shell /sbin/nologin --uid 10001 appuser
WORKDIR /app
COPY --from=build --chown=appuser:appuser /app /app
ENV PATH="/app/.venv/bin:$PATH"
USER appuser

# Migrations run on every start: Alembic skips what's already applied, and Render's free plan
# has no separate pre-deploy step. Render sets PORT.
CMD ["sh", "-c", "alembic -c api/alembic.ini upgrade head && exec uvicorn clinic_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
