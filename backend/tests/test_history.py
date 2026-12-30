"""The demo's synthetic past replies: made up, but decided by the real code."""

from collections import Counter

import pytest

from app import history, sample
from app.convert import convert
from app.demo import start_clean
from app.llm import RecordedProvider
from tests.ack_examples import RULE
from tests.fake_llm import rule_answer
from tests.helpers import count, decide_everything, query


@pytest.fixture(autouse=True)
def loaded():
    start_clean()


def snapshot():
    return [query(f"SELECT * FROM {table} WHERE id < 0 ORDER BY id")
            for table in ("replies", "decisions", "audit_log", "human_reviews")]


def test_history_looks_handled_and_stays_out_of_the_way(client):
    overview = client.get("/overview").json()
    assert (overview["history"], overview["waiting_for_review"], overview["pending"]) == (1000, 0, 0)
    assert sum(overview["outcomes"].values()) == 0
    assert client.get("/approval-queue").json()["total"] == 0
    assert client.get("/audit-log").json()["decisions"] == []
    assert len(client.get("/purchase-orders").json()["purchase_orders"]) == 1
    decide_everything()
    assert count("decisions") == 1000  # the worker finds nothing to do


def test_audit_log_can_page_through_the_history(client):
    seen, path = [], "/audit-log?limit=100&history=true"
    page = client.get(path).json()["decisions"]
    while page:
        seen += page
        page = client.get(f"{path}&before={page[-1]['decision_id']}").json()["decisions"]
    assert [d["decision_id"] for d in seen] == list(range(-1, -1001, -1))
    assert {d["review"]["reviewer"] for d in seen} == {history.REVIEWER}
    assert all(d["decided_at"].startswith("2025-12") for d in seen)


def test_dry_run_on_the_history_counts_what_the_worker_would_decide(client, llm):
    """The numbers come from the dry run, and really deciding gives the same."""
    before = snapshot()
    rule = convert(sample.RULE["text"], RecordedProvider())
    llm.answers.append(rule_answer(rule.model_dump(mode="json")))
    created = client.post("/rules", json={**sample.RULE, "written_by": "Ravi"}).json()
    path = f"/rules/{created['rule_id']}/versions/1"
    client.post("/acknowledgments", content=sample.acknowledgment(sample.date.today()),
                headers={"X-Message-ID": "ACK-1"})
    summary = client.post(f"{path}/dry-run?history=true").json()
    assert summary["total"] == 1000  # not the three lines of ACK-1
    assert {c["from"] for c in summary["changes"]} == {"human_approval"}
    assert snapshot() == before

    orders, replies, _ = history.generate(history.COUNT, history.SEED)
    same = sum(all(reply[field] == value for field, value in order.items())
               for order, reply in zip(orders, replies, strict=True))
    assert summary["accepted"] == {
        "exact": same, "changed": summary["counts"]["auto_accept"] - same}
    assert same > 0 and summary["accepted"]["changed"] > 0
    first = summary["samples"]["auto_accept"][0]["differences"]
    assert first["delay_days"] > 0  # samples with a change come first

    client.post(f"{path}/approve", json={"approved_by": "Asha"})
    client.post(f"{path}/activate")
    from app.fake_data import load
    load(orders, [{**reply, "message_id": f"AGAIN-{i}"} for i, reply in enumerate(replies)])
    decide_everything()
    decided = Counter(row["outcome"] for row in query(
        "SELECT outcome FROM decisions d JOIN replies r ON r.id = d.reply_id "
        "WHERE r.message_id LIKE 'AGAIN-%'"))
    assert {k: v for k, v in summary["counts"].items() if v} == dict(decided)


def test_reset_keeps_the_history_and_removes_the_rest(client, activate_rule):
    before = snapshot()
    activate_rule(RULE)
    client.post("/orders", json={"order_id": "X", "item": "a", "quantity": 1,
                                 "unit_price": "1", "delivery_date": "2027-01-01"})
    client.post("/acknowledgments", content=sample.acknowledgment(sample.date.today()),
                headers={"X-Message-ID": "ACK-1"})
    decide_everything()
    start_clean()
    assert snapshot() == before
    assert (count("orders"), count("rules"), count("ack_messages")) == (1003, 0, 0)


def test_visitors_cannot_change_the_history(client):
    review = {"action": "reject", "reviewer": "Eve"}
    assert client.post("/decisions/-5/review", json=review).status_code == 422
    assert client.post("/failed-replies/-5/retry").status_code == 422
