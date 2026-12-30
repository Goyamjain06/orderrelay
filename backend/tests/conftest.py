import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import engine
from app.fake_data import generate, load
from app.llm import get_provider
from app.main import app
from tests.fake_llm import FakeLLM, rule_answer
from tests.helpers import WorkerProcess, query
from tests.rule_examples import ENGLISH, EXAMPLE, NEW_RULE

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


@pytest.fixture
def activate_rule():
    """Activate a rule and return its ID. Give rule_id to add a new version.

    Day 4 builds the real approval flow. Until then this fills in the approval
    and dry run columns that the database insists on.
    """

    def activate(definition, rule_id=None):
        with engine.begin() as conn:
            if rule_id is None:
                rule_id = conn.execute(text(
                    "INSERT INTO rules (name) VALUES ('test rule') RETURNING id"
                )).scalar_one()
            conn.execute(text(
                "UPDATE rule_versions SET status = 'retired' "
                "WHERE rule_id = :id AND status = 'active'"
            ), {"id": rule_id})
            conn.execute(text("""
                INSERT INTO rule_versions (rule_id, version, source_text, definition,
                                           status, written_by, approved_by, approved_at,
                                           dry_run_at)
                SELECT :id, coalesce(max(version), 0) + 1, 'test', :definition,
                       'active', 'Test Author', 'Test Manager', now(), now()
                FROM rule_versions WHERE rule_id = :id
            """), {"id": rule_id, "definition": json.dumps(definition)})
        return rule_id

    return activate


@pytest.fixture
def llm():
    """Whatever is put in llm.answers is what "the model" says next."""
    fake = FakeLLM()
    app.dependency_overrides[get_provider] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def replies():
    orders, replies, _ = generate(300, seed=42)
    load(orders, replies)
    return replies


@pytest.fixture
def flow(client, llm):
    """Short calls for the steps of the flow."""

    class Flow:
        def create(self, definition=EXAMPLE, rule_id=None):
            llm.answers.append(rule_answer(definition))
            path = f"/rules/{rule_id}/versions" if rule_id else "/rules"
            body = {"text": ENGLISH, "written_by": "Author"} if rule_id else NEW_RULE
            response = client.post(path, json=body)
            assert response.status_code == 201, response.text
            return response.json()["rule_id"], response.json()["version"]

        def dry_run(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/dry-run")

        def approve(self, key, name="Manager"):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/approve",
                               json={"approved_by": name})

        def activate(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/activate")

        def deactivate(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/deactivate",
                               json={"deactivated_by": "Manager", "reason": "Too strict"})

        def all_steps(self, key):
            steps = [self.dry_run(key), self.approve(key), self.activate(key)]
            assert [s.status_code for s in steps] == [200] * 3, [s.text for s in steps]
            return steps[0].json()

        def status(self, key):
            return query("SELECT status FROM rule_versions "
                         "WHERE rule_id = :r AND version = :v", r=key[0], v=key[1])[0]["status"]

    return Flow()
