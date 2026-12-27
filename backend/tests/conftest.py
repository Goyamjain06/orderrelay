from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import engine
from app.main import app

TEST_DB = engine.url.database
ALEMBIC = Config(Path(__file__).parent.parent / "alembic.ini")

# Tests wipe tables, so refuse to run against anything but a test database.
if not TEST_DB.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests on database {TEST_DB!r}")


@pytest.fixture(scope="session", autouse=True)
def database():
    """Start every test run with a fresh, empty test database."""
    admin = create_engine(
        engine.url.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    admin.dispose()
    command.upgrade(ALEMBIC, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def empty_tables():
    """Each test starts with empty tables and leaves the schema alone."""
    with engine.begin() as conn:
        tables = conn.execute(text(
            "SELECT string_agg(quote_ident(tablename), ', ') FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
        )).scalar_one()
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def conn():
    """A connection whose changes are rolled back after the test."""
    with engine.connect() as connection:
        yield connection


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
