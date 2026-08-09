import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import OperationalError

from app.infrastructure.database.session import get_engine, get_session_factory
from app.infrastructure.database.session import SessionLocal
from app.infrastructure.database.models import IcdCode
from app.shared.config import get_settings


@pytest.fixture
def postgres_database_url() -> str:
    # Earlier unit tests temporarily override DATABASE_URL. Reload settings so
    # PostgreSQL integration tests always use the current environment/.env value.
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    url = os.getenv("TEST_DATABASE_URL") or get_settings().database_url
    if not url.startswith("postgresql"):
        pytest.skip("A PostgreSQL database is required for this integration test")

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", url)
    try:
        command.upgrade(config, "head")
    except OperationalError as error:
        pytest.skip(f"PostgreSQL schema migration is unavailable: {error}")
    # The workflow contract uses this deterministic code; production data is
    # loaded by scripts/import_icd10.py from the supplied workbook.
    with SessionLocal() as session:
        if session.get(IcdCode, "J00.000") is None:
            session.add(IcdCode(code="J00.000", disease_name="Acute nasopharyngitis", pinyin_name="acute nasopharyngitis", pinyin_code="AN", source_version="test"))
            session.commit()
    return url
