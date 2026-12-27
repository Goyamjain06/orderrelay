import threading

import pytest
from sqlalchemy import text

from app import ack_api
from app.db import engine
from tests.ack_examples import PO, PO_JSON, RULE, SAMPLE_XML, ack, line, message
from tests.helpers import assert_each_reply_decided_once, count, decide_everything, query


@pytest.fixture
def po(client):
    assert client.post("/purchase-orders", json=PO_JSON).status_code == 201


def send(client, xml=SAMPLE_XML, message_id="ACK-1"):
    return client.post("/acknowledgments", content=xml, headers={
        "X-Message-ID": message_id, "Content-Type": "application/xml"})


def latest(client):
    po = client.get(f"/purchase-orders/{PO}").json()
    return {**po, **po["messages"][0]}


def test_one_po_with_mixed_results(client, po, activate_rule):
    rule_id = activate_rule(RULE)
    response = send(client)
    assert (response.status_code, response.json()["lines"]) == (201, 3)
    decide_everything()

    result = latest(client)
    assert [(x["line_number"], x["outcome"], x["reason"], x["rule_id"], x["rule_version"])
            for x in result["lines"]] == [
        ("1", "auto_accept", "rule_matched", rule_id, 1),
        ("2", "human_approval", "rule_matched", rule_id, 1),
        ("3", "reject", "rule_matched", rule_id, 1),
    ]
    assert result["not_acknowledged"] == []
    cost = result["lines"][2]["cost_impact"]
    assert (cost["quantity_changed"], cost["ordered_total"], cost["new_total"]) == (
        True, "900000.00", "540000.00")
    assert_each_reply_decided_once(["ACK-1#1", "ACK-1#2", "ACK-1#3"])


def test_change_order_preview(client, po, activate_rule):
    activate_rule(RULE)
    send(client)
    assert latest(client)["change_order"] is None  # nothing decided yet
    decide_everything()

    line_1 = {
        "LineNumber": "1", "ChangeReason": "Faster carrier found", "Action": "CHANGE",
        "PurchaseOrderEntrySchedule": {
            "PromisedDeliveryDate": "2027-02-03", "ChangeReason": "Faster carrier found",
            "Action": "CHANGE"},
    }
    result = latest(client)
    assert result["change_order"] == {
        "label": "Preview, not connected to an ERP",
        "filled_in_by_erp": ["SoldToLegalEntityId", "ScheduleNumber"],
        "cost_impact": [{"line_number": "1", "quantity": 100, "quantity_changed": False,
                         "ordered_total": "5000000.00", "new_total": "5000000.00",
                         "change": "0.00"}],
        "changePurchaseOrder": {
            "OrderNumber": PO, "SupplierOrderNumber": "SO-88120",
            "ChangeOrderDescription": "Supplier changes",
            "ChangeOrderInitiatingParty": "SUPPLIER",
            "PurchaseOrderEntryLine": [line_1],
        },
    }
    # A person approves line 2, so its price joins the preview.
    client.post(f"/decisions/{result['lines'][1]['decision_id']}/review",
                json={"action": "approve", "reviewer": "Asha"})
    change_order = latest(client)["change_order"]
    assert [(c["line_number"], c["change"]) for c in change_order["cost_impact"]] == [
        ("1", "0.00"), ("2", "56000.00")]
    entries = change_order["changePurchaseOrder"]["PurchaseOrderEntryLine"]
    assert entries == [line_1, {"LineNumber": "2", "Price": "8560.00",
                                "ChangeReason": "Component cost increase", "Action": "CHANGE"}]


def test_no_preview_for_unchanged_rejected_or_special_lines(client, po, activate_rule):
    activate_rule(RULE)
    send(client, message(line(ack("ACCEPT"), number=1), line(ack("HOLD"), number=2),
                         line(ack("REJECT"), number=3)))
    decide_everything()
    lines = latest(client)["lines"]
    assert [x["outcome"] for x in lines] == ["auto_accept", "human_approval", "reject"]
    client.post(f"/decisions/{lines[1]['decision_id']}/review",
                json={"action": "approve", "reviewer": "Asha"})
    assert latest(client)["change_order"] is None


def test_no_rule_can_change_a_preset_result(client, po, flow):
    anything = {"clauses": [{"id": "any", "outcome": "auto_accept", "conditions": [
        {"field": field, "operator": "gte", "value": value} for field, value in
        (("days_late", 0), ("units_short", 0), ("price_increase_percent", "0"))]}]}
    send(client, message(line(ack("BACKORDER"), number=1), line(ack("REJECT"), number=2)), "OLD")
    key = flow.create(anything)
    assert flow.all_steps(key)["counts"] == {
        "auto_accept": 0, "reject": 1, "human_approval": 1}
    decide_everything()
    assert [(d["outcome"], d["reason"]) for d in
            query("SELECT outcome, reason FROM decisions ORDER BY id")] == [
        ("human_approval", "backorder"), ("reject", "supplier_rejected")]
    audit = query("SELECT rule_id, matched_rules, differences FROM audit_log ORDER BY id")
    assert [dict(a) for a in audit] == [{"rule_id": None, "matched_rules": [], "differences": {
        "order_found": True, "compared": False}}] * 2
    card = client.get("/approval-queue").json()["decisions"][0]
    assert card["reply"]["unit_price"] is None
    assert card["acknowledgments"] == [{"AcknowledgmentCode": "BACKORDER"}]
    assert card["detail"] == "The line is on backorder"


