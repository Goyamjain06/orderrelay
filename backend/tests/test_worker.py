from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from app.db import engine
from app.fake_data import generate, load
from app.worker import _claim, process_next
from tests.helpers import (
    assert_each_reply_decided_once, count, query, wait_until,
)

ORDER = {
    "order_id": "ORD-1", "item": "laptop", "quantity": 100,
    "unit_price": Decimal("50000.00"), "delivery_date": date(2026, 1, 1),
}
REPLY = {
    **ORDER, "message_id": "MSG-1", "quantity": 80,
    "unit_price": Decimal("50500.00"), "delivery_date": date(2026, 1, 4),
}


def test_reply_gets_a_decision_and_an_audit_row():
    load([ORDER], [REPLY])

    assert process_next() is True

    assert_each_reply_decided_once(["MSG-1"])
    decision = query("SELECT outcome, reason FROM decisions")[0]
    assert dict(decision) == {
        "outcome": "human_approval", "reason": "no_matching_rule",
    }
    audit = query("SELECT * FROM audit_log")[0]
    assert (audit["rule_id"], audit["rule_version"]) == (None, None)
    assert audit["matched_rules"] == []
    assert audit["differences"] == {
        "order_found": True,
        "item_matches": True,
        "quantity_change": -20,
        "quantity_change_percent": "-20",
        "unit_price_change": "500.00",
        "price_change_percent": "1",
        "delay_days": 3,
    }


def test_unknown_order_goes_to_a_human():
    load([ORDER], [{**REPLY, "order_id": "NOPE"}])
    process_next()
    assert query("SELECT outcome FROM decisions")[0]["outcome"] == "human_approval"
    assert query("SELECT differences FROM audit_log")[0]["differences"] == {
        "order_found": False
    }


def test_nothing_waiting():
    assert process_next() is False


def test_a_reply_claimed_by_one_worker_is_skipped_by_another():
    load([ORDER], [REPLY, {**REPLY, "message_id": "MSG-2"}])
    with engine.connect() as first, engine.connect() as second, engine.connect() as third:
        assert _claim(first)["message_id"] == "MSG-1"
        assert _claim(second)["message_id"] == "MSG-2"  # skipped, did not wait
        assert _claim(third) is None
        # These locks outlive the transaction, so give them back to the pool clean.
        for conn in (first, second):
            conn.execute(text("SELECT pg_advisory_unlock_all()"))


def test_a_claimed_reply_is_row_locked():
    load([ORDER], [REPLY])
    with engine.connect() as worker, engine.connect() as other:
        _claim(worker)
        with pytest.raises(OperationalError, match="could not obtain lock"):
            other.execute(text("SELECT 1 FROM replies FOR UPDATE NOWAIT"))
        worker.execute(text("SELECT pg_advisory_unlock_all()"))


def test_two_workers_never_decide_the_same_reply(start_worker):
    first, second = start_worker(), start_worker()
    orders, replies, _ = generate(500, seed=42)
    load(orders, replies)

    wait_until(lambda: count("replies", "status = 'pending'") == 0)
    assert (first.stop(), second.stop()) == (0, 0)

    assert_each_reply_decided_once([r["message_id"] for r in replies])
    # Both really took part, and nobody even attempted a reply twice.
    assert first.decided() and second.decided()
    assert len(first.decided()) + len(second.decided()) == 500
    assert set(first.decided()).isdisjoint(second.decided())
    for log in (first.log(), second.log()):
        assert "worker error" not in log
        assert "failed for" not in log
