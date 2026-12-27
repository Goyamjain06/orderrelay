"""Takes pending replies from Postgres and decides them, one at a time.

    python -m app.worker

Run as many copies as you like: they never share a reply.
"""

import json
import logging
import signal
import threading

from sqlalchemy import Connection, text

from app.compare import compare
from app.db import engine
from app.decide import Decision, decide

IDLE_SECONDS = 0.5  # wait this long when there is nothing to do

log = logging.getLogger("worker")


def process_next() -> bool:
    """Decide one reply. Returns False when none is waiting.

    Everything happens in one transaction. If the process dies anywhere in
    here, Postgres undoes it all and the reply is simply pending again.
    """
    with engine.begin() as conn:
        reply = _claim(conn)
        if reply is None:
            return False
        decision = _decide_and_save(conn, reply)
    log.info("decided %s: %s", reply["message_id"], decision.outcome)
    return True


def _claim(conn: Connection):
    """Lock the next waiting reply, skipping any that another worker holds."""
    return conn.execute(text("""
        SELECT * FROM replies
        WHERE status = 'pending' AND next_attempt_at <= now()
        ORDER BY next_attempt_at, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    """)).mappings().first()


def _decide_and_save(conn: Connection, reply) -> Decision:
    order = conn.execute(
        text("SELECT * FROM orders WHERE order_id = :order_id"),
        {"order_id": reply["order_id"]},
    ).mappings().first()
    differences = compare(order, reply) if order else None
    decision = decide(differences)

    decision_id = conn.execute(
        text("""
            INSERT INTO decisions (reply_id, outcome, reason)
            VALUES (:reply_id, :outcome, :reason) RETURNING id
        """),
        {"reply_id": reply["id"], "outcome": decision.outcome,
         "reason": decision.reason},
    ).scalar_one()
    details = {"order_found": order is not None}
    if differences:
        details |= differences.as_json()
    conn.execute(
        text("""
            INSERT INTO audit_log (decision_id, rule_id, rule_version,
                                   matched_rules, differences)
            VALUES (:decision_id, :rule_id, :rule_version, :matched_rules, :differences)
        """),
        {"decision_id": decision_id, "rule_id": decision.rule_id,
         "rule_version": decision.rule_version,
         "matched_rules": json.dumps(decision.matched_rules),
         "differences": json.dumps(details)},
    )
    conn.execute(
        text("UPDATE replies SET status = 'done', last_error = NULL WHERE id = :id"),
        {"id": reply["id"]},
    )
    return decision


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # On a normal stop, finish the current reply and then exit.
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())

    log.info("worker started")
    while not stop.is_set():
        try:
            found = process_next()
        except Exception:
            log.exception("worker error, trying again")
            found = False
        if not found:
            stop.wait(IDLE_SECONDS)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
