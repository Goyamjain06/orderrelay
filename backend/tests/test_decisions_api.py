"""Human reviews and the lists shown on the dashboard."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.fake_data import load
from tests.helpers import count, decide_everything, query
from tests.rule_examples import EXAMPLE
from tests.test_worker import ORDER, REPLY

APPROVE = {"action": "approve", "reviewer": "Asha", "note": "Called the supplier"}


@pytest.fixture
def waiting():
    """One reply that needs a human. Returns its decision ID."""
    load([ORDER], [REPLY])
    decide_everything()
    return query("SELECT id FROM decisions")[0]["id"]


def test_review_is_saved_and_nothing_else_changes(client, waiting):
    before = query("SELECT * FROM decisions"), query("SELECT * FROM audit_log")
    response = client.post(f"/decisions/{waiting}/review", json=APPROVE)
    assert response.status_code == 201
    assert response.json()["reviewer"] == "Asha"
    assert (query("SELECT * FROM decisions"), query("SELECT * FROM audit_log")) == before
    assert client.get("/approval-queue").json() == {"total": 0, "decisions": []}
    [row] = client.get("/audit-log").json()["decisions"]
    assert row["outcome"] == "human_approval"
    assert (row["review"]["action"], row["review"]["note"]) == ("approve", APPROVE["note"])


def test_second_review_is_refused_with_a_clear_error(client, waiting):
    client.post(f"/decisions/{waiting}/review", json=APPROVE)
    response = client.post(f"/decisions/{waiting}/review",
                           json={"action": "reject", "reviewer": "Ravi"})
    assert response.status_code == 409
    assert response.json()["detail"] == "Already reviewed: Asha chose approve"
    assert [r["action"] for r in query("SELECT * FROM human_reviews")] == ["approve"]


def test_two_people_clicking_at_once(client, waiting):
    def click(action):
        body = {"action": action, "reviewer": action}
        return client.post(f"/decisions/{waiting}/review", json=body).status_code

    with ThreadPoolExecutor(10) as pool:
        codes = sorted(pool.map(click, ["approve", "reject"] * 5))
    assert codes == [201] + [409] * 9
    assert count("human_reviews") == 1


def test_only_human_approval_can_be_reviewed(client, activate_rule):
    activate_rule(EXAMPLE)
    load([ORDER], [{**ORDER, "message_id": "MSG-1"}])
    decide_everything()
    response = client.post("/decisions/1/review", json=APPROVE)
    assert response.status_code == 409 and "auto_accept" in response.text
    assert client.post("/decisions/99/review", json=APPROVE).status_code == 404


@pytest.mark.parametrize("change", [{"reviewer": " "}, {"action": "maybe"}, {"extra": 1}])
def test_bad_review_is_refused(client, waiting, change):
    assert client.post(f"/decisions/{waiting}/review",
                       json={**APPROVE, **change}).status_code == 422


def test_queue_shows_order_and_reply(client, waiting):
    [row] = client.get("/approval-queue").json()["decisions"]
    assert row["order"] == {"item": "laptop", "quantity": 100,
                            "unit_price": "50000.00", "delivery_date": "2026-01-01"}
    assert row["reply"] == {"item": "laptop", "quantity": 80,
                            "unit_price": "50500.00", "delivery_date": "2026-01-04"}
    assert row["reason"] == "no_matching_rule"
    assert row["differences"]["delay_days"] == 3
    assert (row["cost_impact"]["ordered_total"], row["cost_impact"]["new_total"]) == (
        "5000000.00", "4040000.00")


def test_queue_with_an_unknown_order(client):
    load([ORDER], [{**REPLY, "order_id": "NOPE"}])
    decide_everything()
    [row] = client.get("/approval-queue").json()["decisions"]
    assert (row["order"], row["reason"]) == (None, "unknown_order")
    assert row["cost_impact"] is None


def test_overview_adds_up(client, flow, replies):
    assert client.get("/overview").json()["pending"] == 300
    flow.all_steps(flow.create())
    decide_everything()
    result = client.get("/overview").json()
    assert (result["pending"], result["failed"]) == (0, 0)
    assert sum(result["outcomes"].values()) == 300
    assert result["waiting_for_review"] == result["outcomes"]["human_approval"] > 0


def test_paging_reaches_every_row_once(client, flow, replies):
    key = flow.create()
    flow.all_steps(key)
    decide_everything()

    def walk(path, cursor, pick):
        ids, page = [], client.get(path).json()["decisions"]
        while page:
            ids += [row["decision_id"] for row in page]
            page = client.get(f"{path}&{cursor}={pick(ids)}").json()["decisions"]
        return ids

    assert walk("/audit-log?limit=70", "before", min) == list(range(300, 0, -1))
    queue = walk("/approval-queue?limit=70", "after", max)
    assert queue == [r["id"] for r in query(
        "SELECT id FROM decisions WHERE outcome = 'human_approval' ORDER BY id")]
    accepted = client.get("/audit-log?outcome=auto_accept").json()["decisions"]
    assert {(r["outcome"], r["rule_name"], r["rule_version"]) for r in accepted} == {
        ("auto_accept", "Small delays", 1)}
