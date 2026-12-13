"""Shared fixtures for API and agent tests.

Tests run against a real Postgres database: `clinic_test` on the local docker-compose server,
or TEST_DATABASE_URL. Deliberately not derived from DATABASE_URL, which may point at the hosted
database (Supabase): the fixtures drop and recreate the test database and empty its tables.
The schema is built with the real Alembic migrations, so the tests also prove the migrations
work. Every test starts with empty tables.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from clinic_api.config import Settings, get_settings
from clinic_api.db import get_session, truncate_all_tables
from clinic_api.main import app

API_DIR = Path(__file__).resolve().parents[1] / "api"


LOCAL_TEST_DATABASE_URL = "postgresql+psycopg://clinic:clinic@localhost:5433/clinic_test"


def _test_database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL", LOCAL_TEST_DATABASE_URL)
    if not make_url(url).database.endswith("_test"):
        # Last line of defence: these fixtures destroy data.
        pytest.exit(f"Refusing to run tests against {make_url(url)!r}: name must end in _test")
    return url


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = make_url(_test_database_url())
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()

    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
    command.upgrade(cfg, "head")

    eng = create_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        truncate_all_tables(conn)
    yield sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def db(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as session:
        yield session


@pytest.fixture
def api_app(session_factory: sessionmaker[Session]) -> Iterator[FastAPI]:
    """The real tools API, wired to the test database."""

    def override() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override
    # Defaults only, not the developer's .env (which may set TOOLS_API_KEY or another timezone).
    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    yield app
    app.dependency_overrides.clear()


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app) as c:
        yield c
