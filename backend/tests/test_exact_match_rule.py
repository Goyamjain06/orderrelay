"""The ready-made rule, read from the migration that installs it."""

import pytest
from alembic import command
from alembic.script import ScriptDirectory

from tests.conftest import ALEMBIC
from tests.helpers import count, query
from tests.test_decide import reply, run

EXACT_MATCH = ScriptDirectory.from_config(ALEMBIC).get_revision("0003").module.DEFINITION


def test_it_is_installed_as_a_draft_and_nothing_more():
    command.downgrade(ALEMBIC, "0002")
    assert count("rules") == 0
    command.upgrade(ALEMBIC, "head")
    [row] = query("""
        SELECT name, version, status, written_by, approved_by, dry_run_at, definition
        FROM rules JOIN rule_versions ON rule_id = rules.id
    """)
    assert dict(row) == {
        "name": "Exact match", "version": 1, "status": "draft",
        "written_by": "OrderRelay (built in)", "approved_by": None, "dry_run_at": None, "definition": EXACT_MATCH,
    }
    command.downgrade(ALEMBIC, "0002")
    assert count("rules") == count("rule_versions") == 0
    command.upgrade(ALEMBIC, "head")


def test_an_exact_match_is_accepted():
    assert run(reply(), EXACT_MATCH).outcome == "auto_accept"


@pytest.mark.parametrize("differences, reason", [
    pytest.param(reply(quantity=120), "no_matching_rule", id="extra-units"),
    pytest.param(reply(quantity=99), "no_matching_rule", id="short"),
    pytest.param(reply(price="49999.99"), "no_matching_rule", id="cheaper"),
    pytest.param(reply(price="50000.01"), "no_matching_rule", id="costlier"),
    pytest.param(reply(late=-1), "no_matching_rule", id="early"),
    pytest.param(reply(late=1), "no_matching_rule", id="late"),
    pytest.param(reply(item="monitor"), "item_mismatch", id="wrong-item"),
])
def test_any_difference_goes_to_a_human(differences, reason):
    decision = run(differences, EXACT_MATCH)
    assert (decision.outcome, decision.reason) == ("human_approval", reason)
