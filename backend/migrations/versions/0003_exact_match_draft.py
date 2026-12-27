"""add the ready-made "exact match" rule as a draft"""

import json

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

NAME = "Exact match"
SOURCE_TEXT = "Accept a reply that matches the order exactly."
DEFINITION = {
    "clauses": [{
        "id": "accept_exact_match",
        "outcome": "auto_accept",
        "conditions": [
            {"field": "days_late", "operator": "eq", "value": 0},
            {"field": "price_increase_percent", "operator": "eq", "value": "0"},
            {"field": "units_short", "operator": "eq", "value": 0},
            {"field": "item_matches", "operator": "eq", "value": True},
        ],
    }]
}


def upgrade() -> None:
    # Only a draft: it needs a dry run and an approval like any other rule.
    op.get_bind().execute(
        sa.text("""
            WITH rule AS (INSERT INTO rules (name) VALUES (:name) RETURNING id)
            INSERT INTO rule_versions (rule_id, version, source_text, definition)
            SELECT id, 1, :source_text, :definition FROM rule
        """),
        {"name": NAME, "source_text": SOURCE_TEXT, "definition": json.dumps(DEFINITION)},
    )


def downgrade() -> None:
    # Remove it only if it is still the untouched draft.
    op.get_bind().execute(
        sa.text("""
            DELETE FROM rule_versions v USING rules r
            WHERE v.rule_id = r.id AND r.name = :name AND v.version = 1
              AND v.status = 'draft' AND v.source_text = :source_text
        """),
        {"name": NAME, "source_text": SOURCE_TEXT},
    )
    op.get_bind().execute(
        sa.text("""
            DELETE FROM rules r WHERE r.name = :name
              AND NOT EXISTS (SELECT 1 FROM rule_versions v WHERE v.rule_id = r.id)
        """),
        {"name": NAME},
    )
