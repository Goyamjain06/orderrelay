import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import engine
from app.main import app

TEST_DB = engine.url.database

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
    yield
    engine.dispose()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
