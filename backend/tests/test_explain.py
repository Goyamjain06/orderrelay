import pytest

from app.explain import WORDING, explain
from app.decide import FIELDS
from app.rules import RuleDefinition
from tests.rule_examples import EXAMPLE, rule


def words(definition):
    return explain(RuleDefinition.model_validate(definition))


def test_the_example_rule_in_plain_english():
    assert words(EXAMPLE) == [
        "ACCEPT automatically if delivery is on time or up to 3 days late (never "
        "early) AND unit price is exactly the same. Any other difference goes to a human.",
        "SEND TO A HUMAN if unit price is more than 5% higher.",
    ]


@pytest.mark.parametrize("condition, expected", [
    (("days_late", "lt", 3), "delivery is on time or less than 3 days late (never early)"),
    (("days_late", "gte", 3), "delivery is at least 3 days late"),
    (("days_early", "eq", 2), "delivery is exactly 2 days early"),
    (("units_short", "gt", 0), "quantity is short by any amount"),
    (("units_short_percent", "lte", "12.5"),
     "quantity is as ordered or up to 12.5% short (never more than ordered)"),
    (("price_increase_amount", "gt", "500.00"), "unit price is more than ₹500.00 higher"),
    (("price_decrease_percent", "gte", "0"),
     "unit price is the same or lower by any amount (never higher)"),
    (("days_late", "lt", 0), "delivery is (IMPOSSIBLE: less than zero)"),
    (("days_late", "gt", 1), "delivery is more than 1 day late"),
    (("units_short", "gte", 20), "quantity is at least 20 units short"),
    (("item_matches", "eq", False), "the item is a different one"),
])
def test_wording(condition, expected):
    assert words(rule("reject", condition)) == [f"REJECT automatically if {expected}."]


def test_every_field_has_wording():
    assert set(WORDING) | {"item_matches"} == set(FIELDS)
