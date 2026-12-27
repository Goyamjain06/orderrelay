"""Work out what each acknowledged line means. Pure: no database.

A line either becomes a plain reply (item, quantity, price, date), which the
rule engine then judges, or gets a preset result with a reason. When the
message is unclear, the preset result is always human_approval.
"""

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from app.ack_xml import AckLine, AckMessage
from app.schemas import INT4_MAX

# The code lists from the documentation, by what they mean.
HEADER_CODES = {
    "accept": {"ACCEPT", "AT", "AC", "AD", "AE", "AH", "AK", "AP"},
    "reject": {"REJECT", "RD", "RF", "RJ", "RN", "RO", "RV"},
    "change": {"CHANGE", "CE"},
}
LINE_CODES = {
    "accept": {"ACCEPT", "IA", "AA", "AC", "AR", "SP"},
    "reject": {"REJECT", "IR", "RD", "RF", "RJ", "RN", "RO", "RV", "ID",
               "R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8"},
    "line_change": {"LINECHANGE", "IC"},
    "price_change": {"PRICECHANGE", "IP"},
    "quantity_change": {"QUANTITYCHANGE", "IQ"},
    "reschedule": {"RESCHEDULE", "DR"},
    "item_substitution": {"ITEMSUBSTITUTION", "IS"},
    "item_hold": {"HOLD", "IH", "IE", "IF", "IW"},
    "backorder": {"BACKORDER", "IB"},
    "partial_backorder": {"PARTIALBACKORDER", "BP"},
}
QUANTITY, PRICE, DELIVERY = "OrderQuantity", "UnitPriceAmount", "PromisedDeliveryDate"
# What a code may change. Anything else in its segment must equal the PO.
MAY_CHANGE = {
    "accept": {DELIVERY},  # V2: an accepted line may carry a new date
    "line_change": {QUANTITY, PRICE, DELIVERY},
    "price_change": {PRICE},
    "quantity_change": {QUANTITY},
    "reschedule": {DELIVERY},
}


@dataclass(frozen=True)
class PlannedLine:
    line_number: str | None  # as the supplier wrote it
    acknowledgments: list[dict[str, str]]
    values: dict[str, Any] | None = None  # for the engine
    outcome: str | None = None  # preset: the engine is not asked
    reason: str | None = None
    detail: str | None = None  # the reason in words


class _Preset(Exception):
    def __init__(self, reason: str, detail: str, outcome: str = "human_approval"):
        self.outcome, self.reason, self.detail = outcome, reason, detail


def plan(message: AckMessage, po_lines: Mapping[int, Mapping[str, Any]]) -> list[PlannedLine]:
    """`po_lines` holds the ordered lines by number; empty if the PO is unknown."""
    header = _meaning(HEADER_CODES, message.header_code)
    lines = list(message.lines)
    if header == "reject":  # it rejects the whole PO, listed lines or not
        listed = {_number(line) for line in lines}
        lines += [AckLine({"LineNumber": str(number)}) for number in sorted(po_lines)
                  if number not in listed]
    if not lines:
        reason, detail = ("no_lines", "The message has no lines") if po_lines else (
            "unknown_order", f"Unknown PO {message.po_number}")
        return [PlannedLine(None, [], None, "human_approval", reason, detail)]

    seen = Counter(_number(line) for line in lines)
    no_change = all(
        _meaning(LINE_CODES, ack.get("AcknowledgmentCode")) in ("accept", "reject")
        for line in lines for ack in line.acknowledgments
    )
    planned = []
    for line in lines:
        name = line.fields.get("LineNumber")
        try:
            values = _judge(message, header, line, po_lines, seen, no_change)
            planned.append(PlannedLine(name, line.acknowledgments, values))
        except _Preset as p:
            planned.append(PlannedLine(
                name, line.acknowledgments, None, p.outcome, p.reason, p.detail))
    return planned


def _judge(message, header, line, po_lines, seen, no_change) -> dict[str, Any]:
    """The values for the engine, or a _Preset."""
    if not po_lines:
        raise _Preset("unknown_order", f"Unknown PO {message.po_number}")
    number = _number(line)
    if number not in po_lines:
        raise _Preset("unknown_order",
                      f"The PO has no line {line.fields.get('LineNumber', '(no number)')}")
    if seen[number] > 1:
        raise _Preset("conflicting_message", f"Line {number} appears more than once")
    if line.problem:
        raise _Preset("unreadable_line", line.problem)
    if header is None:
        raise _Preset("unknown_code", _bad_code("header", message.header_code))

    meanings = _line_meanings(header, line)
    if header == "reject" or "reject" in meanings:
        if meanings - {"reject"}:
            raise _Preset("conflicting_message", "Both a rejection and another answer")
        reasons = [ack["AcknowledgmentReason"] for ack in line.acknowledgments
                   if "AcknowledgmentReason" in ack]
        why = "; ".join(reasons) or message.header_reason
        raise _Preset("supplier_rejected", why or "No reason given", outcome="reject")
    if header == "change" and no_change:
        raise _Preset("conflicting_message", "The header says change, but no line has one")

    _need_a_person(meanings, line)
    return _proposal(line, po_lines[number])


