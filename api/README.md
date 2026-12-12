# api/

FastAPI + SQLAlchemy tools service. The voice agent stays thin and calls this over HTTP; only this service touches Postgres.

## Layers

```
clinic_api/
  api/            HTTP only: routes, request/response schemas, error → status mapping,
                  dependency wiring (composition root)
  services/       business rules; each public method is one transaction (services commit)
  repositories/   data access; queries and DB-error translation, never commit
  models/         SQLAlchemy entities and the schema (indexes, constraints)
  domain/         business errors with stable codes; no framework imports
  config.py       settings from .env
  db.py           engine and per-request session
```

Dependencies point inward only: `api → services → repositories → models`, and every layer may use `domain`. `tests/api/test_architecture.py` fails the build if a layer imports an outer one (for example a service importing FastAPI, or a route importing a repository).

Rules of thumb:

- **Routes** parse input, call one service method, map the returned entity to a response schema. No queries, no commits.
- **Services** enforce business rules and own the transaction. They take and return plain values and entities, never HTTP schemas.
- **Repositories** are the only place that builds queries. They translate database errors that have business meaning (the active-slot unique index) into domain errors.
- **Domain errors** carry a `code` (`slot_unavailable`, `patient_not_found`, …). `api/errors.py` maps their category to a status: not found → 404, conflict → 409, invalid request → 422. The agent branches on `detail`.

## Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Liveness |
| GET | `/patients/lookup?name=&dob=` | Identify caller: exact DOB + fuzzy name (`pg_trgm`) |
| GET | `/slots/available?start_date=&end_date=[&provider_id=&earliest=&latest=]` | Up to 3 free slots; dates inclusive, times in clinic local time |
| POST | `/appointments` | Book `{patient_id, slot_id, idempotency_key}`; safe to retry |
| POST | `/messages` | Take a callback message |
| POST | `/calls` | Start a call record |
| POST | `/calls/{id}/turns` | Log a turn with latency metrics |
| POST | `/calls/{id}/end` | End a call with an outcome |
| GET | `/reports/latency?since=` | Median and p95 per-turn latency (ms), optionally since an ISO time |

Interactive docs at `http://localhost:8000/docs` while the API is running.

## Double-booking guarantees

- **Same request retried** (timeout, network blip): the `idempotency_keys` table maps the key to the appointment it created, so a retry returns the same appointment. A key reused with a different request is rejected (`422 idempotency_key_reused`). Concurrent requests with the same key are serialised with a Postgres advisory lock.
- **Two callers, one slot**: the partial unique index `uq_appointments_active_slot` (on `slot_id` where `status = 'booked'`) lets exactly one insert win; the other gets `409 slot_unavailable`. Cancelled bookings don't block the slot.

## Commands (from the repo root)

`DATABASE_URL` picks the database: local Docker (default) or Supabase, with the password in `DB_PASSWORD` (see `.env.example`). Migrations, seeding and the API all follow it. Tests don't: they always use `clinic_test` on local Docker (or `TEST_DATABASE_URL`) and refuse any database whose name doesn't end in `_test`, because they drop and recreate it.

```bash
docker compose up -d postgres                      # local database (also needed for tests)
(cd api && uv run alembic upgrade head)            # apply migrations
uv run python api/seed/seed.py                     # reset + fake data (dev only)
uv run uvicorn clinic_api.main:app --reload        # http://localhost:8000
uv run pytest tests/api                            # uses a separate clinic_test database
(cd api && uv run alembic revision --autogenerate -m "...")   # new migration after model changes
```
