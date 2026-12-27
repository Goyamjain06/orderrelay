"""1,000 made-up past replies, so that a dry run in the demo has something to
test on. The pages call them "synthetic history".

They come from the fake data generator with a fixed seed, are compared and
decided by the real code, and are already reviewed. Their IDs are negative:
new rows always get positive ones, so the two can never be mixed up.
"""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import Connection, text

from app.compare import compare
from app.decide import decide
from app.fake_data import generate

COUNT, SEED = 1000, 42
START = datetime(2025, 12, 1, 9, tzinfo=UTC)  # before the first generated delivery
END = START + timedelta(minutes=COUNT)
REVIEWER = "Synthetic reviewer"


def is_loaded(conn: Connection) -> bool:
    return conn.execute(text("SELECT count(*) FROM replies WHERE id < 0")).scalar_one() == COUNT


def load(conn: Connection) -> None:
    orders, replies, _ = generate(COUNT, SEED)
    by_id = {order["order_id"]: order for order in orders}
    rows = []
    for number, reply in enumerate(replies):
        order = by_id.get(reply["order_id"])
        differences = compare(order, reply) if order else None
        decision = decide(differences, [])  # no rule was active: a person decided
        details = {"order_found": order is not None}
        if differences:
            details |= differences.as_json()
        rows.append({
            **reply, "id": number - COUNT, "at": START + timedelta(minutes=number),
            "outcome": decision.outcome, "reason": decision.reason,
            "matched": json.dumps(decision.matched_rules), "differences": json.dumps(details),
            "action": "approve" if differences and differences.item_matches else "reject",
            "reviewer": REVIEWER,
        })
    conn.execute(text("""
        INSERT INTO orders (order_id, item, quantity, unit_price, delivery_date, created_at)
        VALUES (:order_id, :item, :quantity, :unit_price, :delivery_date, :at)
    """), [{**order, "at": START} for order in orders])
    for statement in (
        """INSERT INTO replies (id, message_id, order_id, item, quantity, unit_price,
                                delivery_date, status, received_at)
           OVERRIDING SYSTEM VALUE
           VALUES (:id, :message_id, :order_id, :item, :quantity, :unit_price,
                   :delivery_date, 'done', :at)""",
        """INSERT INTO decisions (id, reply_id, outcome, reason, decided_at)
           OVERRIDING SYSTEM VALUE VALUES (:id, :id, :outcome, :reason, :at)""",
        """INSERT INTO audit_log (id, decision_id, matched_rules, differences, created_at)
           OVERRIDING SYSTEM VALUE VALUES (:id, :id, :matched, :differences, :at)""",
        """INSERT INTO human_reviews (id, decision_id, action, reviewer, created_at)
           OVERRIDING SYSTEM VALUE VALUES (:id, :id, :action, :reviewer, :at)""",
    ):
        conn.execute(text(statement), rows)


def delete_everything_else(conn: Connection) -> None:
    """Much quicker than loading the history again."""
    for statement in (
        "DELETE FROM human_reviews WHERE id > 0", "DELETE FROM audit_log WHERE id > 0",
        "DELETE FROM decisions WHERE id > 0", "DELETE FROM ack_lines",
        "DELETE FROM ack_messages", "DELETE FROM replies WHERE id > 0",
        "DELETE FROM rule_versions", "DELETE FROM rules",
    ):
        conn.execute(text(statement))
    conn.execute(text("DELETE FROM orders WHERE created_at > :end"), {"end": END})
