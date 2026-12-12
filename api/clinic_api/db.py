from collections.abc import Iterator

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from clinic_api.config import get_settings
from clinic_api.models import Base

engine = create_engine(get_settings().sqlalchemy_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """One session per request. Services decide when to commit; anything uncommitted
    is rolled back when the session closes."""
    with SessionLocal() as session:
        yield session


def truncate_all_tables(connection: Connection) -> None:
    """Empty every table and reset ids. Development and test use only."""
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
