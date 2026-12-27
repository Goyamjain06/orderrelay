"""Reading and planning are pure, so these tests need no database."""

from datetime import date
from decimal import Decimal

import pytest

from app.ack_plan import LINE_CODES, plan
from app.ack_xml import MAX_BYTES, MAX_LINES, BadMessage, read_ack
from tests.ack_examples import PO_LINES, SAMPLE_XML, ack, line, message

DATE = "PromisedDeliveryDate"


def planned(xml, po_lines=PO_LINES):
    return plan(read_ack(xml), po_lines)


def one(*acks, header="ACCEPT", **fields):
    [result] = planned(message(line(*acks, **fields), header=header))
    return result


def values(result):
    assert result.outcome is None, result
    return (result.values["quantity"], result.values["unit_price"],
            result.values["delivery_date"])


def test_sample_message():
    lines = planned(SAMPLE_XML)
    assert [values(x) for x in lines] == [
        (100, Decimal("50000.00"), date(2027, 2, 3)),
        (100, Decimal("8560.00"), date(2027, 2, 1)),
        (30, Decimal("18000.00"), date(2027, 2, 15)),  # two changes, one proposal
    ]
    assert [len(x.acknowledgments) for x in lines] == [1, 1, 2]


@pytest.mark.parametrize("code", sorted(LINE_CODES["accept"]))
def test_accept_means_as_ordered(code):
    assert values(one(ack(code))) == (100, Decimal("50000.00"), date(2027, 2, 1))


def test_accept_with_a_new_date_is_a_date_change():
    result = one(ack("ACCEPT", **{DATE: "2027-02-20T09:30:47Z"}))
    assert values(result)[2] == date(2027, 2, 20)


@pytest.mark.parametrize("code, fields, expected", [
    ("LINECHANGE", {"OrderQuantity": "80.0", "UnitPriceAmount": "50500.10", DATE: "2027-02-04"},
     (80, Decimal("50500.10"), date(2027, 2, 4))),
    ("IC", {"UnitPriceAmount": "50000"}, (100, Decimal("50000.00"), date(2027, 2, 1))),
    ("PRICECHANGE", {"UnitPriceAmount": "9.70"}, (100, Decimal("9.70"), date(2027, 2, 1))),
    ("IQ", {"OrderQuantity": "7"}, (7, Decimal("50000.00"), date(2027, 2, 1))),
    ("DR", {DATE: "2027-01-30T23:59:59-07:00"}, (100, Decimal("50000.00"), date(2027, 1, 30))),
])
def test_changes(code, fields, expected):
    assert values(one(ack(code, **fields))) == expected


def test_price_change_wins_over_line_change():
    """Documented under Line Changes: "the UnitPriceAmount with the linePriceChange
    takes precedence and is mapped". The order in the message does not matter."""
    line_change = ack("LINECHANGE", UnitPriceAmount="50100", OrderQuantity="90")
    price_change = ack("PRICECHANGE", UnitPriceAmount="50200")
    for acks in ((line_change, price_change), (price_change, line_change)):
        assert values(one(*acks)) == (90, Decimal("50200.00"), date(2027, 2, 1))


@pytest.mark.parametrize("code", sorted(LINE_CODES["reject"]))
def test_supplier_rejects_a_line(code):
    result = one(ack(code, AcknowledgmentReason="Discontinued"))
    assert (result.outcome, result.reason, result.detail) == (
        "reject", "supplier_rejected", "Discontinued")


def test_header_reject_covers_every_line_of_the_po():
    results = planned(message(line(ack("REJECT"), number="01"), header="RJ"))
    assert [(x.line_number, x.outcome, x.reason) for x in results] == [
        ("01", "reject", "supplier_rejected"), ("2", "reject", "supplier_rejected"),
        ("3", "reject", "supplier_rejected")]


@pytest.mark.parametrize("acks, reason", [
    ([ack("BACKORDER", **{DATE: "2027-03-01"})], "backorder"),
    ([ack("IB", OrderQuantity=20)], "partial_backorder"),
    ([ack("IB", OrderQuantity=20), ack("ACCEPT", OrderQuantity=80)], "partial_backorder"),
    ([ack("BP", OrderQuantity=80)], "partial_backorder"),
    ([ack("HOLD")], "item_hold"),
    ([ack("ITEMSUBSTITUTION", SupplierItemNumber="X")], "item_substitution"),
    ([ack("LINECHANGE", UnitOfMeasureCode="BX")], "uom_change"),
    ([ack("LINECHANGE", SupplierItemNumber="NW-9")], "part_number_correction"),
    ([ack("LINECHANGE", UnitOfMeasureCode="BX", UnitPriceAmount=1)], "uom_change"),
    ([ack("ZZ")], "unknown_code"),
    ([ack("accept")], "unknown_code"),
    ([ack()], "unknown_code"),
    ([], "unknown_code"),
    ([ack("ACCEPT"), ack("IA")], "conflicting_message"),
    ([ack("ACCEPT"), ack("REJECT")], "conflicting_message"),
    ([ack("ACCEPT"), ack("IQ", OrderQuantity=5)], "conflicting_message"),
    ([ack("ACCEPT", OrderQuantity=80)], "conflicting_message"),
    ([ack("PRICECHANGE", UnitPriceAmount=1, OrderQuantity=80)], "conflicting_message"),
    ([ack("IC", OrderQuantity=5), ack("IQ", OrderQuantity=6)], "conflicting_message"),
    ([ack("RESCHEDULE", PromisedShipDate="2027-02-03")], "unsupported_date"),
    ([ack("ACCEPT", PromisedDate="2027-02-03")], "unsupported_date"),
    ([ack("LINECHANGE")], "unreadable_line"),
    ([ack("PRICECHANGE")], "unreadable_line"),
    ([ack("ACCEPT", Surcharge=5)], "unreadable_line"),
    ([ack("ACCEPT", Schedules="<n1:LineNumber>1</n1:LineNumber>")], "unreadable_line"),
])
def test_needs_a_person(acks, reason):
    result = one(*acks)
    assert (result.outcome, result.reason) == ("human_approval", reason)
    assert result.detail and result.values is None


