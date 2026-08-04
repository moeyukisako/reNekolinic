from collections.abc import Generator

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.shared.config import get_settings

@lru_cache
def get_engine():
    """Create the engine only when a request or health check needs it."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def get_session_factory():
    return sessionmaker(bind=get_engine(), class_=Session, autoflush=False, expire_on_commit=False)


class _SessionFactoryProxy:
    def __call__(self):
        return get_session_factory()()


SessionLocal = _SessionFactoryProxy()


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session