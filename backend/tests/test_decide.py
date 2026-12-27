"""The rule engine on its own: no database rows, no worker."""

from datetime import date, timedelta
from decimal import Decimal
from typing import get_args

import pytest

from app.compare import compare
from app.decide import FIELDS, ActiveRule, decide
from app.rules import (
    ItemCondition, MoneyCondition, PercentCondition, RuleDefinition,
    WholeNumberCondition,
)
from tests.rule_examples import EXAMPLE, rule

DUE = date(2026, 1, 10)
ORDER = {"item": "laptop", "quantity": 100,
         "unit_price": Decimal("50000.00"), "delivery_date": DUE}


def reply(quantity=100, price="50000.00", late=0, item="laptop"):
    return compare(ORDER, {
        "item": item, "quantity": quantity, "unit_price": Decimal(price),
        "delivery_date": DUE + timedelta(days=late),
    })


def run(differences, *definitions):
    """Give the rules IDs 1, 2, 3... and decide."""
    return decide(differences, [
        ActiveRule(number, 1, RuleDefinition.model_validate(definition))
        for number, definition in enumerate(definitions, start=1)
    ])


def clause_ids(decision):
    return [match["clause_id"] for match in decision.matched_rules]


# --- The manager's example rule ---------------------------------------------

@pytest.mark.parametrize("differences, outcome, reason, clauses", [
    pytest.param(reply(late=3), "auto_accept", "rule_matched",
                 ["accept_short_delay_same_price"], id="1-exactly-3-days-late"),
    pytest.param(reply(late=4), "human_approval", "no_matching_rule",
                 [], id="2-four-days-late"),
    pytest.param(reply(price="52500.00"), "human_approval", "no_matching_rule",
                 [], id="3-exactly-5-percent"),
    pytest.param(reply(price="52500.01"), "human_approval", "rule_matched",
                 ["approval_above_5_percent"], id="4-one-paisa-above-5-percent"),
    pytest.param(reply(quantity=80, late=3), "human_approval", "fields_not_covered",
                 ["accept_short_delay_same_price"], id="5-short-and-late"),
    pytest.param(reply(quantity=80, late=3, price="50500.00"), "human_approval",
                 "no_matching_rule", [], id="6-short-late-and-costlier"),
    pytest.param(reply(late=-1), "human_approval", "no_matching_rule",
                 [], id="7-one-day-early"),
    pytest.param(reply(), "auto_accept", "rule_matched",
                 ["accept_short_delay_same_price"], id="on-time"),
    pytest.param(reply(price="49999.99"), "human_approval", "no_matching_rule",
                 [], id="cheaper"),
    pytest.param(reply(quantity=120), "human_approval", "fields_not_covered",
                 ["accept_short_delay_same_price"], id="extra-units"),
])
def test_example_rule(differences, outcome, reason, clauses):
    decision = run(differences, EXAMPLE)
    assert (decision.outcome, decision.reason) == (outcome, reason)
    assert clause_ids(decision) == clauses
    decided_by = (1, 1) if reason == "rule_matched" else (None, None)
    assert (decision.rule_id, decision.rule_version) == decided_by


def test_case_5_names_the_field_that_was_not_covered():
    decision = run(reply(quantity=80, late=3), EXAMPLE)
    assert decision.matched_rules[0]["uncovered_fields"] == ["quantity"]


# --- Directions -------------------------------------------------------------

LATE, EARLY = reply(late=2), reply(late=-2)
COSTLIER, CHEAPER = reply(price="51000.00"), reply(price="49000.00")
SHORT, EXTRA = reply(quantity=90), reply(quantity=110)


@pytest.mark.parametrize("field, zero, same_way, other_way", [
    ("days_late", 0, LATE, EARLY),
    ("days_early", 0, EARLY, LATE),
    ("price_increase_percent", "0", COSTLIER, CHEAPER),
    ("price_decrease_percent", "0", CHEAPER, COSTLIER),
    ("price_increase_amount", "0", COSTLIER, CHEAPER),
    ("price_decrease_amount", "0", CHEAPER, COSTLIER),
    ("units_short", 0, SHORT, EXTRA),
    ("units_short_percent", "0", SHORT, EXTRA),
    ("units_extra", 0, EXTRA, SHORT),
])
def test_a_field_works_in_one_direction_only(field, zero, same_way, other_way):
    big = 1000 if zero == 0 else "1000"

    def matches(differences, operator, value):
        # A reject clause, so coverage plays no part here.
        return run(differences, rule("reject", (field, operator, value))).outcome == "reject"

    assert matches(same_way, "gt", zero)
    assert not matches(same_way, "eq", zero)
    assert matches(reply(), "eq", zero)  # no difference: both directions are 0
    for operator, value in [("eq", zero), ("lte", big), ("lt", big), ("gte", zero)]:
        assert not matches(other_way, operator, value)


@pytest.mark.parametrize("operator, at_2, at_3, at_4", [
    ("eq", False, True, False),
    ("lt", True, False, False),
    ("lte", True, True, False),
    ("gt", False, False, True),
    ("gte", False, True, True),
])
def test_every_operator_at_its_boundary(operator, at_2, at_3, at_4):
    definition = rule("reject", ("days_late", operator, 3))
    results = [run(reply(late=n), definition).outcome == "reject" for n in (2, 3, 4)]
    assert results == [at_2, at_3, at_4]


