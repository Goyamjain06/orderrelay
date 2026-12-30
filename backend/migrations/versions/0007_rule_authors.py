"""remember who wrote each rule version, and refuse approval by the same name"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # NULL means a version from before this migration: nobody wrote the name
    # down, so it is not made up here. The API refuses to approve or activate it.
    op.execute("ALTER TABLE rule_versions ADD COLUMN written_by TEXT")
    # The ready-made rule from migration 0003 was written by nobody in the company.
    op.execute("""
        UPDATE rule_versions v SET written_by = 'OrderRelay (built in)'
        FROM rules r
        WHERE r.id = v.rule_id AND r.name = 'Exact match' AND v.version = 1
          AND v.source_text = 'Accept a reply that matches the order exactly.'
          AND v.llm_provider IS NULL
    """)
    # The API compares more carefully. This is the last line of defence.
    op.execute("""
        ALTER TABLE rule_versions ADD CONSTRAINT approver_is_not_author CHECK (
            lower(btrim(approved_by)) <> lower(btrim(written_by))
        )
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE rule_versions
            DROP CONSTRAINT approver_is_not_author,
            DROP COLUMN written_by
    """)
