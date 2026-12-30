"""Rules used by several tests."""

ENGLISH = ("Accept delays up to 3 days if the price is the same. "
           "Send anything above a 5% price increase for approval.")
NEW_RULE = {"name": "Small delays", "text": ENGLISH, "written_by": "Author"}  # what is sent
EXAMPLE = {
    "clauses": [
        {
            "id": "accept_short_delay_same_price",
            "outcome": "auto_accept",
            "conditions": [
                {"field": "days_late", "operator": "lte", "value": 3},
                {"field": "price_increase_percent", "operator": "eq", "value": "0"},
            ],
        },
        {
            "id": "approval_above_5_percent",
            "outcome": "human_approval",
            "conditions": [
                {"field": "price_increase_percent", "operator": "gt", "value": "5"},
            ],
        },
    ]
}


def rule(outcome, *conditions, clause_id="only"):
    """A rule with one clause; each condition is (field, operator, value)."""
    return {"clauses": [{
        "id": clause_id,
        "outcome": outcome,
        "conditions": [
            {"field": f, "operator": o, "value": v} for f, o, v in conditions
        ],
    }]}
