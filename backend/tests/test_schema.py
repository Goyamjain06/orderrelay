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


def add_rule(conn):
    return conn.execute(
        text("INSERT INTO rules (name) VALUES ('test rule') RETURNING id")
    ).scalar_one()


def add_version(conn, rule_id, version, status="draft", approved=False, dry_run=False):
    conn.execute(
        text("""
            INSERT INTO rule_versions (rule_id, version, source_text, definition,
                                       status, approved_by, approved_at, dry_run_at)
            VALUES (:rule_id, :version, 'text', '{}', :status,
                    CASE WHEN :approved THEN 'Manager' END,
                    CASE WHEN :approved THEN now() END,
                    CASE WHEN :dry_run THEN now() END)
        """),
        {"rule_id": rule_id, "version": version, "status": status,
         "approved": approved, "dry_run": dry_run},
    )


def add_decision(conn, reply_id):
    return conn.execute(
        text("""
            INSERT INTO decisions (reply_id, outcome, reason)
            VALUES (:reply_id, 'human_approval', 'no_matching_rule') RETURNING id
        """),
        {"reply_id": reply_id},
    ).scalar_one()


@pytest.mark.parametrize(
    "approved, dry_run", [(False, False), (True, False), (False, True)]
)
def test_rule_cannot_be_active_without_approval_and_dry_run(conn, approved, dry_run):
    rule_id = add_rule(conn)
    with pytest.raises(IntegrityError, match="active_needs_approval_and_dry_run"):
        add_version(conn, rule_id, 1, "active", approved, dry_run)


def test_only_one_active_version_per_rule(conn):
    rule_id = add_rule(conn)
    add_version(conn, rule_id, 1, "active", approved=True, dry_run=True)
    add_version(conn, rule_id, 2, "draft")
    with pytest.raises(IntegrityError, match="one_active_version_per_rule"):
        add_version(conn, rule_id, 3, "active", approved=True, dry_run=True)


def test_reply_cannot_be_decided_twice(conn):
    reply_id = add_reply(conn)
    add_decision(conn, reply_id)
    with pytest.raises(IntegrityError, match="decisions_reply_id_key"):
        add_decision(conn, reply_id)


@pytest.mark.parametrize("rule_id, version", [(1, None), (None, 1), (999, 1)])
def test_audit_row_needs_a_real_rule_and_version(conn, rule_id, version):
    decision_id = add_decision(conn, add_reply(conn))
    with pytest.raises(IntegrityError, match="audit_rule_version_exists"):
        conn.execute(
            text("""
                INSERT INTO audit_log (decision_id, rule_id, rule_version,
                                       matched_rules, differences)
                VALUES (:decision_id, :rule_id, :version, '[]', '{}')
            """),
            {"decision_id": decision_id, "rule_id": rule_id, "version": version},
        )


def test_decision_can_be_reviewed_only_once(conn):
    decision_id = add_decision(conn, add_reply(conn))
    review = text("""
        INSERT INTO human_reviews (decision_id, action, reviewer)
        VALUES (:decision_id, 'approve', 'Manager')
    """)
    conn.execute(review, {"decision_id": decision_id})
    with pytest.raises(IntegrityError, match="human_reviews_decision_id_key"):
        conn.execute(review, {"decision_id": decision_id})
