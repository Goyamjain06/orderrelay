"""orders and replies (replies is both the inbox and the queue)"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE orders (
            order_id      TEXT PRIMARY KEY,
            item          TEXT NOT NULL,
            quantity      INTEGER NOT NULL CHECK (quantity > 0),
            unit_price    NUMERIC(14,2) NOT NULL CHECK (unit_price > 0),
            delivery_date DATE NOT NULL,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # order_id has no foreign key on purpose: a reply for an unknown order
    # must be stored and sent to a human, not refused.
    op.execute("""
        CREATE TABLE replies (
            id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            message_id      TEXT NOT NULL UNIQUE,
            order_id        TEXT NOT NULL,
            item            TEXT NOT NULL,
            quantity        INTEGER NOT NULL CHECK (quantity >= 0),
            unit_price      NUMERIC(14,2) NOT NULL CHECK (unit_price >= 0),
            delivery_date   DATE NOT NULL,
            status          TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'done', 'failed')),
            attempts        SMALLINT NOT NULL DEFAULT 0
                            CHECK (attempts BETWEEN 0 AND 3),
            next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_error      TEXT,
            received_at     TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    # Small index holding only the rows the worker still has to pick up.
    op.execute("""
        CREATE INDEX replies_pending_idx ON replies (next_attempt_at, id)
        WHERE status = 'pending'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE replies")
    op.execute("DROP TABLE orders")
