"""Rules, worker and audit log together, on real Postgres."""

from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text

import app.worker as worker
from app.db import engine
from app.fake_data import generate, load
from tests.helpers import (
    assert_each_reply_decided_once, count, query, wait_until,
)
from tests.rule_examples import EXAMPLE, rule
from tests.test_worker import ORDER

EXACT = {**ORDER, "message_id": "MSG-1"}
LATE_3 = {**EXACT, "delivery_date": ORDER["delivery_date"] + timedelta(days=3)}


def process(*replies):
    load([ORDER], list(replies))
    while worker.process_next():
        pass
    return [dict(row) for row in query("""
        SELECT d.outcome, d.reason, a.rule_id, a.rule_version, a.matched_rules,
               a.differences, a.created_at IS NOT NULL AS has_time
        FROM replies r JOIN decisions d ON d.reply_id = r.id
        JOIN audit_log a ON a.decision_id = d.id ORDER BY r.id
    """)]


def test_audit_of_an_auto_accept(activate_rule):
    rule_id = activate_rule(EXAMPLE)
    assert process(LATE_3) == [{
        "outcome": "auto_accept", "reason": "rule_matched",
        "rule_id": rule_id, "rule_version": 1,
        "matched_rules": [{
            "rule_id": rule_id, "rule_version": 1,
            "clause_id": "accept_short_delay_same_price",
            "outcome": "auto_accept", "uncovered_fields": [],
        }],
        "differences": {
            "order_found": True, "item_matches": True,
            "quantity_change": 0, "quantity_change_percent": "0",
            "unit_price_change": "0.00", "price_change_percent": "0",
            "delay_days": 3,
        },
        "has_time": True,
    }]


def test_audit_of_a_reject(activate_rule):
    rule_id = activate_rule(rule("reject", ("units_short", "gte", 50)))
    [row] = process({**EXACT, "quantity": 40})
    assert (row["outcome"], row["reason"]) == ("reject", "rule_matched")
    assert (row["rule_id"], row["rule_version"]) == (rule_id, 1)
    assert row["matched_rules"] == [{
        "rule_id": rule_id, "rule_version": 1, "clause_id": "only", "outcome": "reject",
    }]
    assert row["differences"]["quantity_change"] == -60


def test_audit_of_an_approval_asked_for_by_a_rule(activate_rule):
    rule_id = activate_rule(EXAMPLE)
    [row] = process({**EXACT, "unit_price": Decimal("52500.01")})
    assert (row["outcome"], row["reason"]) == ("human_approval", "rule_matched")
    assert (row["rule_id"], row["rule_version"]) == (rule_id, 1)
    assert row["matched_rules"][0]["clause_id"] == "approval_above_5_percent"
    assert row["differences"]["price_change_percent"] == "5.00002"


def test_audit_when_no_rule_decided(activate_rule):
    accept = activate_rule(EXAMPLE)
    reject = activate_rule(rule("reject", ("days_late", "eq", 3)))
    rows = process(
        LATE_3,
        {**LATE_3, "message_id": "MSG-2", "quantity": 80,
         "delivery_date": ORDER["delivery_date"] + timedelta(days=2)},
        {**EXACT, "message_id": "MSG-3", "order_id": "NOPE"},
        {**EXACT, "message_id": "MSG-4", "item": "monitor"},
        {**EXACT, "message_id": "MSG-5",
         "delivery_date": ORDER["delivery_date"] - timedelta(days=1)},
    )
    assert [r["reason"] for r in rows] == [
        "rules_disagree", "fields_not_covered", "unknown_order",
        "item_mismatch", "no_matching_rule",
    ]
    for row in rows:
        assert row["outcome"] == "human_approval"
        assert (row["rule_id"], row["rule_version"]) == (None, None)
    assert [m["rule_id"] for m in rows[0]["matched_rules"]] == [accept, reject]
    assert rows[1]["matched_rules"][0]["uncovered_fields"] == ["quantity"]
    assert [r["matched_rules"] for r in rows[2:]] == [[], [], []]


def test_new_rule_version_affects_only_later_replies(activate_rule):
    rule_id = activate_rule(EXAMPLE)
    process(LATE_3)
    activate_rule(rule("reject", ("days_late", "gte", 3)), rule_id=rule_id)

    rows = process({**LATE_3, "message_id": "MSG-2"})

    assert [(r["outcome"], r["rule_id"], r["rule_version"]) for r in rows] == [
        ("auto_accept", rule_id, 1), ("reject", rule_id, 2),
    ]


def test_version_change_in_the_middle_of_a_decision(activate_rule, monkeypatch):
    """The audit row names the version that was used, not the newest one."""
    rule_id = activate_rule(EXAMPLE)
    real = worker.decide

    def decide_while_the_rule_changes(differences, rules):
        activate_rule(rule("reject", ("days_late", "gte", 3)), rule_id=rule_id)
        return real(differences, rules)

    monkeypatch.setattr(worker, "decide", decide_while_the_rule_changes)
    [row] = process(LATE_3)
    assert (row["outcome"], row["rule_version"]) == ("auto_accept", 1)
    assert row["matched_rules"][0]["rule_version"] == 1


def test_only_active_versions_are_used(activate_rule):
    activate_rule(EXAMPLE)
    with engine.begin() as conn:
        conn.execute(text("UPDATE rule_versions SET status = 'approved'"))
    [row] = process(LATE_3)
    assert row["reason"] == "no_matching_rule"


def test_a_broken_active_rule_never_decides_anything(activate_rule):
    activate_rule({"clauses": []})
    process(LATE_3)
    assert count("decisions") == 0
    assert "ValidationError" in query("SELECT last_error FROM replies")[0]["last_error"]


def test_two_workers_with_rules(activate_rule, start_worker):
    activate_rule(EXAMPLE)
    start_worker(), start_worker()
    orders, replies, _ = generate(300, seed=7)
    load(orders, replies)
    wait_until(lambda: count("replies", "status = 'pending'") == 0)

    assert_each_reply_decided_once([r["message_id"] for r in replies])
    assert count("decisions", "outcome = 'auto_accept'") > 0
