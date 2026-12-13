# clinic-voice-agent

AI phone receptionist for a fictional clinic, built on LiveKit Agents. See `docs/requirements.md`, `docs/design.md`, and `docs/deployment.md` to deploy it.

## Layout

| Folder | What | Tooling |
|--------|------|---------|
| `agent/` | LiveKit voice agent (`clinic_agent`) | uv workspace member |
| `api/` | FastAPI tools service (`clinic_api`) | uv workspace member |
| `worker/` | Celery post-call worker (`clinic_worker`) | uv workspace member |
| `dashboard/` | Next.js dashboard | pnpm |
| `tests/` | Backend tests | pytest via uv |
| `docs/` | Requirements and design | – |

## Development setup

Environment and database (needs Docker running):

```bash
cp .env.example .env                 # then fill in API keys
docker compose up -d postgres        # Postgres on localhost:5433
docker compose ps                    # wait for "healthy"
```

Tools API (details in `api/README.md`):

```bash
(cd api && uv run alembic upgrade head)          # create tables
uv run python api/seed/seed.py                   # fake clinic data
uv run uvicorn clinic_api.main:app --reload      # http://localhost:8000/docs
```

Voice agent (details in `agent/README.md`), with the API running:

```bash
uv run python -m clinic_agent.main download-files   # once
uv run python -m clinic_agent.main console          # talk to it; Ctrl+T for text mode
```

Backend (Python 3.12, one shared uv workspace and lockfile):

```bash
uv sync                              # all members + dev tools
uv add --package clinic-api <pkg>    # add a dependency to one member
uv run pytest
uv run ruff check .
```

Dashboard:

```bash
cd dashboard && pnpm install && pnpm dev
```
