"""Read a purchase order acknowledgment in XML. Pure: no database.

Element names follow Oracle's public documentation for the "Oracle Purchase
Order Acknowledgment Inbound Transformation V2" (links in the README). This
module only reads; ack_plan.py decides what each line means.
"""

from dataclasses import dataclass, field
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

MAX_BYTES = 1_000_000
MAX_LINES = 1_000
MAX_TEXT = 200

ROOT = "B2BPurchaseOrderAcknowledgment"
WRAPPER = "B2BPurchaseOrderAcknowledgmentMessage"
LINE_FIELDS = {
    "LineNumber", "SupplierItemNumber", "CustomerItemNumber", "OrderQuantity",
    "UnitOfMeasureCode", "UnitPriceAmount",
}
ACK_FIELDS = {
    "AcknowledgmentCode", "AcknowledgmentReason", "SupplierItemNumber",
    "OrderQuantity", "UnitOfMeasureCode", "UnitPriceAmount",
    "PromisedDate", "PromisedDeliveryDate", "PromisedShipDate",
}


class BadMessage(ValueError):
    """Not an acknowledgment we can store. Nothing is saved."""


@dataclass
class AckLine:
    """Values are the supplier's own text; nothing is converted here."""

    fields: dict[str, str] = field(default_factory=dict)  # repeats the PO line
    acknowledgments: list[dict[str, str]] = field(default_factory=list)
    problem: str | None = None  # why the line cannot be trusted


@dataclass
class AckMessage:
    po_number: str
    header_code: str | None
    header_reason: str | None
    supplier_order_number: str | None
    lines: list[AckLine]


def read_ack(xml: bytes) -> AckMessage:
    if len(xml) > MAX_BYTES:
        raise BadMessage(f"The message is larger than {MAX_BYTES:,} bytes")
    try:
        # Refusing every DOCTYPE also rules out entities, internal or external.
        root = fromstring(xml, forbid_dtd=True)
    except DefusedXmlException:
        raise BadMessage("DOCTYPE and entities are not allowed") from None
    except (ParseError, ValueError, LookupError) as error:
        raise BadMessage(f"This is not valid XML: {error}") from None

    if _name(root) == WRAPPER:
        orders = [child for child in root if _name(child) == ROOT]
        if len(orders) != 1:
            raise BadMessage(f"Expected exactly one {ROOT}, found {len(orders)}")
        root = orders[0]
    if _name(root) != ROOT:
        raise BadMessage(f"Expected {ROOT}, found {_name(root)[:MAX_TEXT]}")

    lines = [_read_line(child) for child in root if _name(child) == "Lines"]
    if len(lines) > MAX_LINES:
        raise BadMessage(f"The message has more than {MAX_LINES:,} lines")
    po_number = _header(root, "OrderNumber")
    if po_number is None:
        raise BadMessage("OrderNumber is missing")
    return AckMessage(
        po_number=po_number,
        header_code=_header(root, "AcknowledgmentCode"),
        header_reason=_header(root, "AcknowledgmentReason"),
        supplier_order_number=_header(root, "SupplierOrderNumber"),
        lines=lines,
    )


def _name(element: Element) -> str:
    """Without the namespace: the documented samples do not show which one."""
    return element.tag.rpartition("}")[2]


def _header(root: Element, name: str) -> str | None:
    found = [child for child in root if _name(child) == name]
    if len(found) > 1:
        raise BadMessage(f"{name} appears more than once in the header")
    value = (found[0].text or "").strip() if found else ""
    if len(value) > MAX_TEXT:
        raise BadMessage(f"{name} is longer than {MAX_TEXT} characters")
    return value or None


def _read_line(element: Element) -> AckLine:
    line = AckLine()
    values = []
    for child in element:
        if _name(child) == "Acknowledgments":
            acknowledgment, problem = _read_fields(child, ACK_FIELDS)
            line.acknowledgments.append(acknowledgment)
            line.problem = line.problem or problem
        else:
            values.append(child)
    line.fields, problem = _read_fields(values, LINE_FIELDS)
    line.problem = line.problem or problem
    return line


def _read_fields(elements, known: set[str]) -> tuple[dict[str, str], str | None]:
    """An unexpected field is never ignored: it may change the meaning."""
    fields, problem = {}, None
    for element in elements:
        name, value = _name(element), (element.text or "").strip()
        if name not in known or len(element):
            problem = problem or f"Unexpected field {name[:MAX_TEXT]}"
        elif name in fields:
            problem = problem or f"{name} appears more than once"
        elif len(value) > MAX_TEXT:
            problem = problem or f"{name} is longer than {MAX_TEXT} characters"
        elif value:
            fields[name] = value
    return fields, problem
