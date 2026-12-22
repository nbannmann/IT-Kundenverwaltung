"""Engine- und Session-Factory."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import database_url
from app.db.base import Base

logger = logging.getLogger(__name__)

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # noqa: ANN001
    """Aktiviere Foreign Keys für SQLite-Verbindungen."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def get_engine() -> Engine:
    """Lazy-initialisierte SQLAlchemy-Engine."""
    global _engine, _SessionLocal
    if _engine is None:
        url = database_url()
        _engine = create_engine(
            url,
            echo=False,
            future=True,
            connect_args={"check_same_thread": False},
        )
        _SessionLocal = sessionmaker(
            bind=_engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
            future=True,
        )
        logger.info("Datenbank-Engine erstellt: %s", url)
    return _engine


def get_session() -> Session:
    """Neue Session (Aufrufer ist für close()/commit verantwortlich)."""
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal()


@contextmanager
def session_scope() -> Iterator[Session]:
    """Context-Manager mit Commit bei Erfolg und Rollback bei Fehler."""
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Datenbank-Transaktion fehlgeschlagen – Rollback")
        raise
    finally:
        session.close()


def init_db() -> None:
    """Importiert Modelle und legt Tabellen an (idempotent)."""
    # Modelle müssen vor create_all importiert sein
    import app.models  # noqa: F401

    from app.db.migrate import migrate_schema

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    migrate_schema(engine)
    logger.info("Datenbankschema initialisiert")
