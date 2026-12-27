"""A supplier answers again: the newest received answer for a line is current."""

import threading
import time

import pytest
from sqlalchemy import text

from app import ack_api
from app.db import engine
from app.worker import process_next
from tests.ack_examples import PO, PO_JSON, RULE, ack, line, message
from tests.helpers import count, decide_everything, query

LATE = "PromisedDeliveryDate"


@pytest.fixture(autouse=True)
def po(client):
    assert client.post("/purchase-orders", json=PO_JSON).status_code == 201


def send(client, message_id, *lines, **options):
    response = client.post("/acknowledgments", content=message(*lines, **options),
                           headers={"X-Message-ID": message_id})
    assert response.status_code == 201, response.text


def price(value, number=1):
    return line(ack("PRICECHANGE", UnitPriceAmount=value), number=number)


def late(day, number=1):
    return line(ack("RESCHEDULE", **{LATE: f"2027-02-{day:02}"}), number=number)


def show(client):
    return client.get(f"/purchase-orders/{PO}").json()


def lines(client):
    """{message ID: its lines}"""
    return {m["message_id"]: m["lines"] for m in show(client)["messages"]}


def queue(client):
    data = client.get("/approval-queue").json()
    assert data["total"] == len(data["decisions"])
    assert data["total"] == client.get("/overview").json()["waiting_for_review"]
    return [d["message_id"] for d in data["decisions"]]


def review(client, decision_id, action="approve"):
    return client.post(f"/decisions/{decision_id}/review",
                       json={"action": action, "reviewer": "Asha"})


def history():
    return [query(f"SELECT * FROM {t} ORDER BY id")
            for t in ("decisions", "audit_log", "human_reviews")]


def test_older_unreviewed_answer_is_superseded(client):
    send(client, "A", price("51000"))
    decide_everything()
    before = history()
    [old] = lines(client)["A"]
    assert (old["superseded"], queue(client)) == (False, ["A#1"])

    send(client, "B", price("50500"))
    assert history() == before  # nothing old was touched
    decide_everything()
    assert queue(client) == ["B#1"]
    [old], [new] = lines(client)["A"], lines(client)["B"]
    assert (old["superseded"], old["replaced_by"]) == (True, "B")
    assert (new["superseded"], new["replaced_by"]) == (False, None)
    assert [old["outcome"], old["reason"]] == ["human_approval", "no_matching_rule"]

    for action in ("approve", "reject"):
        refused = review(client, old["decision_id"], action)
        assert refused.status_code == 409
        assert "B" in refused.json()["detail"]
    assert count("human_reviews") == 0
    assert review(client, new["decision_id"]).status_code == 201


def test_older_undecided_answer_is_never_decided(client):
    send(client, "A", price("51000"))
    send(client, "B", price("50500"))
    decide_everything()
    assert [r["status"] for r in query("SELECT status FROM replies ORDER BY id")] == [
        "superseded", "done"]
    assert [d["reply_id"] for d in query("SELECT reply_id FROM decisions")] == [
        query("SELECT id FROM replies WHERE message_id = 'B#1'")[0]["id"]]
    [old] = lines(client)["A"]
    assert (old["superseded"], old["outcome"]) == (True, None)


def test_failed_answer_leaves_the_failed_list(client):
    send(client, "A", price("51000"))
    with engine.begin() as conn:
        conn.execute(text("UPDATE replies SET status = 'failed', attempts = 3"))
    [failed] = client.get("/failed-replies").json()["replies"]
    send(client, "B", price("50500"))
    assert client.get("/failed-replies").json()["total"] == 0
    assert client.post(f"/failed-replies/{failed['id']}/retry").status_code == 409


def test_only_lines_in_the_newer_message_are_replaced(client):
    send(client, "A", price("51000", 1), price("8100", 2))
    decide_everything()
    send(client, "B", line(ack("HOLD"), number="01"))  # "01" is line 1
    decide_everything()
    assert [x["superseded"] for x in lines(client)["A"]] == [True, False]
    assert queue(client) == ["A#2", "B#1"]


def test_other_orders_and_unreadable_line_numbers_replace_nothing(client):
    send(client, "A", price("51000"))
    decide_everything()
    send(client, "B", line(ack("ACCEPT")), po="PO-1")
    send(client, "C", line(ack("ACCEPT"), number="one"))
    send(client, "D", line(ack("ACCEPT"), number="one"))
    decide_everything()
    assert queue(client) == ["A#1", "B#1", "C#1", "D#1"]


def test_both_copies_of_a_repeated_line_stay_current(client):
    send(client, "A", price("51000"), price("52000"))
    decide_everything()
    assert queue(client) == ["A#1", "A#2"]
    send(client, "B", price("50500"))
    decide_everything()
    assert queue(client) == ["B#1"]


def test_resending_an_old_message_does_not_make_it_newest(client):
    send(client, "A", price("51000"))
    send(client, "B", price("50500"))
    again = client.post("/acknowledgments", content=message(price("51000")),
                        headers={"X-Message-ID": "A"})
    assert again.json()["result"] == "duplicate"
    decide_everything()
    assert queue(client) == ["B#1"]


