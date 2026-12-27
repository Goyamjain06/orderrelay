import pytest

from app.fake_data import load
from tests.helpers import count, decide_everything, query
from tests.rule_examples import rule
from tests.test_worker import ORDER
from tests.test_worker_rules import LATE_3


def test_deactivating_keeps_the_history(flow, client, replies):
    key = flow.create()
    flow.all_steps(key)
    response = flow.deactivate(key)
    assert response.status_code == 200
    [row] = client.get(f"/rules/{key[0]}").json()
    assert row["status"] == "retired"
    assert (row["deactivated_by"], row["deactivation_reason"]) == ("Manager", "Too strict")
    assert row["deactivated_at"] and row["approved_by"] == "Manager"
    assert row["dry_run_summary"]["total"] == 300


def test_it_affects_only_later_replies(flow, replies):
    key = flow.create()
    flow.all_steps(key)
    decide_everything()
    before = query("SELECT * FROM decisions ORDER BY id")
    assert any(row["outcome"] == "auto_accept" for row in before)

    flow.deactivate(key)
    load([ORDER], [{**LATE_3, "message_id": "NEW"}])
    decide_everything()

    after = query("SELECT * FROM decisions ORDER BY id")
    assert after[:-1] == before
    assert after[-1]["outcome"] == "human_approval"


def test_it_makes_dry_runs_stale(flow, client, replies):
    active, waiting = flow.create(), flow.create(rule("reject", ("days_late", "gt", 3)))
    flow.all_steps(active)
    flow.dry_run(waiting), flow.approve(waiting)
    assert client.get(f"/rules/{waiting[0]}").json()[0]["dry_run_is_stale"] is False

    flow.deactivate(active)

    assert client.get(f"/rules/{waiting[0]}").json()[0]["dry_run_is_stale"] is True
    assert "do a new dry run" in flow.activate(waiting).text


def test_only_an_active_rule_can_be_switched_off(flow, replies):
    key = flow.create()
    assert flow.deactivate(key).status_code == 409  # a draft
    flow.all_steps(key)
    assert flow.deactivate(key).status_code == 200
    assert flow.deactivate(key).status_code == 409  # already off


@pytest.mark.parametrize("body", [
    {}, {"deactivated_by": "M"}, {"reason": "x"}, {"deactivated_by": " ", "reason": "x"},
])
def test_name_and_reason_are_required(flow, client, replies, body):
    key = flow.create()
    flow.all_steps(key)
    assert client.post(f"/rules/{key[0]}/versions/1/deactivate", json=body).status_code == 422
    assert count("rule_versions", "status = 'active'") == 1
