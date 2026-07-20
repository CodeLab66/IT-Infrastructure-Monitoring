"""SQLAlchemy engine, session, transaction, and readiness helpers."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import time
from typing import Iterator

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from infra_monitor.config import SecretValue


@dataclass(frozen=True, slots=True)
class DatabaseHealth:
    available: bool
    latency_ms: int
    error: str | None = None


def create_database_engine(database_url: str | SecretValue, *, echo: bool = False) -> Engine:
    """Create a conservative PostgreSQL connection pool without connecting eagerly."""

    url = database_url.reveal() if isinstance(database_url, SecretValue) else database_url
    if not url.startswith(("postgresql://", "postgresql+psycopg://")):
        raise ValueError("database URL must use PostgreSQL/Psycopg")
    return create_engine(
        url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=2,
        connect_args={"connect_timeout": 5},
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create sessions that retain loaded values after commit."""

    return sessionmaker(bind=engine, expire_on_commit=False)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Commit successful work, roll back failures, and always close the session."""

    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database(engine: Engine) -> DatabaseHealth:
    """Run a bounded lightweight query and return safe readiness detail."""

    started = time.perf_counter()
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return DatabaseHealth(True, max(0, int((time.perf_counter() - started) * 1000)))
    except Exception as exc:
        return DatabaseHealth(
            False,
            max(0, int((time.perf_counter() - started) * 1000)),
            f"{type(exc).__name__}: database connection failed",
        )
