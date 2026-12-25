from __future__ import annotations

from collections.abc import Generator
from typing import Optional

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


_engine: Optional[Engine] = None
SessionLocal = sessionmaker(autoflush=False, autocommit=False, expire_on_commit=False)


def _configure_sqlite(dbapi_connection, _connection_record) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


def _run_schema_migrations(engine: Engine) -> None:
    inspector = inspect(engine)
    if "users" in inspector.get_table_names():
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        if "token_version" not in user_cols:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0"))


def init_db(db_url: Optional[str] = None) -> Engine:
    global _engine
    import app.models  # noqa: F401
    from app.services.glossary_matcher import invalidate_glossary_cache

    url = db_url or get_settings().db_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", _configure_sqlite)

    Base.metadata.create_all(bind=engine)
    _run_schema_migrations(engine)
    SessionLocal.configure(bind=engine)
    _engine = engine
    invalidate_glossary_cache()
    return engine


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        return init_db()
    return _engine


def get_db() -> Generator[Session, None, None]:
    if _engine is None:
        init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
