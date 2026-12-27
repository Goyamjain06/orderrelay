import pytest

from app.decide import ActiveRule, FIELDS as ENGINE_FIELDS, decide
from app.rules import RuleDefinition
from app.why import FIELDS, clauses_of, why
from tests.ack_examples import RULE
from tests.rule_examples import rule
from tests.test_decide import reply


def explain(definition, differences):
    rules = [ActiveRule(1, 1, RuleDefinition.model_validate(definition))]
    result = decide(differences, rules)
    clauses = clauses_of((r.rule_id, r.version, r.definition) for r in rules)
    return why(result.outcome, result.reason, result.matched_rules, clauses)


@pytest.mark.parametrize("condition, expected", [
    (("days_late", "gt", 10), "more than 10 days late"),
    (("days_late", "gte", 1), "at least 1 day late"),
    (("days_late", "eq", 0), "on time"),
    (("days_early", "lte", 7), "on time or up to 7 days early"),
    (("price_increase_percent", "lt", "2.5"), "price up by less than 2.5%"),
    (("price_decrease_amount", "gt", "0"), "price down by any amount"),
    (("price_increase_amount", "lte", "500"), "price up by at most ₹500"),
    (("units_short_percent", "gt", "20"), "more than 20% short"),
    (("units_extra", "eq", 1), "exactly 1 unit extra"),
    (("item_matches", "eq", False), "a different item"),
])
def test_clause_wording(condition, expected):
    definition = RuleDefinition.model_validate(rule("reject", condition))
    match = {"rule_id": 1, "rule_version": 4, "clause_id": definition.clauses[0].id,
             "outcome": "reject"}
    assert why("reject", "rule_matched", [match], clauses_of([(1, 4, definition)])) == (
        f"Rejected: {expected}, rule v4")


def test_every_field_has_wording():
    assert set(FIELDS) | {"item_matches"} == set(ENGINE_FIELDS)


@pytest.mark.parametrize("reason, detail, expected", [
    ("no_matching_rule", None, "no active rule covers this"),
    ("unknown_order", "Unknown PO 7", "this order or line is not in our records"),
    ("backorder", "The line is on backorder", "the line is on backorder"),
    ("po_mismatch", "UnitPriceAmount 1 is not what the PO says",
     "UnitPriceAmount 1 is not what the PO says"),
    ("backorder", None, "backorder"),
])
def test_results_without_a_rule(reason, detail, expected):
    assert why("human_approval", reason, [], {}, detail) == f"Needs a human: {expected}"


def test_supplier_rejection_keeps_the_supplier_words():
    assert why("reject", "supplier_rejected", [], {}, "Discontinued") == (
        "Rejected: the supplier rejected this line (Discontinued)")


def test_rules_that_disagree_or_do_not_cover_everything():
    assert explain(RULE, reply(late=20)) == "Rejected: more than 10 days late, rule v1"
    assert explain(RULE, reply(late=2, quantity=95)) == (
        "Needs a human: the matching rule says nothing about the quantity")
    both = {"clauses": [
        rule("auto_accept", ("days_late", "lte", 3))["clauses"][0] | {"id": "a"},
        rule("reject", ("days_late", "gt", 1))["clauses"][0] | {"id": "b"}]}
    assert explain(both, reply(late=2)) == (
        "Needs a human: the rules disagree: accept if on time or up to 3 days late, "
        "but reject if more than 1 day late")
