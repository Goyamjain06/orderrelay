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
from app.decide import ActiveRule, Decision, decide
from app.rules import RuleDefinition

IDLE_SECONDS = 0.5  # wait this long when there is nothing to do
MAX_ATTEMPTS = 3
RETRY_DELAYS = [5, 30]  # seconds before the 2nd and the 3rd attempt

log = logging.getLogger("worker")


def process_next() -> bool:
    """Try one reply. Returns False when none is waiting.

    The decision, audit row and status are saved in one transaction. If the
    process dies in here, Postgres undoes it all and the reply is pending again.
    """
    with engine.connect() as conn:
        reply = None
        try:
            with conn.begin():
                reply = _claim(conn)
                if reply is None:
                    return False
                decision = _decide_and_save(conn, reply)
            log.info("decided %s: %s", reply["message_id"], decision.outcome)
        except Exception as error:
            if reply is None:
                raise  # the claim itself failed, so there is no reply to blame
            _save_failure(conn, reply, error)
        finally:
            if reply is not None:
                conn.execute(
                    text("SELECT pg_advisory_unlock(:id)"), {"id": reply["id"]}
                )
        return True


def _claim(conn: Connection):
    """Lock the next waiting reply, skipping any that another worker holds.

    The row lock ends with this transaction. A failure is saved in a second
    transaction, so the advisory lock covers the gap between the two: without
    it, another worker could slip in and give the reply a 4th attempt.
    Postgres drops both locks by itself if this process dies.
    """
    busy: list[int] = []
    while True:
        reply = conn.execute(
            text("""
                SELECT next.*, pg_try_advisory_lock(next.id) AS owned
                FROM (
                    SELECT * FROM replies
                    WHERE status = 'pending' AND next_attempt_at <= now()
                      AND id <> ALL(:busy)
                    ORDER BY next_attempt_at, id
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                ) AS next
            """),
            {"busy": busy},
        ).mappings().first()
        if reply is None or reply["owned"]:
            return reply
        # Its failure is still being saved elsewhere. Step past it, so that one
        # stuck reply can never hold up the rest of the queue.
        busy.append(reply["id"])


def _save_failure(conn: Connection, reply, error: Exception) -> None:
    """Count the attempt in its own transaction, after the work rolled back."""
    attempts = reply["attempts"] + 1
    failed = attempts >= MAX_ATTEMPTS
    # Postgres text cannot hold NUL characters.
    message = f"{type(error).__name__}: {error}".replace("\x00", "")[:500]
    # Only a pending reply may change: if the connection broke just after the
    # commit succeeded, the reply is already done and must stay done.
    with conn.begin():
        conn.execute(
            text("""
                UPDATE replies
                SET attempts = :attempts, status = :status, last_error = :message,
                    next_attempt_at = now() + make_interval(secs => :delay)
                WHERE id = :id AND status = 'pending'
            """),
            {"id": reply["id"], "attempts": attempts, "message": message,
             "status": "failed" if failed else "pending",
             "delay": 0 if failed else RETRY_DELAYS[attempts - 1]},
        )
    log.warning("attempt %s of %s failed for %s: %s",
                attempts, MAX_ATTEMPTS, reply["message_id"], message)


def _active_rules(conn: Connection) -> list[ActiveRule]:
    """Read inside the decision's transaction, so the audit row always names the
    exact versions that were used. A broken rule raises: it is never skipped."""
    rows = conn.execute(
        text("""
            SELECT rule_id, version, definition FROM rule_versions
            WHERE status = 'active' ORDER BY rule_id
        """)
    ).mappings()
    return [
        ActiveRule(row["rule_id"], row["version"],
                   RuleDefinition.model_validate(row["definition"]))
        for row in rows
    ]


def _decide_and_save(conn: Connection, reply) -> Decision:
    order = conn.execute(
        text("SELECT * FROM orders WHERE order_id = :order_id"),
        {"order_id": reply["order_id"]},
    ).mappings().first()
    differences = compare(order, reply) if order else None
    decision = decide(differences, _active_rules(conn))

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
