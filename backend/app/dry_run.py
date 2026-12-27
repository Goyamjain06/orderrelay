"""Try a rule on stored replies. Only reads; it never writes a decision."""

from collections import Counter
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, text

from app.compare import compare
from app.decide import ActiveRule, Decision, decide
from app.why import clauses_of, why

OUTCOMES = ("auto_accept", "reject", "human_approval")
SAMPLES_PER_GROUP = 3


def fingerprint(rules: Sequence[ActiveRule]) -> list[list[int]]:
    """Which rule versions are active. If this changes, a dry run is stale."""
    return sorted([rule.rule_id, rule.version] for rule in rules)


def dry_run(conn: Connection, candidate: ActiveRule, active: Sequence[ActiveRule],
            limit: int, history: bool = False) -> dict[str, Any]:
    """Compare today's active rules with the same rules plus the candidate.

    The candidate replaces its own older version, exactly as activation would.
    """
    proposed = [r for r in active if r.rule_id != candidate.rule_id] + [candidate]
    clauses = clauses_of((r.rule_id, r.version, r.definition) for r in proposed)
    counts, changes, accepted = Counter(), Counter(), Counter()
    changed_samples = {outcome: [] for outcome in OUTCOMES}
    exact_samples = {outcome: [] for outcome in OUTCOMES}

    for order, reply in _latest_replies(conn, limit, history):
        if reply["preset_outcome"]:  # no rule can change these
            differences = None
            before = after = Decision(reply["preset_outcome"], reply["preset_reason"])
        else:
            differences = compare(order, reply) if order else None
            before = decide(differences, active)
            after = decide(differences, proposed)
        counts[after.outcome] += 1
        if before.outcome != after.outcome:
            changes[before.outcome, after.outcome] += 1
        exact = differences is not None and differences.none
        if after.outcome == "auto_accept":
            accepted["exact" if exact else "changed"] += 1
        samples = (exact_samples if exact else changed_samples)[after.outcome]
        if len(samples) < SAMPLES_PER_GROUP:
            samples.append({
                "message_id": reply["message_id"],
                "order_id": reply["order_id"],
                "reason": after.reason,
                "why": why(after.outcome, after.reason, after.matched_rules, clauses,
                           reply["detail"]),
                "outcome_now": before.outcome,
                "matched_rules": after.matched_rules,
                "differences": differences.as_json() if differences else None,
            })

    return {
        "total": counts.total(),
        "counts": {outcome: counts[outcome] for outcome in OUTCOMES},
        # How many accepted replies differ from their order at all.
        "accepted": {"exact": accepted["exact"], "changed": accepted["changed"]},
        # Replies with a change first: they show what the rule really does.
        "samples": {o: (changed_samples[o] + exact_samples[o])[:SAMPLES_PER_GROUP]
                    for o in OUTCOMES},
        "changed": changes.total(),
        "changes": [
            {"from": old, "to": new, "count": count}
            for (old, new), count in changes.most_common()
        ],
        "active_rules": fingerprint(active),
    }


def _latest_replies(conn: Connection, limit: int, history: bool):
    """Yield (order or None, reply), newest first. Synthetic history has IDs below 0."""
    rows = conn.execute(
        text("""
            SELECT r.message_id, r.order_id, r.item, r.quantity, r.unit_price,
                   r.delivery_date, r.preset_outcome, r.preset_reason, l.detail,
                   o.order_id IS NOT NULL AS order_found,
                   o.item AS o_item, o.quantity AS o_quantity,
                   o.unit_price AS o_unit_price, o.delivery_date AS o_delivery_date
            FROM replies r LEFT JOIN orders o USING (order_id)
            LEFT JOIN ack_lines l ON l.reply_id = r.id
            WHERE r.id < 0 OR NOT :history
            ORDER BY r.id DESC LIMIT :limit
        """),
        {"limit": limit, "history": history},
    ).mappings()
    for row in rows:
        order = None
        if row["order_found"]:
            order = {name: row[f"o_{name}"]
                     for name in ("item", "quantity", "unit_price", "delivery_date")}
        yield order, row
