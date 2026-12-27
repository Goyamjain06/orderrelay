"""The database itself must refuse bad data, whatever the Python code does."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

REPLY = """
    INSERT INTO replies (message_id, order_id, item, quantity, unit_price, delivery_date)
    VALUES (:message_id, 'ORD-UNKNOWN', 'laptop', 80, 50500.00, '2026-01-04')
    RETURNING id
"""


def add_reply(conn, message_id="MSG-1"):
    return conn.execute(text(REPLY), {"message_id": message_id}).scalar_one()


def test_message_id_is_unique(conn):
    add_reply(conn)
    with pytest.raises(IntegrityError, match="replies_message_id_key"):
        add_reply(conn)


def test_reply_for_unknown_order_is_stored_as_pending(conn):
    reply_id = add_reply(conn)
    row = conn.execute(
        text("SELECT status, attempts FROM replies WHERE id = :id"), {"id": reply_id}
    ).one()
    assert tuple(row) == ("pending", 0)


def test_attempts_cannot_exceed_three(conn):
    add_reply(conn)
    with pytest.raises(IntegrityError, match="attempts"):
        conn.execute(text("UPDATE replies SET attempts = 4"))
