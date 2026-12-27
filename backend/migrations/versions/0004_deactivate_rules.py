"""remember who switched a rule off, when and why"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # All three are set together, and only on a version that is no longer active.
    op.execute("""
        ALTER TABLE rule_versions
            ADD COLUMN deactivated_by TEXT,
            ADD COLUMN deactivated_at TIMESTAMPTZ,
            ADD COLUMN deactivation_reason TEXT,
            ADD CONSTRAINT deactivation_is_complete CHECK (
                num_nonnulls(deactivated_by, deactivated_at, deactivation_reason) = 0
                OR (num_nonnulls(deactivated_by, deactivated_at, deactivation_reason) = 3
                    AND status = 'retired')
            )
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE rule_versions
            DROP CONSTRAINT deactivation_is_complete,
            DROP COLUMN deactivated_by,
            DROP COLUMN deactivated_at,
            DROP COLUMN deactivation_reason
    """)
