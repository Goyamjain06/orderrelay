from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

import app.worker as worker
from app.db import engine
from app.fake_data import load
from tests.helpers import assert_each_reply_decided_once, count, query
from tests.test_worker import ORDER, REPLY


@pytest.fixture
def bad_messages(monkeypatch):
    """Replies whose message_id is in this set fail; returns (set, attempts seen)."""
    bad, tried = set(), []
    real = worker._decide_and_save

    def sometimes_fail(conn, reply):
        tried.append(reply["message_id"])
        decision = real(conn, reply)  # writes everything, then fails
        if reply["message_id"] in bad:
            raise RuntimeError("broken\x00 reply")
        return decision

    monkeypatch.setattr(worker, "_decide_and_save", sometimes_fail)
    return bad, tried


def skip_backoff():
    """Pretend the waiting time has passed."""
    with engine.begin() as conn:
        conn.execute(text(
            "UPDATE replies SET next_attempt_at = now() WHERE status = 'pending'"
        ))


def reply_row(message_id="MSG-1"):
    return query("""
        SELECT status, attempts, last_error,
               extract(epoch FROM next_attempt_at - now()) AS wait
        FROM replies WHERE message_id = :id
    """, id=message_id)[0]


def test_failure_undoes_the_work_but_keeps_the_attempt(bad_messages):
    bad_messages[0].add("MSG-1")
    load([ORDER], [REPLY])

    worker.process_next()

    row = reply_row()
    assert (row["status"], row["attempts"]) == ("pending", 1)
    assert row["last_error"] == "RuntimeError: broken reply"
    assert count("decisions") == count("audit_log") == 0


def test_stops_at_exactly_three_attempts_with_growing_waits(bad_messages):
    bad, tried = bad_messages
    bad.add("MSG-1")
    load([ORDER], [REPLY])

    waits = []
    for attempt in (1, 2):
        worker.process_next()
        assert (reply_row()["status"], reply_row()["attempts"]) == ("pending", attempt)
        waits.append(float(reply_row()["wait"]))
        assert worker.process_next() is False  # must wait for the backoff
        skip_backoff()
    worker.process_next()

    assert 4 < waits[0] <= 5
    assert 29 < waits[1] <= 30
    assert (reply_row()["status"], reply_row()["attempts"]) == ("failed", 3)
    skip_backoff()
    assert worker.process_next() is False
    assert tried == ["MSG-1"] * 3


def test_one_bad_reply_does_not_block_the_others(bad_messages):
    bad_messages[0].add("MSG-1")  # the oldest, so it is always first in line
    good = [f"MSG-{n}" for n in range(2, 12)]
    load([ORDER], [REPLY] + [{**REPLY, "message_id": m} for m in good])

    while worker.process_next():
        pass

    assert reply_row()["attempts"] == 1
    assert count("replies", "status = 'done'") == len(good)
    assert count("decisions") == len(good)


def test_reply_can_succeed_on_a_later_attempt(bad_messages):
    bad, _ = bad_messages
    bad.add("MSG-1")
    load([ORDER], [REPLY])
    worker.process_next()

    bad.clear()
    skip_backoff()
    worker.process_next()

    assert_each_reply_decided_once(["MSG-1"])
    assert reply_row()["last_error"] is None


def test_no_worker_slips_in_before_a_failure_is_saved(bad_messages, monkeypatch):
    """The work has rolled back, but the attempt is not counted yet."""
    bad, tried = bad_messages
    bad.add("MSG-1")
    load([ORDER], [REPLY])
    real_save = worker._save_failure

    def save_with_a_rival(conn, reply, error):
        with ThreadPoolExecutor(1) as pool:  # a second worker, own connection
            pool.submit(worker.process_next).result(timeout=10)
        real_save(conn, reply, error)

    monkeypatch.setattr(worker, "_save_failure", save_with_a_rival)
    worker.process_next()

    assert tried == ["MSG-1"]
    assert reply_row()["attempts"] == 1


def test_a_worker_stuck_while_saving_a_failure_does_not_block_the_queue():
    load([ORDER], [REPLY, {**REPLY, "message_id": "MSG-2"}])
    with engine.connect() as stuck:  # a frozen worker still holding MSG-1
        stuck.execute(text(
            "SELECT pg_advisory_lock(id) FROM replies WHERE message_id = 'MSG-1'"
        ))
        assert worker.process_next() is True
        assert worker.process_next() is False
        stuck.execute(text("SELECT pg_advisory_unlock_all()"))
    assert reply_row("MSG-2")["status"] == "done"
    assert reply_row("MSG-1")["status"] == "pending"

    worker.process_next()  # released, so it is picked up normally
    assert_each_reply_decided_once(["MSG-1", "MSG-2"])


def test_error_after_a_successful_commit_does_not_reopen_the_reply(monkeypatch):
    """Like a connection that breaks just after Postgres has committed."""
    load([ORDER], [REPLY])

    def fail(*_):
        raise ConnectionError("lost the answer to COMMIT")

    monkeypatch.setattr(worker.log, "info", fail)
    worker.process_next()

    assert_each_reply_decided_once(["MSG-1"])
    assert reply_row()["attempts"] == 0


def test_no_lock_is_left_behind(bad_messages):
    bad_messages[0].add("MSG-1")
    load([ORDER], [REPLY, {**REPLY, "message_id": "MSG-2"}])
    while worker.process_next():
        pass
    in_this_db = "(SELECT oid FROM pg_database WHERE datname = current_database())"
    assert count("pg_locks", f"locktype = 'advisory' AND database = {in_this_db}") == 0
