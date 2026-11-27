import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from sqlalchemy import create_engine, make_url, text

from app.core.config import REPO_ROOT, Settings
from app.db.models import DEFAULT_USER_ID

# Also read from `.env`, so each worktree can wipe a test database of its own.
TEST_DATABASE_URL = (
    os.environ.get("TEST_DATABASE_URL")
    or dotenv_values(REPO_ROOT / ".env").get("TEST_DATABASE_URL")
    or "postgresql+psycopg://localhost/filinglens_test"
)


@pytest.fixture(scope="session")
def migrated_database() -> str:
    # The schema is dropped below, so refuse anything that is not a test database.
    assert (make_url(TEST_DATABASE_URL).database or "").endswith("_test")
    engine = create_engine(TEST_DATABASE_URL)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    engine.dispose()

    config = Config("alembic.ini")
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")
    return TEST_DATABASE_URL


@pytest.fixture
def settings(migrated_database: str, tmp_path: Path) -> Iterator[Settings]:
    yield Settings(_env_file=None, database_url=migrated_database, data_dir=tmp_path)
    engine = create_engine(migrated_database)
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE filings, ingestion_jobs, chunks, provider_usage, conversations, "
                "messages, evidence, traces, trace_steps, embedding_cache, "
                "answer_cache, model_cache CASCADE"
            )
        )
        connection.execute(text("DELETE FROM users WHERE id != :id"), {"id": DEFAULT_USER_ID})
        connection.execute(text("UPDATE users SET email = NULL, password_hash = NULL"))
    engine.dispose()
