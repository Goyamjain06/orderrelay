"""What the dashboard shows about decisions, and the human's own answer."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, text

from app.cost import cost_impact
from app.db import engine
from app.newest_ack import REPLACED_BY, is_superseded, lock_po
from app.schemas import INT8_MAX, Text, money_text
from app.why import load_clauses, why

router = APIRouter(tags=["decisions"])

Limit = Annotated[int, Query(ge=1, le=100)]
DecisionId = Annotated[int, Path(ge=1, le=INT8_MAX)]
Cursor = Annotated[int | None, Query(ge=1, le=INT8_MAX)]
# The demo's synthetic history has negative IDs. The real app has none.
AnyCursor = Annotated[int | None, Query(ge=-INT8_MAX, le=INT8_MAX)]
Outcome = Literal["auto_accept", "reject", "human_approval"]

SELECT_DECISIONS = f"""
    SELECT d.id AS decision_id, d.outcome, d.reason, d.decided_at,
           a.rule_id, a.rule_version, a.matched_rules, a.differences,
           rules.name AS rule_name,
           r.message_id, r.order_id, r.item, r.quantity, r.unit_price, r.delivery_date,
           o.order_id IS NOT NULL AS order_found, o.item AS o_item,
           o.quantity AS o_quantity, o.unit_price AS o_unit_price,
           o.delivery_date AS o_delivery_date,
           h.action, h.reviewer, h.note, h.created_at AS reviewed_at,
           l.acknowledgments, l.detail, {REPLACED_BY} AS replaced_by
    FROM decisions d
    JOIN audit_log a ON a.decision_id = d.id
    JOIN replies r ON r.id = d.reply_id
    LEFT JOIN orders o ON o.order_id = r.order_id
    LEFT JOIN rules ON rules.id = a.rule_id
    LEFT JOIN human_reviews h ON h.decision_id = d.id
    LEFT JOIN ack_lines l ON l.reply_id = r.id
    LEFT JOIN ack_messages m ON m.id = l.ack_message_id
"""
WAITING = f"d.outcome = 'human_approval' AND h.id IS NULL AND {REPLACED_BY} IS NULL"


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    reviewer: Text
    note: Text | None = None


@router.get("/overview")
def overview():
    with engine.connect() as conn:
        outcomes = _counts(conn, "SELECT outcome, count(*) FROM decisions WHERE id > 0 GROUP BY 1")
        statuses = _counts(conn, "SELECT status, count(*) FROM replies WHERE id > 0 GROUP BY 1")
        history = conn.execute(
            text("SELECT count(*) FROM decisions WHERE id < 0")).scalar_one()
        waiting = _count_waiting(conn)
    return {
        "outcomes": {name: outcomes.get(name, 0)
                     for name in ("auto_accept", "reject", "human_approval")},
        "waiting_for_review": waiting,
        "pending": statuses.get("pending", 0),
        "failed": statuses.get("failed", 0),
        "history": history,
    }


@router.get("/approval-queue")
def approval_queue(limit: Limit = 20, after: Cursor = None):
    """Replies waiting for a person, oldest first."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(f"{SELECT_DECISIONS} WHERE {WAITING} AND d.id > :after "
                 "ORDER BY d.id LIMIT :limit"),
            {"after": after or 0, "limit": limit},
        ).mappings().all()
        clauses, people = load_clauses(conn, rows), _load_people(conn, rows)
        return {"total": _count_waiting(conn),
                "decisions": [_show(row, clauses, people) for row in rows]}


@router.get("/audit-log")
def audit_log(limit: Limit = 50, before: AnyCursor = None, outcome: Outcome | None = None,
              history: bool = False):
    """Every decision, newest first. The demo's synthetic history is separate."""
    with engine.connect() as conn:
        rows = conn.execute(
            text(f"{SELECT_DECISIONS} WHERE d.id < :before AND (d.id < 0) = :history "
                 "AND (CAST(:outcome AS TEXT) IS NULL OR d.outcome = :outcome) "
                 "ORDER BY d.id DESC LIMIT :limit"),
            {"before": before or INT8_MAX, "history": history, "outcome": outcome,
             "limit": limit},
        ).mappings().all()
        clauses, people = load_clauses(conn, rows), _load_people(conn, rows)
    return {"decisions": [_show(row, clauses, people) for row in rows]}


