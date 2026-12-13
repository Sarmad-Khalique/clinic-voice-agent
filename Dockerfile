# syntax=docker/dockerfile:1
# Voice agent image for LiveKit Cloud. It lives at the repo root because `lk agent create` /
# `lk agent deploy` build from the directory they run in, and the uv workspace's lockfile is
# here. (The tools API has its own image: api/Dockerfile.)
# Follows LiveKit's uv template: https://docs.livekit.io/deploy/agents/builds/

FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS base
ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

# --- build: install only the agent package ---
FROM base AS build
RUN apt-get update && apt-get install -y --no-install-recommends gcc g++ python3-dev \
  && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY agent/pyproject.toml agent/
COPY api/pyproject.toml api/
COPY worker/pyproject.toml worker/
RUN uv sync --locked --no-dev --package clinic-agent --no-install-workspace
COPY agent/ agent/
RUN uv sync --locked --no-dev --package clinic-agent
# No download-files step: the Silero VAD model ships in its plugin and the turn detector's
# local fallback ships in livekit-local-inference; on LiveKit Cloud the hosted turn detector
# is used.

# --- runtime: no build tools, unprivileged user ---
FROM base
RUN adduser --disabled-password --gecos "" --home /app --shell /sbin/nologin --uid 10001 appuser
WORKDIR /app
COPY --from=build --chown=appuser:appuser /app /app
ENV PATH="/app/.venv/bin:$PATH"
USER appuser

# LiveKit Cloud injects LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET at runtime.
CMD ["python", "-m", "clinic_agent.main", "start"]
