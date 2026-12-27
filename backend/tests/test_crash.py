import signal

from sqlalchemy import text

from app.db import engine
from app.fake_data import generate, load
from tests.helpers import (
    assert_each_reply_decided_once, count, query, wait_until,
)

BLOCKED_WORKER = """
    SELECT pid FROM pg_stat_activity
    WHERE datname = current_database() AND wait_event_type = 'Lock'
      AND query LIKE '%INSERT INTO audit_log%' AND pid <> pg_backend_pid()
"""


def send_through_api(client, replies):
    """Return only the message IDs that the API acknowledged."""
    acknowledged = []
    for reply in replies:
        body = {**reply, "unit_price": str(reply["unit_price"]),
                "delivery_date": str(reply["delivery_date"])}
        if client.post("/replies", json=body).status_code == 201:
            acknowledged.append(reply["message_id"])
    return acknowledged


def test_kill_9_loses_nothing_and_decides_nothing_twice(client, start_worker):
    orders, replies, _ = generate(300, seed=42)
    load(orders, replies[:1])  # all the orders; replies arrive through the API
    acknowledged = [replies[0]["message_id"]]

    worker = start_worker()
    acknowledged += send_through_api(client, replies[1:150])
    wait_until(lambda: count("replies", "status = 'done'") >= 50)

    # Freeze the worker inside a transaction: this lock lets it write the
    # decision but makes it wait at the audit row. Then kill it right there.
    with engine.connect() as blocker:
        blocker.execute(text("LOCK TABLE audit_log IN EXCLUSIVE MODE"))
        acknowledged += send_through_api(client, replies[150:])
        wait_until(lambda: query(BLOCKED_WORKER))
        pid = query(BLOCKED_WORKER)[0]["pid"]
        assert worker.kill_9() == -signal.SIGKILL
    wait_until(lambda: not query("SELECT 1 FROM pg_stat_activity WHERE pid = :p", p=pid))

    # Mid-run: some done, some waiting, and no half-finished work.
    done = count("replies", "status = 'done'")
    assert 50 <= done < 300
    assert count("replies", "status = 'pending'") == 300 - done
    assert count("decisions") == count("audit_log") == done

    start_worker()
    wait_until(lambda: count("replies", "status = 'pending'") == 0)

    assert len(acknowledged) == 300
    assert_each_reply_decided_once(acknowledged)
    assert count("replies", "attempts > 0") == 0
