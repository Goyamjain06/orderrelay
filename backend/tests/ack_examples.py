"""The sample purchase order and small builders for acknowledgments."""

from datetime import date
from decimal import Decimal

from app import sample

TODAY = date(2027, 1, 2)  # so every line is due on 2027-02-01
FIRST_XML = sample.acknowledgment(TODAY).encode()  # line 1 is 5 days late
SAMPLE_XML = sample.acknowledgment(TODAY, revised=True).encode()  # 2 days late
PO, PO_JSON = sample.PO_NUMBER, sample.purchase_order(TODAY)

PO_LINES = {
    line["line_number"]: {**line, "unit_price": Decimal(line["unit_price"]),
                          "delivery_date": date(2027, 2, 1)}
    for line in PO_JSON["lines"]
}

# Accept up to 3 days late at the same price; above 5% dearer needs approval;
# reject more than 10 days late.
RULE = {"clauses": [
    {"id": "small_delay", "outcome": "auto_accept", "conditions": [
        {"field": "days_late", "operator": "lte", "value": 3},
        {"field": "price_increase_percent", "operator": "eq", "value": "0"}]},
    {"id": "big_price", "outcome": "human_approval", "conditions": [
        {"field": "price_increase_percent", "operator": "gt", "value": "5"}]},
    {"id": "long_delay", "outcome": "reject", "conditions": [
        {"field": "days_late", "operator": "gt", "value": 10}]},
]}


def tags(**fields):
    return "".join(f"<n1:{name}>{value}</n1:{name}>" for name, value in fields.items())


def ack(code=None, **fields):
    if code is not None:
        fields = {"AcknowledgmentCode": code, **fields}
    return f"<n1:Acknowledgments>{tags(**fields)}</n1:Acknowledgments>"


def line(*acks, number=1, **fields):
    return f"<n1:Lines>{tags(LineNumber=number, **fields)}{''.join(acks)}</n1:Lines>"


def message(*lines, header="ACCEPT", po=PO, extra=""):
    code = tags(AcknowledgmentCode=header) if header else ""
    return (
        '<n1:B2BPurchaseOrderAcknowledgment xmlns:n1="urn:orderrelay:sample">'
        f"{tags(OrderNumber=po)}{code}{extra}{''.join(lines)}"
        "</n1:B2BPurchaseOrderAcknowledgment>"
    ).encode()
