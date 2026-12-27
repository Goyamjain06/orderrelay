"""Decide a compared reply using the active rules.

Pure: no database, no LLM, no eval. When in doubt, a human decides.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.compare import Differences
from app.rules import Clause, RuleDefinition

OPERATORS = {
    "eq": lambda actual, limit: actual == limit,
    "lt": lambda actual, limit: actual < limit,
    "lte": lambda actual, limit: actual <= limit,
    "gt": lambda actual, limit: actual > limit,
    "gte": lambda actual, limit: actual >= limit,
}

# Rule field -> (what it covers, how to measure it). Each measures one
# direction only; a negative result means the reply went the other way.
FIELDS = {
    "days_late": ("delivery_date", lambda d: d.delay_days),
    "days_early": ("delivery_date", lambda d: -d.delay_days),
    "price_increase_percent": ("unit_price", lambda d: d.price_change_percent),
    "price_decrease_percent": ("unit_price", lambda d: -d.price_change_percent),
    "price_increase_amount": ("unit_price", lambda d: d.unit_price_change),
    "price_decrease_amount": ("unit_price", lambda d: -d.unit_price_change),
    "units_short": ("quantity", lambda d: -d.quantity_change),
    "units_extra": ("quantity", lambda d: d.quantity_change),
    "units_short_percent": ("quantity", lambda d: -d.quantity_change_percent),
    "item_matches": ("item", lambda d: d.item_matches),
}


@dataclass(frozen=True)
class ActiveRule:
    rule_id: int
    version: int
    definition: RuleDefinition


@dataclass(frozen=True)
class Decision:
    outcome: str  # auto_accept, reject or human_approval
    reason: str
    rule_id: int | None = None  # set only when a rule decided the outcome
    rule_version: int | None = None
    matched_rules: list[dict[str, Any]] = field(default_factory=list)


def decide(differences: Differences | None, rules: Sequence[ActiveRule]) -> Decision:
    """`differences` is None when the order is unknown."""
    if differences is None:
        return Decision("human_approval", "unknown_order")

    matched = [
        _describe(rule, clause, differences)
        for rule in sorted(rules, key=lambda rule: rule.rule_id)
        for clause in rule.definition.clauses
        if _matches(clause, differences)
    ]
    if not matched:
        reason = "no_matching_rule" if differences.item_matches else "item_mismatch"
        return Decision("human_approval", reason)
    if len({match["outcome"] for match in matched}) > 1:
        return Decision("human_approval", "rules_disagree", matched_rules=matched)

    # One clause must cover every difference by itself; two cannot team up.
    deciding = [match for match in matched if not match.get("uncovered_fields")]
    if not deciding:
        return Decision("human_approval", "fields_not_covered", matched_rules=matched)
    return Decision(
        deciding[0]["outcome"], "rule_matched",
        deciding[0]["rule_id"], deciding[0]["rule_version"], matched,
    )


def _matches(clause: Clause, differences: Differences) -> bool:
    # Prices and dates of the wrong item mean nothing, so only a clause that
    # is explicitly about a wrong item may judge one.
    if not differences.item_matches and not clause.is_about_wrong_item:
        return False
    return all(_holds(condition, differences) for condition in clause.conditions)


def _holds(condition, differences: Differences) -> bool:
    _, measure = FIELDS[condition.field]
    actual = measure(differences)
    if actual < 0:  # the other direction: not even "eq 0" may match
        return False
    return OPERATORS[condition.operator](actual, condition.value)


def _describe(rule: ActiveRule, clause: Clause, differences: Differences) -> dict:
    """One matched clause, as stored in the audit log."""
    match = {
        "rule_id": rule.rule_id,
        "rule_version": rule.version,
        "clause_id": clause.id,
        "outcome": clause.outcome,
    }
    if clause.outcome == "auto_accept":  # the others need no full coverage
        covered = {FIELDS[condition.field][0] for condition in clause.conditions}
        match["uncovered_fields"] = sorted(_differing(differences) - covered)
    return match


def _differing(differences: Differences) -> set[str]:
    changed = {
        "item": not differences.item_matches,
        "quantity": differences.quantity_change != 0,
        "unit_price": differences.unit_price_change != 0,
        "delivery_date": differences.delay_days != 0,
    }
    return {name for name, differs in changed.items() if differs}