def _line_meanings(header: str, line: AckLine) -> set[str]:
    codes = [ack.get("AcknowledgmentCode") for ack in line.acknowledgments]
    if not codes and header != "reject":
        raise _Preset("unknown_code", _bad_code("line", None))
    for code in codes:
        if _meaning(LINE_CODES, code) is None:
            raise _Preset("unknown_code", _bad_code("line", code))
    meanings = [_meaning(LINE_CODES, code) for code in codes]
    if len(set(meanings)) < len(meanings):
        raise _Preset("conflicting_message", "The same kind of code appears twice")
    return set(meanings)


def _need_a_person(meanings: set[str], line: AckLine) -> None:
    """Changes that are more than a new price, quantity or date."""
    if "partial_backorder" in meanings or (
        # The documentation also allows a backorder code with a quantity.
        "backorder" in meanings
        and any(QUANTITY in ack for ack in line.acknowledgments)
    ):
        raise _Preset("partial_backorder", "Part of the quantity is on backorder")
    for meaning, detail in (
        ("backorder", "The line is on backorder"),
        ("item_hold", "The supplier has put the line on hold"),
        ("item_substitution", "The supplier offers a different item"),
    ):
        if meaning in meanings:
            raise _Preset(meaning, detail)
    if "accept" in meanings and len(meanings) > 1:
        raise _Preset("conflicting_message", "Both accepted and changed")


def _proposal(line: AckLine, ordered: Mapping[str, Any]) -> dict[str, Any]:
    """Merge every change on the line into one set of values."""
    original = {QUANTITY: ordered["quantity"], PRICE: ordered["unit_price"],
                DELIVERY: ordered["delivery_date"]}
    # The outer values repeat the PO line. If they differ, the supplier may be
    # answering another version of the PO.
    _same_as_po(line.fields, ordered, "po_mismatch", "po_mismatch")
    for name in (QUANTITY, PRICE):
        if name in line.fields and _read(name, line.fields[name]) != original[name]:
            raise _Preset("po_mismatch", f"{name} {line.fields[name]} is not what the PO says")

    changes: dict[str, dict[str, Any]] = {}  # field -> meaning -> new value
    for ack in line.acknowledgments:
        meaning = _meaning(LINE_CODES, ack["AcknowledgmentCode"])
        for name in ("PromisedShipDate", "PromisedDate"):
            if name in ack:
                raise _Preset("unsupported_date",
                              f"{name} given, but orders only have a delivery date")
        _same_as_po(ack, ordered, "uom_change", "part_number_correction")
        given = {name: _read(name, ack[name]) for name in original if name in ack}
        if meaning != "accept" and not MAY_CHANGE[meaning] & given.keys():
            raise _Preset("unreadable_line", f"{ack['AcknowledgmentCode']} has no new value")
        for name, value in given.items():
            if name in MAY_CHANGE[meaning]:
                changes.setdefault(name, {})[meaning] = value
            elif value != original[name]:
                raise _Preset("conflicting_message",
                              f"{ack['AcknowledgmentCode']} also changes {name}")

    final = dict(original)
    for name, by_meaning in changes.items():
        if name == PRICE and "price_change" in by_meaning:
            final[name] = by_meaning["price_change"]  # documented: it wins
        elif len(set(by_meaning.values())) > 1:
            raise _Preset("conflicting_message", f"Two different values for {name}")
        else:
            final[name] = next(iter(by_meaning.values()))
    return {
        # A different item is the engine's own question, so it goes through.
        "item": line.fields.get("CustomerItemNumber", ordered["item"]),
        "quantity": final[QUANTITY],
        "unit_price": final[PRICE],
        "delivery_date": final[DELIVERY],
    }


def _same_as_po(fields, ordered, uom_reason: str, item_reason: str) -> None:
    for name, column, reason in (
        ("UnitOfMeasureCode", "uom", uom_reason),
        ("SupplierItemNumber", "supplier_item", item_reason),
    ):
        if name in fields and fields[name] != ordered[column]:
            raise _Preset(reason, f"{name} is {fields[name]}, the PO says {ordered[column]}")


def _read(name: str, value: str) -> int | Decimal | date:
    """Exact or not at all: nothing is rounded."""
    if name == DELIVERY:
        try:
            if re.match(r"\d{4}-\d{2}-\d{2}(T|$)", value, re.ASCII):
                datetime.fromisoformat(value)
                return date.fromisoformat(value[:10])  # the date as written
        except ValueError:
            pass
        raise _Preset("unreadable_line", f"{name} {value} is not a valid date")
    if not re.fullmatch(r"\d{1,20}(\.\d{1,20})?", value, re.ASCII):
        raise _Preset("unreadable_line", f"{name} {value} is not a valid number")
    number = Decimal(value)
    if name == QUANTITY:
        if number != int(number) or not 0 < number <= INT4_MAX:
            raise _Preset("unreadable_line", f"{name} {value} is not a whole number above 0")
        return int(number)
    cents = number.quantize(Decimal("0.01"))
    if cents != number or number >= 10**12:
        raise _Preset("unreadable_line", f"{name} {value} does not fit 2 decimals")
    return cents


def _number(line: AckLine) -> int | str | None:
    value = line.fields.get("LineNumber")
    return int(value) if value and re.fullmatch(r"\d{1,9}", value, re.ASCII) else value


def _meaning(codes: Mapping[str, set[str]], code: str | None) -> str | None:
    return next((meaning for meaning, values in codes.items() if code in values), None)


def _bad_code(where: str, code: str | None) -> str:
    return f"Unknown {where} code {code}" if code else f"The {where} has no code"
