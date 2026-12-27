from alembic import command
from sqlalchemy import inspect

from app.db import engine
from tests.conftest import ALEMBIC


def test_migrations_can_be_undone_and_reapplied():
    command.downgrade(ALEMBIC, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]

    command.upgrade(ALEMBIC, "head")
    assert set(inspect(engine).get_table_names()) == {
        "alembic_version", "orders", "replies", "rules", "rule_versions",
        "decisions", "audit_log", "human_reviews", "ack_messages", "ack_lines",
    }
