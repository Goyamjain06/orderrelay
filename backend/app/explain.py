"""Describe a rule in plain English. Plain code, no LLM.

The manager compares this with what they typed, so a wrong conversion is easy
to spot. It describes only what the JSON really does.
"""

from app.rules import RuleDefinition

OUTCOMES = {
    "auto_accept": "ACCEPT automatically",
    "reject": "REJECT automatically",
    "human_approval": "SEND TO A HUMAN",
}

# field -> (subject, amount, direction, wording for "no change", other direction)
WORDING = {
    "days_late": ("delivery is", "{} day", "late", "on time", "early"),
    "days_early": ("delivery is", "{} day", "early", "on time", "late"),
    "price_increase_percent":
        ("unit price is", "{}%", "higher", "the same", "lower"),
    "price_decrease_percent":
        ("unit price is", "{}%", "lower", "the same", "higher"),
    "price_increase_amount":
        ("unit price is", "₹{}", "higher", "the same", "lower"),
    "price_decrease_amount":
        ("unit price is", "₹{}", "lower", "the same", "higher"),
    "units_short":
        ("quantity is", "{} unit", "short", "as ordered", "more than ordered"),
    "units_extra":
        ("quantity is", "{} unit", "more than ordered", "as ordered", "short"),
    "units_short_percent":
        ("quantity is", "{}%", "short", "as ordered", "more than ordered"),
}


def explain(definition: RuleDefinition) -> list[str]:
    """One sentence per clause."""
    return [
        f"{OUTCOMES[clause.outcome]} if "
        + " AND ".join(_condition(condition) for condition in clause.conditions)
        + (". Any other difference goes to a human."
           if clause.outcome == "auto_accept" else ".")
        for clause in definition.clauses
    ]


def _condition(condition) -> str:
    if condition.field == "item_matches":
        return "the item is " + ("the one ordered" if condition.value else "a different one")

    subject, amount, direction, same, other = WORDING[condition.field]
    # "f" keeps a Decimal readable (never 1E-7), but would turn 3 into 3.000000.
    value = condition.value
    number = str(value) if isinstance(value, int) else format(value, "f")
    amount = amount.format(number)
    if isinstance(value, int) and value != 1:
        amount += "s"  # 3 days, 20 units
    limit = f"{amount} {direction}"
    zero = value == 0
    phrase = {
        "eq": f"exactly {same}" if zero else f"exactly {limit}",
        "lte": f"exactly {same}" if zero else f"{same} or up to {limit} (never {other})",
        "lt": "(IMPOSSIBLE: less than zero)" if zero
              else f"{same} or less than {limit} (never {other})",
        "gt": f"{direction} by any amount" if zero else f"more than {limit}",
        "gte": f"{same} or {direction} by any amount (never {other})" if zero
               else f"at least {limit}",
    }[condition.operator]
    return f"{subject} {phrase}"