def test_dry_run_counts_stored_lines(client, po, flow):
    send(client)
    decide_everything()  # no rule yet: all three need a person
    assert flow.dry_run(flow.create(RULE)).json()["counts"] == {
        "auto_accept": 1, "reject": 1, "human_approval": 1}


def test_duplicate_creates_nothing(client, po):
    send(client)
    tables = ("ack_messages", "ack_lines", "replies")
    before = [count(t) for t in tables]
    again = send(client)
    assert (again.status_code, again.json()["result"], again.json()["content_mismatch"]) == (
        200, "duplicate", False)
    other = send(client, message(line(ack("ACCEPT"))))
    assert (other.status_code, other.json()["content_mismatch"]) == (200, True)
    assert [count(t) for t in tables] == before == [1, 3, 3]


def test_same_message_sent_at_the_same_time(client, po):
    start, codes = threading.Barrier(5), []

    def go():
        start.wait()
        codes.append(send(client).status_code)

    threads = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [200] * 4 + [201]
    assert (count("ack_messages"), count("replies")) == (1, 3)


def test_all_lines_or_nothing(client, po, monkeypatch):
    real = ack_api._save_line

    def fail_on_the_third(*args):
        if args[4] == 3:
            raise RuntimeError("power cut")
        real(*args)

    monkeypatch.setattr(ack_api, "_save_line", fail_on_the_third)
    with pytest.raises(RuntimeError):
        send(client)
    assert [count(t) for t in ("ack_messages", "ack_lines", "replies")] == [0, 0, 0]
    monkeypatch.undo()
    assert send(client).status_code == 201  # sending it again works


def test_id_already_used_by_another_reply_is_refused_not_lost(client, po):
    client.post("/replies", json={"message_id": "ACK-1#2", "order_id": "X", "item": "a",
                                  "quantity": 1, "unit_price": "1", "delivery_date": "2027-01-01"})
    assert send(client).status_code == 409
    assert (count("ack_messages"), count("replies")) == (0, 1)


def test_unknown_po_and_missing_lines(client, po):
    send(client, message(line(ack("ACCEPT")), po="NOPE"), "A")
    send(client, message(line(ack("ACCEPT"), number=2)), "B")
    decide_everything()
    assert query("SELECT reason FROM decisions ORDER BY id")[0]["reason"] == "unknown_order"
    assert latest(client)["not_acknowledged"] == [1, 3]


@pytest.mark.parametrize("body, status", [
    (b"<a>", 422), (b"<!DOCTYPE a>" + SAMPLE_XML[38:], 422), (b" " * 1_000_001, 413)])
def test_refused_messages_store_nothing(client, body, status):
    assert send(client, body).status_code == status
    assert count("ack_messages") == 0


def test_message_id_is_required(client):
    assert client.post("/acknowledgments", content=SAMPLE_XML).status_code == 422
    assert send(client, message_id="x" * 201).status_code == 422


def test_raw_message_is_kept_exactly(client, po):
    send(client)
    ack_id = latest(client)["id"]
    raw = client.get(f"/acknowledgments/{ack_id}/raw")
    assert raw.content == SAMPLE_XML
    assert raw.headers["content-type"].startswith("text/plain")
    assert client.get(f"/acknowledgments/{ack_id}").json()["xml"] == SAMPLE_XML.decode()
    assert client.get("/acknowledgments/999/raw").status_code == 404


def test_purchase_orders(client, po):
    assert client.post("/purchase-orders", json=PO_JSON).status_code == 409
    twice = {**PO_JSON, "po_number": "P2", "lines": [PO_JSON["lines"][0]] * 2}
    assert client.post("/purchase-orders", json=twice).status_code == 422
    assert client.get("/purchase-orders/NOPE").status_code == 404
    client.post("/purchase-orders", json={**PO_JSON, "po_number": "A/B 1"})
    assert client.get("/purchase-orders/A%2FB%201").json()["po_number"] == "A/B 1"
    assert client.get("/purchase-orders").json()["purchase_orders"][1] == {
        "po_number": PO, "lines": 3, "messages": 0}


def test_database_refuses_a_reply_with_nothing_to_compare(client):
    with pytest.raises(Exception, match="comparable_or_preset"), engine.begin() as conn:
        conn.execute(text("INSERT INTO replies (message_id, order_id) VALUES ('a', 'b')"))