@pytest.mark.parametrize("quantity, outcome, reason", [
    (90, "auto_accept", "rule_matched"),
    (89, "human_approval", "no_matching_rule"),
    (120, "human_approval", "no_matching_rule"),
])
def test_at_least_90_percent_available(quantity, outcome, reason):
    decision = run(reply(quantity=quantity),
                   rule("auto_accept", ("units_short_percent", "lte", "10")))
    assert (decision.outcome, decision.reason) == (outcome, reason)


def test_every_schema_field_can_be_measured():
    in_schema = {
        name
        for model in (WholeNumberCondition, PercentCondition, MoneyCondition, ItemCondition)
        for name in get_args(model.model_fields["field"].annotation)
    }
    assert in_schema == set(FIELDS)


# --- Coverage ---------------------------------------------------------------

ACCEPT_DELAY = rule("auto_accept", ("days_late", "lte", 3), clause_id="delay")
ACCEPT_SHORT = rule("auto_accept", ("units_short", "lte", 20), clause_id="short")
ACCEPT_BOTH = rule("auto_accept", ("days_late", "lte", 3), ("units_short", "lte", 20),
                   clause_id="both")


def test_two_clauses_cannot_combine_to_accept():
    late_and_short = reply(quantity=80, late=3)
    two_rules = run(late_and_short, ACCEPT_DELAY, ACCEPT_SHORT)
    one_rule = run(late_and_short, {
        "clauses": ACCEPT_DELAY["clauses"] + ACCEPT_SHORT["clauses"]
    })
    for decision in (two_rules, one_rule):
        assert (decision.outcome, decision.reason) == (
            "human_approval", "fields_not_covered")
        assert clause_ids(decision) == ["delay", "short"]


def test_the_clause_with_full_coverage_is_the_one_that_decides():
    decision = run(reply(quantity=80, late=3), ACCEPT_DELAY, ACCEPT_BOTH)
    assert decision.outcome == "auto_accept"
    assert decision.rule_id == 2
    assert clause_ids(decision) == ["delay", "both"]


def test_reject_and_approval_do_not_need_full_coverage():
    everything_differs = reply(quantity=80, late=12, price="60000.00")
    for outcome in ("reject", "human_approval"):
        decision = run(everything_differs, rule(outcome, ("days_late", "gt", 10)))
        assert (decision.outcome, decision.reason) == (outcome, "rule_matched")


def test_all_conditions_in_a_clause_must_match():
    both = rule("reject", ("days_late", "gt", 10), ("units_short", "gt", 50))
    assert run(reply(late=11), both).reason == "no_matching_rule"
    assert run(reply(quantity=40), both).reason == "no_matching_rule"
    assert run(reply(late=11, quantity=40), both).outcome == "reject"


# --- Several rules ----------------------------------------------------------

def test_rules_that_disagree_go_to_a_human():
    decision = run(reply(late=3), ACCEPT_DELAY, rule("reject", ("days_late", "gte", 3)))
    assert (decision.outcome, decision.reason) == ("human_approval", "rules_disagree")
    assert decision.rule_id is None
    assert [m["outcome"] for m in decision.matched_rules] == ["auto_accept", "reject"]


def test_an_accept_without_coverage_still_disagrees_with_a_reject():
    decision = run(reply(late=3, quantity=80), ACCEPT_DELAY,
                   rule("reject", ("units_short", "gte", 10)))
    assert (decision.outcome, decision.reason) == ("human_approval", "rules_disagree")


def test_rules_that_agree_are_decided_by_the_lowest_id():
    parsed = RuleDefinition.model_validate(rule("reject", ("days_late", "gt", 3)))
    decision = decide(reply(late=9), [ActiveRule(8, 2, parsed), ActiveRule(5, 4, parsed)])
    assert (decision.outcome, decision.rule_id, decision.rule_version) == ("reject", 5, 4)
    assert [m["rule_id"] for m in decision.matched_rules] == [5, 8]


def test_no_rules_at_all():
    assert run(reply()).reason == "no_matching_rule"


# --- Wrong item and unknown order -------------------------------------------

WRONG = reply(item="monitor", late=3)
REJECT_WRONG_ITEM = rule("reject", ("item_matches", "eq", False))


def test_wrong_item_goes_to_a_human():
    decision = run(WRONG, EXAMPLE)
    assert (decision.outcome, decision.reason) == ("human_approval", "item_mismatch")


def test_a_general_reject_rule_cannot_judge_a_wrong_item():
    decision = run(WRONG, rule("reject", ("days_late", "gte", 1)))
    assert (decision.outcome, decision.reason) == ("human_approval", "item_mismatch")


def test_an_explicit_rule_can_reject_a_wrong_item():
    decision = run(WRONG, EXAMPLE, REJECT_WRONG_ITEM)
    assert (decision.outcome, decision.rule_id) == ("reject", 2)
    assert run(reply(), REJECT_WRONG_ITEM).reason == "no_matching_rule"


def test_unknown_order_always_goes_to_a_human():
    decision = run(None, EXAMPLE, REJECT_WRONG_ITEM)
    assert (decision.outcome, decision.reason) == ("human_approval", "unknown_order")
    assert decision.matched_rules == []
