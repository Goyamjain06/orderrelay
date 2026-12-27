"""purchase orders with lines, and XML acknowledgments"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # One PO line is one row in orders, so the engine sees nothing new.
    op.execute("""
        ALTER TABLE orders
            ADD COLUMN po_number     TEXT,
            ADD COLUMN line_number   INTEGER CHECK (line_number > 0),
            ADD COLUMN supplier_item TEXT,
            ADD COLUMN uom           TEXT,
            ADD CONSTRAINT po_line_is_complete CHECK (
                num_nonnulls(po_number, line_number, supplier_item, uom) IN (0, 4)
            ),
            ADD CONSTRAINT one_row_per_po_line UNIQUE (po_number, line_number)
    """)
    # A preset result is for lines the engine must not judge, such as a
    # backorder. Only those may lack values to compare.
    op.execute("""
        ALTER TABLE replies
            ADD COLUMN preset_outcome TEXT
                CHECK (preset_outcome IN ('reject', 'human_approval')),
            ADD COLUMN preset_reason TEXT,
            ALTER COLUMN item DROP NOT NULL,
            ALTER COLUMN quantity DROP NOT NULL,
            ALTER COLUMN unit_price DROP NOT NULL,
            ALTER COLUMN delivery_date DROP NOT NULL,
            ADD CONSTRAINT preset_is_complete CHECK (
                num_nonnulls(preset_outcome, preset_reason) IN (0, 2)
            ),
            ADD CONSTRAINT comparable_or_preset CHECK (
                preset_outcome IS NOT NULL
                OR num_nonnulls(item, quantity, unit_price, delivery_date) = 4
            )
    """)
    op.execute("""
        CREATE TABLE ack_messages (
            id                    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            message_id            TEXT NOT NULL UNIQUE,
            raw_xml               BYTEA NOT NULL,
            content_sha256        TEXT NOT NULL,
            po_number             TEXT NOT NULL,
            header_code           TEXT,
            header_reason         TEXT,
            supplier_order_number TEXT,
            received_at           TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX ack_messages_po_idx ON ack_messages (po_number)")
    # line_number is text: it is kept exactly as the supplier wrote it.
    op.execute("""
        CREATE TABLE ack_lines (
            id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            ack_message_id  BIGINT NOT NULL REFERENCES ack_messages,
            position        INTEGER NOT NULL,
            line_number     TEXT,
            acknowledgments JSONB NOT NULL,
            detail          TEXT,
            reply_id        BIGINT NOT NULL UNIQUE REFERENCES replies,
            UNIQUE (ack_message_id, position)
        )
    """)


def downgrade() -> None:
    # Stops with an error, changing nothing, if lines without values are stored.
    op.execute("""
        ALTER TABLE replies
            DROP CONSTRAINT comparable_or_preset,
            DROP CONSTRAINT preset_is_complete,
            DROP COLUMN preset_outcome,
            DROP COLUMN preset_reason,
            ALTER COLUMN item SET NOT NULL,
            ALTER COLUMN quantity SET NOT NULL,
            ALTER COLUMN unit_price SET NOT NULL,
            ALTER COLUMN delivery_date SET NOT NULL
    """)
    op.execute("DROP TABLE ack_lines")
    op.execute("DROP TABLE ack_messages")
    op.execute("""
        ALTER TABLE orders
            DROP CONSTRAINT one_row_per_po_line,
            DROP CONSTRAINT po_line_is_complete,
            DROP COLUMN po_number,
            DROP COLUMN line_number,
            DROP COLUMN supplier_item,
            DROP COLUMN uom
    """)
