from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.connections import build_db_engine


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    if not settings.normalized_database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    return build_db_engine(
        settings.normalized_database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a synchronous SQLAlchemy 2 session."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
