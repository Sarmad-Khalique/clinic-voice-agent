"""Building the database URL: the password lives in DB_PASSWORD, never in DATABASE_URL."""

from clinic_api.config import Settings

SUPABASE = "postgresql://postgres.abc123@aws-0-us-east-1.pooler.supabase.com:5432/postgres"


def settings(**overrides) -> Settings:
    # _env_file=None: ignore the developer's real .env so the test sees only these values.
    return Settings(_env_file=None, **overrides)


def test_db_password_is_added_to_the_url():
    url = settings(database_url=SUPABASE, db_password="s3cret").sqlalchemy_url

    assert url.password == "s3cret"
    assert url.username == "postgres.abc123"
    assert url.host == "aws-0-us-east-1.pooler.supabase.com"


def test_plain_postgresql_urls_use_the_psycopg_driver():
    # Supabase hands out postgresql://; SQLAlchemy would otherwise look for psycopg2.
    url = settings(database_url=SUPABASE, db_password="s3cret").sqlalchemy_url

    assert url.drivername == "postgresql+psycopg"


def test_password_special_characters_survive():
    password = "p@ss:w/rd%#?"

    url = settings(database_url=SUPABASE, db_password=password).sqlalchemy_url

    assert url.password == password


def test_local_url_without_db_password_is_unchanged():
    url = settings().sqlalchemy_url

    assert url.render_as_string(hide_password=False) == (
        "postgresql+psycopg://clinic:clinic@localhost:5433/clinic"
    )


def test_password_stays_out_of_logs_and_reprs():
    config = settings(database_url=SUPABASE, db_password="s3cret")

    assert "s3cret" not in repr(config)
    assert "s3cret" not in repr(config.sqlalchemy_url)
