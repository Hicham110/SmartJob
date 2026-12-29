"""Gestion du moteur SQLAlchemy et des sessions."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from smartjob_config import get_settings

from .models import Base

_engine: Engine | None = None
_SessionFactory: sessionmaker | None = None


def _enable_sqlite_foreign_keys(connection, _record) -> None:
    connection.execute("PRAGMA foreign_keys = ON").close()


def get_engine(url: str | None = None) -> Engine:
    global _engine, _SessionFactory
    if _engine is None or (url is not None and str(_engine.url) != url):
        db_url = url or get_settings().database_url
        kwargs = {"pool_pre_ping": True, "future": True}
        if db_url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
        _engine = create_engine(db_url, **kwargs)
        if _engine.dialect.name == "sqlite":
            event.listen(_engine, "connect", _enable_sqlite_foreign_keys)
        _SessionFactory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
    return _engine


def configure(url: str) -> Engine:
    """Reconfigure la connexion (utilisé par les tests)."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None
    return get_engine(url)


def init_db(drop: bool = False) -> None:
    engine = get_engine()
    if drop:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def new_session() -> Session:
    get_engine()
    assert _SessionFactory is not None
    return _SessionFactory()


@contextmanager
def session_scope() -> Iterator[Session]:
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """Dépendance FastAPI."""
    session = new_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
