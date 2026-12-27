import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.db import engine
from app.main import app

REPLY = {
    "message_id": "MSG-1",
    "order_id": "ORD-1",
    "item": "laptop",
    "quantity": 80,
    "unit_price": "50500.00",
    "delivery_date": "2026-01-04",
}


def test_reply_is_saved_as_pending(client):
    response = client.post("/replies", json=REPLY)
    assert response.status_code == 201
    assert response.json() == {"message_id": "MSG-1", "result": "accepted"}

    saved = client.get("/replies/MSG-1").json()
    assert {key: saved[key] for key in REPLY} == REPLY
    assert (saved["status"], saved["attempts"]) == ("pending", 0)


def test_resending_a_message_changes_nothing(client, conn):
    client.post("/replies", json=REPLY)
    before = client.get("/replies/MSG-1").json()

    response = client.post("/replies", json=REPLY)

    assert response.status_code == 200
    assert response.json()["result"] == "duplicate"
    assert client.get("/replies/MSG-1").json() == before
    assert conn.execute(text("SELECT count(*) FROM replies")).scalar_one() == 1


def test_no_success_if_the_commit_fails(conn):
    """The API must never acknowledge a reply that Postgres did not keep."""

    def fail(_connection):
        raise RuntimeError("commit failed")

    event.listen(engine, "commit", fail)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            assert client.post("/replies", json=REPLY).status_code == 500
    finally:
        event.remove(engine, "commit", fail)
    assert conn.execute(text("SELECT count(*) FROM replies")).scalar_one() == 0


def test_unknown_reply_returns_404(client):
    assert client.get("/replies/NOPE").status_code == 404


def test_zero_quantity_is_a_valid_reply(client):
    """A supplier may answer that nothing is available."""
    assert client.post("/replies", json={**REPLY, "quantity": 0}).status_code == 201


@pytest.mark.parametrize(
    "field, bad_value",
    [("unit_price", 50500.5), ("unit_price", "-1"), ("quantity", -1), ("message_id", "")],
)
def test_bad_reply_is_refused(client, field, bad_value):
    assert client.post("/replies", json={**REPLY, field: bad_value}).status_code == 422
