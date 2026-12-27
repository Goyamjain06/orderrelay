"""One plain sentence for every result. Plain code, no LLM."""

import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import Connection, text

from app.rules import Clause, RuleDefinition

RESULT = {"auto_accept": "Accepted", "reject": "Rejected", "human_approval": "Needs a human"}
SAYS = {"auto_accept": "accept", "reject": "reject", "human_approval": "ask a human"}
COVERED = {"item": "the item", "quantity": "the quantity",
           "unit_price": "the price", "delivery_date": "the delivery date"}
REASONS = {
    "no_matching_rule": "no active rule covers this",
    "item_mismatch": "the supplier answered for a different item",
    "unknown_order": "this order or line is not in our records",
    "supplier_rejected": "the supplier rejected this line",
}
# field -> (unchanged, "up to" wording, wording for the amount)
FIELDS = {
    "days_late": ("on time", "on time or up to {} late", "{} late"),
    "days_early": ("on time", "on time or up to {} early", "{} early"),
    "price_increase_percent": ("same price", "price up by at most {}", "price up by {}"),
    "price_decrease_percent": ("same price", "price down by at most {}", "price down by {}"),
    "price_increase_amount": ("same price", "price up by at most {}", "price up by {}"),
    "price_decrease_amount": ("same price", "price down by at most {}", "price down by {}"),
    "units_short": ("full quantity", "at most {} short", "{} short"),
    "units_extra": ("no extra units", "at most {} extra", "{} extra"),
    "units_short_percent": ("full quantity", "at most {} short", "{} short"),
}
Clauses = Mapping[tuple[int, int, str], Clause]


def clauses_of(rules: Iterable[tuple[int, int, RuleDefinition]]) -> Clauses:
    return {(rule_id, version, clause.id): clause
            for rule_id, version, definition in rules for clause in definition.clauses}


def load_clauses(conn: Connection, rows: Iterable[Mapping[str, Any]]) -> Clauses:
    """The clauses of every rule version that matched in these audit rows."""
    ids = {match["rule_id"] for row in rows for match in row["matched_rules"] or []}
    if not ids:
        return {}
    found = conn.execute(
        text("SELECT rule_id, version, definition FROM rule_versions "
             "WHERE rule_id = ANY(:ids)"), {"ids": list(ids)},
    )
    return clauses_of((r, v, RuleDefinition.model_validate(d)) for r, v, d in found)


def why(outcome: str, reason: str, matched: Sequence[Mapping[str, Any]],
        clauses: Clauses, detail: str | None = None) -> str:
    return f"{RESULT[outcome]}: {_because(reason, matched, clauses, detail)}"


def _because(reason, matched, clauses, detail) -> str:
    if reason == "rule_matched":
        # The clause that decided: the first that covers every difference.
        match = next(m for m in matched if not m.get("uncovered_fields"))
        return f"{_clause(match, clauses)}, rule v{match['rule_version']}"
    if reason == "rules_disagree":
        return "the rules disagree: " + ", but ".join(
            f"{SAYS[m['outcome']]} if {_clause(m, clauses)}" for m in matched)
    if reason == "fields_not_covered":
        missing = sorted({COVERED[f] for m in matched for f in m["uncovered_fields"]})
        return f"the matching rule says nothing about {' or '.join(missing)}"
    if reason == "supplier_rejected":
        return REASONS[reason] + (f" ({detail})" if detail else "")
    if reason in REASONS:
        return REASONS[reason]
    if not detail:
        return reason.replace("_", " ")
    # "The line is..." continues a sentence; "UnitPriceAmount 1 is..." is a name.
    return detail[0].lower() + detail[1:] if re.match(r"[A-Z][a-z]* ", detail) else detail


def _clause(match, clauses: Clauses) -> str:
    clause = clauses[match["rule_id"], match["rule_version"], match["clause_id"]]
    return " and ".join(_condition(condition) for condition in clause.conditions)


def _condition(condition) -> str:
    name, value = condition.field, condition.value
    if name == "item_matches":
        return "the ordered item" if value else "a different item"
    unchanged, up_to, amount = FIELDS[name]
    if value == 0:
        return {"eq": unchanged, "lte": unchanged, "gt": amount.format("any amount"),
                "gte": f"{unchanged} or {amount.format('any amount')}",
                "lt": "never"}[condition.operator]
    number = _amount(name, value)
    return {
        "eq": amount.format(f"exactly {number}"),
        "lte": up_to.format(number),
        "lt": amount.format(f"less than {number}"),
        "gt": amount.format(f"more than {number}"),
        "gte": amount.format(f"at least {number}"),
    }[condition.operator]


def _amount(name: str, value) -> str:
    text_value = str(value) if isinstance(value, int) else format(value, "f")
    if name.endswith("_percent"):
        return f"{text_value}%"
    if name.endswith("_amount"):
        return f"₹{text_value}"
    unit = "day" if name.startswith("days") else "unit"
    return f"{text_value} {unit}{'' if value == 1 else 's'}"
