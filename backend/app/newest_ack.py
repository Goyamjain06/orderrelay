"""The newest received acknowledgment for a PO line is the current one.

"Newest" is the order of receipt, never a date inside the message. Older ones
keep their decisions and reviews, but can no longer be approved.
"""

from sqlalchemy import Connection, text

# For queries with ack_lines AS l and ack_messages AS m: the message that is
# current instead of this one, or NULL.
REPLACED_BY = """(
    SELECT newer.message_id
    FROM ack_messages newer JOIN ack_lines nl ON nl.ack_message_id = newer.id
    WHERE newer.po_number = m.po_number AND nl.po_line = l.po_line AND newer.id > m.id
    ORDER BY newer.id DESC LIMIT 1
)"""


def lock_po(conn: Connection, po_number: str) -> None:
    """One new message or review per PO at a time, until the transaction ends.

    So a review either sees the new message or was saved before it arrived.
    It also makes message IDs grow in the order of receipt within a PO.
    """
    conn.execute(text("SELECT pg_advisory_xact_lock(1, hashtext(:po))"), {"po": po_number})


def supersede_undecided(conn: Connection, ack_id: int) -> None:
    """Older answers for these lines that wait or failed are not decided any more.

    If a worker is deciding one right now, this waits for it. That reply is then
    'done' and is left alone.
    """
    conn.execute(
        text("""
            UPDATE replies SET status = 'superseded'
            WHERE status IN ('pending', 'failed') AND id IN (
                SELECT old.reply_id
                FROM ack_messages m
                JOIN ack_lines new ON new.ack_message_id = m.id
                JOIN ack_messages om ON om.po_number = m.po_number AND om.id < m.id
                JOIN ack_lines old ON old.ack_message_id = om.id
                                  AND old.po_line = new.po_line
                WHERE m.id = :ack_id
            )
        """),
        {"ack_id": ack_id},
    )


def is_superseded(row) -> bool:
    """Replaced before anyone settled it. A settled one keeps its result."""
    settled = row["outcome"] in ("auto_accept", "reject") or row["action"] is not None
    return row["replaced_by"] is not None and not settled
