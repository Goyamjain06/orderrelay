import app.worker as worker
from app.fake_data import load
from tests.helpers import assert_each_reply_decided_once
from tests.test_retry import bad_messages, reply_row, skip_backoff  # noqa: F401
from tests.test_worker import ORDER, REPLY


def use_up_all_attempts():
    for _ in range(3):
        worker.process_next()
        skip_backoff()


def test_failed_reply_is_listed_and_healthy_ones_are_not(client, bad_messages):  # noqa: F811
    bad_messages[0].add("MSG-1")
    load([ORDER], [REPLY, {**REPLY, "message_id": "MSG-2"}])
    assert client.get("/failed-replies").json() == {"total": 0, "replies": []}

    while worker.process_next():
        skip_backoff()

    failed = client.get("/failed-replies").json()
    assert failed["total"] == 1
    row = failed["replies"][0]
    assert (row["message_id"], row["attempts"]) == ("MSG-1", 3)
    assert row["last_error"] == "RuntimeError: broken reply"
    assert row["unit_price"] == "50500.00"


def test_manual_retry_resets_the_reply_and_it_can_succeed(client, bad_messages):  # noqa: F811
    bad, tried = bad_messages
    bad.add("MSG-1")
    load([ORDER], [REPLY])
    use_up_all_attempts()
    reply_id = client.get("/failed-replies").json()["replies"][0]["id"]

    response = client.post(f"/failed-replies/{reply_id}/retry")

    assert response.status_code == 200
    assert (reply_row()["status"], reply_row()["attempts"]) == ("pending", 0)
    assert client.get("/failed-replies").json()["total"] == 0

    bad.clear()  # the cause has been fixed
    worker.process_next()
    assert_each_reply_decided_once(["MSG-1"])


def test_manual_retry_gives_three_fresh_attempts(client, bad_messages):  # noqa: F811
    bad, tried = bad_messages
    bad.add("MSG-1")
    load([ORDER], [REPLY])
    use_up_all_attempts()
    client.post("/failed-replies/1/retry")
    use_up_all_attempts()
    assert worker.process_next() is False
    assert tried == ["MSG-1"] * 6
    assert reply_row()["status"] == "failed"


def test_only_failed_replies_can_be_retried(client):
    load([ORDER], [REPLY])
    assert client.post("/failed-replies/1/retry").status_code == 409  # pending
    worker.process_next()
    assert client.post("/failed-replies/1/retry").status_code == 409  # done
    assert client.post("/failed-replies/999/retry").status_code == 409  # unknown
    assert_each_reply_decided_once(["MSG-1"])
