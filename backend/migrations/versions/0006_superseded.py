"""a newer acknowledgment replaces an older one, line by line"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The supplier's text as a number, so that "01" and "1" are the same line.
    # NULL if it is not a line number: such a line replaces nothing.
    op.execute("""
        ALTER TABLE ack_lines ADD COLUMN po_line INTEGER GENERATED ALWAYS AS (
            CASE WHEN line_number ~ '^[0-9]{1,9}$' THEN line_number::integer END
        ) STORED
    """)
    # superseded: replaced before it was decided, so it never will be.
    op.execute("""
        ALTER TABLE replies
            DROP CONSTRAINT replies_status_check,
            ADD CONSTRAINT replies_status_check CHECK (
                status IN ('pending', 'done', 'failed', 'superseded'))
    """)


def downgrade() -> None:
    # Stops with an error, changing nothing, if superseded replies are stored.
    op.execute("""
        ALTER TABLE replies
            DROP CONSTRAINT replies_status_check,
            ADD CONSTRAINT replies_status_check CHECK (
                status IN ('pending', 'done', 'failed'))
    """)
    op.execute("ALTER TABLE ack_lines DROP COLUMN po_line")
