"""The schema must refuse everything that is not exactly a valid rule."""

import copy
import json
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.rules import RuleDefinition
from tests.rule_examples import EXAMPLE, rule


def test_example_rule_survives_a_round_trip_through_json():
    parsed = RuleDefinition.model_validate_json(json.dumps(EXAMPLE))
    assert parsed.clauses[1].conditions[0].value == Decimal("5")
    assert parsed.model_dump(mode="json") == EXAMPLE


@pytest.mark.parametrize("field, value", [
    ("days_late", 3), ("days_early", 0), ("units_short", 5), ("units_extra", 5),
    ("price_increase_percent", "5"), ("price_decrease_percent", "2.125"),
    ("units_short_percent", "10"), ("price_increase_amount", "500.00"),
    ("price_decrease_amount", "0"),
])
def test_valid_conditions(field, value):
    RuleDefinition.model_validate(rule("reject", (field, "gte", value)))


@pytest.mark.parametrize("condition", [
    ("price_increase_percent", "gt", 5.0),
    ("price_increase_percent", "gt", 5),
    ("units_short_percent", "lte", 10.0),
    ("price_increase_amount", "gt", 500.5),
    ("price_increase_amount", "gt", "500.001"),
    ("price_increase_percent", "gt", "-5"),
    ("price_increase_percent", "gt", "NaN"),
    ("price_increase_percent", "gt", "Infinity"),
    ("price_increase_percent", "gt", "1e3"),
    ("price_increase_percent", "gt", "5%"),
    ("days_late", "lte", 3.0),
    ("days_late", "lte", "3"),
    ("days_late", "lte", True),
    ("days_late", "lte", -1),
    ("days_late", "<=", 3),
    ("days_late", "between", 3),
    ("delay_days", "lte", 3),
    ("__class__", "eq", 0),
    ("item_matches", "gt", False),
    ("item_matches", "eq", "false"),
    ("item_matches", "eq", 0),
], ids=str)
def test_bad_condition_is_refused(condition):
    with pytest.raises(ValidationError):
        RuleDefinition.model_validate(rule("reject", condition))


def test_no_conditions_or_no_clauses_is_refused():
    with pytest.raises(ValidationError, match="at least 1 item"):
        RuleDefinition.model_validate(rule("auto_accept"))
    with pytest.raises(ValidationError, match="at least 1 item"):
        RuleDefinition.model_validate({"clauses": []})


def test_unknown_fields_are_refused_at_every_level():
    for path in ("rule", "clause", "condition"):
        bad = copy.deepcopy(EXAMPLE)
        target = {"rule": bad, "clause": bad["clauses"][0],
                  "condition": bad["clauses"][0]["conditions"][0]}[path]
        target["surprise"] = 1
        with pytest.raises(ValidationError, match="Extra inputs"):
            RuleDefinition.model_validate(bad)


def test_unknown_outcome_is_refused():
    with pytest.raises(ValidationError):
        RuleDefinition.model_validate(rule("accept", ("days_late", "lte", 3)))


def test_wrong_item_can_be_rejected_but_never_accepted():
    wrong_item = ("item_matches", "eq", False)
    RuleDefinition.model_validate(rule("reject", wrong_item))
    with pytest.raises(ValidationError, match="wrong item"):
        RuleDefinition.model_validate(rule("auto_accept", wrong_item))


def test_duplicate_clause_ids_are_refused():
    clause = EXAMPLE["clauses"][0]
    with pytest.raises(ValidationError, match="unique"):
        RuleDefinition.model_validate({"clauses": [clause, clause]})