@router.post("/decisions/{decision_id}/review", status_code=201)
def review_decision(decision_id: DecisionId, body: Review):
    """Save the human's answer. The decision and audit row never change."""
    with engine.begin() as conn:
        outcome = conn.execute(
            text("SELECT outcome FROM decisions WHERE id = :id"), {"id": decision_id}
        ).scalar_one_or_none()
        if outcome is None:
            raise HTTPException(404, f"Decision {decision_id} not found")
        if outcome != "human_approval":
            raise HTTPException(409, f"Decision {decision_id} is {outcome}: "
                                     "only human_approval can be reviewed")
        _refuse_if_replaced(conn, decision_id)
        # The UNIQUE constraint decides, so two people clicking at once is safe.
        saved = conn.execute(
            text("""
                INSERT INTO human_reviews (decision_id, action, reviewer, note)
                VALUES (:id, :action, :reviewer, :note)
                ON CONFLICT (decision_id) DO NOTHING
                RETURNING decision_id, action, reviewer, note, created_at
            """),
            {"id": decision_id, **body.model_dump()},
        ).mappings().first()
        if saved is None:
            first = conn.execute(
                text("SELECT action, reviewer FROM human_reviews WHERE decision_id = :id"),
                {"id": decision_id},
            ).one()
            raise HTTPException(409, f"Already reviewed: {first.reviewer} chose "
                                     f"{first.action}")
    return dict(saved)


def _refuse_if_replaced(conn: Connection, decision_id: int) -> None:
    ack = {"id": decision_id}
    po_number = conn.execute(text("""
        SELECT m.po_number FROM decisions d
        JOIN ack_lines l ON l.reply_id = d.reply_id
        JOIN ack_messages m ON m.id = l.ack_message_id WHERE d.id = :id
    """), ack).scalar_one_or_none()
    if po_number is None:
        return  # a plain JSON reply
    # Look only after getting the lock: a newer answer may be arriving now.
    lock_po(conn, po_number)
    newer = conn.execute(text(f"""
        SELECT {REPLACED_BY} FROM decisions d
        JOIN ack_lines l ON l.reply_id = d.reply_id
        JOIN ack_messages m ON m.id = l.ack_message_id WHERE d.id = :id
    """), ack).scalar_one()
    if newer is not None:
        raise HTTPException(409, "Superseded: the supplier sent a newer answer for "
                                 f"this line ({newer})")


def _counts(conn: Connection, sql: str) -> dict[str, int]:
    return {name: number for name, number in conn.execute(text(sql))}


def _count_waiting(conn: Connection) -> int:
    return conn.execute(text(f"""
        SELECT count(*) FROM decisions d
        LEFT JOIN human_reviews h ON h.decision_id = d.id
        LEFT JOIN ack_lines l ON l.reply_id = d.reply_id
        LEFT JOIN ack_messages m ON m.id = l.ack_message_id
        WHERE {WAITING}
    """)).scalar_one()


def _load_people(conn: Connection, rows) -> dict[tuple[int, int], dict[str, str | None]]:
    """Who wrote and who approved every rule version that matched in these rows.
    Neither name can change once a version is active, so they need no copy."""
    ids = {match["rule_id"] for row in rows for match in row["matched_rules"]}
    found = conn.execute(
        text("SELECT rule_id, version, written_by, approved_by FROM rule_versions "
             "WHERE rule_id = ANY(:ids)"), {"ids": list(ids)},
    )
    return {(r, v): {"written_by": author, "approved_by": approver}
            for r, v, author, approver in found}


def _show(row, clauses, people) -> dict[str, Any]:
    fields = ("item", "quantity", "unit_price", "delivery_date")
    reply = {name: row[name] for name in fields}
    order = {name: row[f"o_{name}"] for name in fields} if row["order_found"] else None
    for side in (reply, order):
        if side:  # money is always sent as text
            side["unit_price"] = money_text(side["unit_price"])
    review = None
    if row["action"]:
        review = {name: row[name] for name in ("action", "reviewer", "note", "reviewed_at")}
    return {
        **{name: row[name] for name in (
            "decision_id", "message_id", "order_id", "outcome", "reason", "decided_at",
            "rule_id", "rule_version", "rule_name", "differences",
            "acknowledgments", "detail", "replaced_by",
        )},
        "matched_rules": [{**match, **people[match["rule_id"], match["rule_version"]]}
                          for match in row["matched_rules"]],
        # The names behind the rule that decided. None if no rule did.
        "rule_people": people.get((row["rule_id"], row["rule_version"])),
        "superseded": is_superseded(row),
        "why": why(row["outcome"], row["reason"], row["matched_rules"], clauses,
                   row["detail"]),
        "order": order, "reply": reply, "review": review, "cost_impact": cost_impact(row),
    }