@pytest.mark.parametrize("fields", [
    {"OrderQuantity": "7.5"}, {"OrderQuantity": "0"}, {"OrderQuantity": "-5"},
    {"OrderQuantity": "1,000"}, {"OrderQuantity": "99999999999"}, {"OrderQuantity": "٥"},
    {"UnitPriceAmount": "1.005"}, {"UnitPriceAmount": "NaN"}, {"UnitPriceAmount": "1e3"},
    {"UnitPriceAmount": "1000000000000"}, {"UnitPriceAmount": "9" * 21},
    {DATE: "2027-02-30"}, {DATE: "03/02/2027"}, {DATE: "20270203"}, {DATE: "2027-02-03Tnoon"},
])
def test_values_are_never_guessed_or_rounded(fields):
    assert one(ack("LINECHANGE", **fields)).reason == "unreadable_line"


@pytest.mark.parametrize("fields", [
    {"OrderQuantity": 90}, {"UnitPriceAmount": 1}, {"UnitOfMeasureCode": "BX"},
    {"SupplierItemNumber": "other"},
])
def test_line_that_repeats_another_version_of_the_po(fields):
    assert one(ack("ACCEPT"), **fields).reason == "po_mismatch"


def test_different_customer_item_is_left_to_the_engine():
    assert one(ack("ACCEPT"), CustomerItemNumber="PHONE").values["item"] == "PHONE"


@pytest.mark.parametrize("header", ["ZZ", None])
def test_bad_header_code(header):
    assert one(ack("ACCEPT"), header=header).reason == "unknown_code"


def test_header_contradicts_the_lines():
    assert one(ack("ACCEPT"), header="CHANGE").reason == "conflicting_message"
    results = planned(message(line(ack("ACCEPT")), header="REJECT"))
    assert [r.reason for r in results] == [
        "conflicting_message", "supplier_rejected", "supplier_rejected"]


def test_unknown_po_line_and_repeated_line():
    accept = ack("ACCEPT")
    assert planned(message(line(accept)), {})[0].reason == "unknown_order"
    assert planned(message(), {})[0].reason == "unknown_order"
    assert planned(message())[0].reason == "no_lines"
    results = planned(message(
        line(accept, number=1), line(accept, number="01"), line(accept, number=2),
        line(accept, number=9), line(accept, number="x")))
    assert [r.reason for r in results] == [
        "conflicting_message", "conflicting_message", None, "unknown_order", "unknown_order"]


def test_one_bad_line_does_not_spoil_the_others():
    results = planned(message(line(ack("ZZ"), number=1), line(ack("ACCEPT"), number=2)))
    assert [r.outcome for r in results] == ["human_approval", None]


def test_wrapper_and_any_namespace():
    inner = message(line(ack("ACCEPT"))).decode()
    wrapped = f"<B2BPurchaseOrderAcknowledgmentMessage>{inner}</B2BPurchaseOrderAcknowledgmentMessage>"
    assert read_ack(wrapped.encode()) == read_ack(inner.replace("urn:orderrelay:sample", "x").encode())


@pytest.mark.parametrize("xml, problem", [
    (b"", "not valid XML"),
    (b"<a>", "not valid XML"),
    (b"\xff\xfe\x00", "not valid XML"),
    (b'<?xml version="1.0" encoding="nope"?><a/>', "not valid XML"),
    (b"<Invoice/>", "Expected B2BPurchaseOrderAcknowledgment"),
    (message(po=""), "OrderNumber is missing"),
    (message(po="x" * 201), "OrderNumber is longer"),
    (message(extra="<n1:OrderNumber>2</n1:OrderNumber>"), "more than once"),
    (message(*["<n1:Lines/>"] * (MAX_LINES + 1)), "more than 1,000 lines"),
    (message(extra=" " * MAX_BYTES), "larger than"),
])
def test_refused_messages(xml, problem):
    with pytest.raises(BadMessage, match=problem):
        read_ack(xml)


@pytest.mark.parametrize("doctype", [
    '<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]>',
    '<!DOCTYPE a SYSTEM "http://127.0.0.1:9/x.dtd">',
    '<!DOCTYPE a [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;">]>',
    "<!DOCTYPE a>",
])
def test_doctype_and_entities_are_refused(doctype):
    with pytest.raises(BadMessage, match="not allowed"):
        read_ack(doctype.encode() + message(po="&x;" if "x SYSTEM" in doctype else "1"))