def entries(client):
    order = show(client)["change_order"]
    return order and [
        (e["LineNumber"], e.get("Price"),
         e.get("PurchaseOrderEntrySchedule", {}).get(LATE))
        for e in order["changePurchaseOrder"]["PurchaseOrderEntryLine"]]


def test_preview_uses_only_the_current_answer_of_each_line(client, activate_rule):
    activate_rule(RULE)
    send(client, "A", late(2, 1), late(3, 2))
    decide_everything()
    assert entries(client) == [("1", None, "2027-02-02"), ("2", None, "2027-02-03")]
    before = history()

    send(client, "B", late(4, 1))
    # B is not decided yet, and A no longer counts for line 1.
    assert entries(client) == [("2", None, "2027-02-03")]
    decide_everything()
    assert entries(client) == [("1", None, "2027-02-04"), ("2", None, "2027-02-03")]
    [old, _] = lines(client)["A"]
    # It was decided, so it keeps its result, but it is no longer current.
    assert (old["outcome"], old["superseded"], old["replaced_by"]) == (
        "auto_accept", False, "B")
    assert history()[0][:2] == before[0] and history()[1][:2] == before[1]

    send(client, "C", line(ack("ACCEPT"), number=1), line(ack("REJECT"), number=2))
    decide_everything()
    assert entries(client) is None  # as ordered, and rejected by the supplier


def test_reviewed_answer_keeps_its_review(client):
    send(client, "A", price("51000"))
    decide_everything()
    review(client, lines(client)["A"][0]["decision_id"])
    assert entries(client) == [("1", "51000.00", None)]
    before = history()
    send(client, "B", price("50500"))
    [old] = lines(client)["A"]
    assert (old["action"], old["superseded"], old["replaced_by"]) == ("approve", False, "B")
    assert history() == before
    assert entries(client) is None


def test_second_answer_is_compared_with_the_original_po(client, activate_rule):
    """Not with the 2 days that were already accepted."""
    activate_rule(RULE)
    send(client, "A", late(3))
    decide_everything()
    send(client, "B", late(5))
    decide_everything()
    [old], [new] = lines(client)["A"], lines(client)["B"]
    assert (old["differences"]["delay_days"], old["outcome"]) == (2, "auto_accept")
    assert (new["differences"]["delay_days"], new["outcome"]) == (4, "human_approval")


def in_background(action):
    result = []
    thread = threading.Thread(target=lambda: result.append(action()), daemon=True)
    thread.start()
    return thread, result


def test_review_waits_for_a_new_answer_that_is_being_saved(client, monkeypatch):
    send(client, "A", price("51000"))
    decide_everything()
    [old] = lines(client)["A"]
    saving, go_on, real = threading.Event(), threading.Event(), ack_api._save_line

    def pause(*args):
        real(*args)
        saving.set()
        assert go_on.wait(10)

    monkeypatch.setattr(ack_api, "_save_line", pause)
    sender, _ = in_background(lambda: send(client, "B", price("50500")))
    assert saving.wait(10)  # B is written but not committed
    reviewer, answers = in_background(lambda: review(client, old["decision_id"]))
    time.sleep(0.3)
    answered_too_early = list(answers)
    go_on.set()
    sender.join(10), reviewer.join(10)
    assert answered_too_early == []  # it must not approve A in this gap
    assert answers[0].status_code == 409
    assert (count("human_reviews"), lines(client)["A"][0]["superseded"]) == (0, True)


def test_review_and_new_answer_at_the_same_moment(client):
    """Either order is fine, but never an approval saved after the replacement."""
    for n in range(15):
        send(client, f"A{n}", price("51000"))
        decide_everything()
        [old] = lines(client)[f"A{n}"]
        start = threading.Barrier(2)

        def approve():
            start.wait()
            return review(client, old["decision_id"]).status_code

        def answer():
            start.wait()
            send(client, f"B{n}", price("50500"))

        reviewer, codes = in_background(approve)
        sender, _ = in_background(answer)
        reviewer.join(10), sender.join(10)
        [old] = lines(client)[f"A{n}"]
        assert (codes[0], old["action"], old["superseded"]) in [
            (201, "approve", False), (409, None, True)]
        if codes[0] == 201:
            [row] = query("""
                SELECT h.created_at < m.received_at AS review_first
                FROM human_reviews h, ack_messages m
                WHERE h.decision_id = :id AND m.message_id = :new
            """, id=old["decision_id"], new=f"B{n}")
            assert row["review_first"]


def test_worker_that_is_already_deciding_finishes_first(client, monkeypatch):
    from app import worker

    send(client, "A", price("51000"))
    deciding, go_on, real = threading.Event(), threading.Event(), worker._decide_and_save

    def pause(*args):
        deciding.set()
        assert go_on.wait(10)
        return real(*args)

    monkeypatch.setattr(worker, "_decide_and_save", pause)
    working, _ = in_background(process_next)
    assert deciding.wait(10)
    sender, _ = in_background(lambda: send(client, "B", price("50500")))
    time.sleep(0.2)
    go_on.set()
    working.join(10), sender.join(10)
    monkeypatch.undo()
    decide_everything()
    assert [r["status"] for r in query("SELECT status FROM replies ORDER BY id")] == ["done"] * 2
    assert queue(client) == ["B#1"]
