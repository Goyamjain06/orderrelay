from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import engine
from app.main import app
from tests.helpers import WorkerProcess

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


@pytest.fixture
def start_worker(tmp_path):
    """Start real worker processes; any still running are killed afterwards."""
    workers = []

    def start():
        workers.append(WorkerProcess(tmp_path / f"worker-{len(workers)}.log"))
        return workers[-1]

    yield start
    for worker in workers:
        if worker.process.poll() is None:
            worker.kill_9()
