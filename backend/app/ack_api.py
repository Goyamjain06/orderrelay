"""Purchase orders with lines, and the XML acknowledgments for them."""

import hashlib
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Request, Response
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from app.ack_plan import PlannedLine, plan
from app.ack_xml import MAX_BYTES, AckMessage, BadMessage, read_ack
from app.change_order import preview
from app.compare import compare
from app.db import engine
from app.newest_ack import REPLACED_BY, is_superseded, lock_po, supersede_undecided
from app.schemas import INT8_MAX, PurchaseOrderIn, Text, money_text
from app.why import load_clauses, why

router = APIRouter(tags=["purchase orders"])
VALUES = ("item", "quantity", "unit_price", "delivery_date")


async def _body(request: Request) -> bytes:
    """Stop reading as soon as the message is too large."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, f"The message is larger than {MAX_BYTES:,} bytes")
    return bytes(data)


@router.post("/purchase-orders", status_code=201)
def create_purchase_order(po: PurchaseOrderIn):
    """Each line becomes one order, so the engine works on it as before."""
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO orders (order_id, po_number, line_number, item,
                        supplier_item, uom, quantity, unit_price, delivery_date)
                    VALUES (:order_id, :po_number, :line_number, :item,
                        :supplier_item, :uom, :quantity, :unit_price, :delivery_date)
                """),
                [{"order_id": f"{po.po_number}#{line.line_number}",
                  "po_number": po.po_number, **line.model_dump()} for line in po.lines],
            )
    except IntegrityError:
        raise HTTPException(409, f"PO {po.po_number} already exists") from None
    return {"po_number": po.po_number, "lines": len(po.lines)}


@router.post("/acknowledgments", status_code=201, openapi_extra={
    "requestBody": {"required": True, "content": {"application/xml": {}}}})
def receive_acknowledgment(
    response: Response,
    message_id: Annotated[Text, Header(alias="X-Message-ID")],
    xml: Annotated[bytes, Depends(_body)],
):
    """Store the message and all its lines, or nothing at all."""
    try:
        message = read_ack(xml)
    except BadMessage as error:
        raise HTTPException(422, str(error)) from None

    digest = hashlib.sha256(xml).hexdigest()
    try:
        with engine.begin() as conn:
            lock_po(conn, message.po_number)
            ack_id = _save_message(conn, message_id, xml, digest, message)
            if ack_id is None:
                first = conn.execute(
                    text("SELECT content_sha256 FROM ack_messages WHERE message_id = :id"),
                    {"id": message_id},
                ).scalar_one()
            else:
                lines = plan(message, _po_lines(conn, message.po_number))
                for position, line in enumerate(lines, start=1):
                    _save_line(conn, ack_id, message_id, message.po_number, position, line)
                supersede_undecided(conn, ack_id)
    except IntegrityError:
        # Refused, never dropped: the sender sees an error and nothing is stored.
        raise HTTPException(
            409, f"A line of {message_id} has the same ID as another reply") from None
    if ack_id is None:
        response.status_code = 200
        return {"message_id": message_id, "result": "duplicate",
                "content_mismatch": first != digest}
    return {"message_id": message_id, "result": "accepted",
            "po_number": message.po_number, "lines": len(lines)}


def _po_lines(conn: Connection, po_number: str) -> dict[int, Any]:
    rows = conn.execute(
        text("SELECT * FROM orders WHERE po_number = :po ORDER BY line_number"),
        {"po": po_number},
    ).mappings()
    return {row["line_number"]: row for row in rows}


def _save_message(conn, message_id: str, xml: bytes, digest: str, message: AckMessage):
    """None if this message ID is already stored."""
    return conn.execute(
        text("""
            INSERT INTO ack_messages (message_id, raw_xml, content_sha256, po_number,
                                      header_code, header_reason, supplier_order_number,
                                      received_at)
            VALUES (:message_id, :xml, :digest, :po_number,
                    :header_code, :header_reason, :supplier_order_number,
                    clock_timestamp())
            ON CONFLICT (message_id) DO NOTHING RETURNING id
        """),
        {"message_id": message_id, "xml": xml, "digest": digest,
         "po_number": message.po_number, "header_code": message.header_code,
         "header_reason": message.header_reason,
         "supplier_order_number": message.supplier_order_number},
    ).scalar_one_or_none()


def _save_line(conn, ack_id: int, message_id: str, po_number: str, position: int,
               line: PlannedLine) -> None:
    """The reply is what the worker picks up; ack_lines keeps the original."""
    number = line.line_number or "?"
    if number.isascii() and number.isdigit():
        number = str(int(number))  # "01" is line 1
    reply_id = conn.execute(
        text("""
            INSERT INTO replies (message_id, order_id, item, quantity, unit_price,
                                 delivery_date, preset_outcome, preset_reason)
            VALUES (:message_id, :order_id, :item, :quantity, :unit_price,
                    :delivery_date, :outcome, :reason)
            RETURNING id
        """),
        {"message_id": f"{message_id}#{position}", "order_id": f"{po_number}#{number}",
         **(line.values or dict.fromkeys(VALUES)),
         "outcome": line.outcome, "reason": line.reason},
    ).scalar_one()
    conn.execute(
        text("""
            INSERT INTO ack_lines (ack_message_id, position, line_number,
                                   acknowledgments, detail, reply_id)
            VALUES (:ack_id, :position, :line_number, :acknowledgments, :detail, :reply_id)
        """),
        {"ack_id": ack_id, "position": position, "line_number": line.line_number,
         "acknowledgments": json.dumps(line.acknowledgments), "detail": line.detail,
         "reply_id": reply_id},
    )


@router.get("/purchase-orders")
def list_purchase_orders(limit: Annotated[int, Query(ge=1, le=100)] = 50):
    """Newest first."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT o.po_number, count(*) AS lines,
                       (SELECT count(*) FROM ack_messages m
                        WHERE m.po_number = o.po_number) AS messages
                FROM orders o WHERE o.po_number IS NOT NULL
                GROUP BY o.po_number ORDER BY max(o.created_at) DESC, o.po_number
                LIMIT :limit
            """),
            {"limit": limit},
        ).mappings().all()
    return {"purchase_orders": [dict(row) for row in rows]}


@router.get("/purchase-orders/{po_number:path}")
def get_purchase_order(po_number: str):
    """The PO, its latest messages, and what was decided for each line."""
    with engine.connect() as conn:
        ordered = _po_lines(conn, po_number)
        if not ordered:
            raise HTTPException(404, f"PO {po_number} not found")
        messages = conn.execute(
            text("""
                SELECT id, message_id, po_number, header_code, header_reason,
                       supplier_order_number, received_at
                FROM ack_messages WHERE po_number = :po ORDER BY id DESC LIMIT 20
            """),
            {"po": po_number},
        ).mappings().all()
        rows = conn.execute(
            text(f"""
                SELECT l.ack_message_id, l.line_number, l.acknowledgments, l.detail,
                       {REPLACED_BY} AS replaced_by, r.status, r.item, r.quantity, r.unit_price, r.delivery_date,
                       o.item AS o_item, o.quantity AS o_quantity, o.unit_price AS o_unit_price,
                       o.delivery_date AS o_delivery_date,
                       d.id AS decision_id, d.outcome, d.reason, d.decided_at,
                       a.rule_id, a.rule_version, a.matched_rules, a.differences,
                       rules.name AS rule_name, h.action, h.reviewer, h.note
                FROM ack_lines l
                JOIN ack_messages m ON m.id = l.ack_message_id
                JOIN replies r ON r.id = l.reply_id
                LEFT JOIN orders o ON o.order_id = r.order_id
                LEFT JOIN decisions d ON d.reply_id = r.id
                LEFT JOIN audit_log a ON a.decision_id = d.id
                LEFT JOIN rules ON rules.id = a.rule_id
                LEFT JOIN human_reviews h ON h.decision_id = d.id
                WHERE l.ack_message_id = ANY(:ids) ORDER BY l.position
            """),
            {"ids": [message["id"] for message in messages]},
        ).mappings().all()
        clauses = load_clauses(conn, rows)

    shown = []
    for message in messages:
        lines = [row for row in rows if row["ack_message_id"] == message["id"]]
        shown.append({**message, "lines": [_show_line(row, clauses) for row in lines]})
    answered = {int(n) for row in rows
                if (n := row["line_number"]) and n.isascii() and n.isdigit()}
    current = [row for row in rows if row["replaced_by"] is None]
    return {
        "po_number": po_number,
        "lines": [{**{name: row[name] for name in (
            "line_number", "item", "supplier_item", "uom", "quantity", "delivery_date")},
            "unit_price": money_text(row["unit_price"])} for row in ordered.values()],
        "messages": shown,
        "not_acknowledged": [n for n in ordered if n not in answered],
        "change_order": preview(po_number, messages, current),
    }


def _show_line(row, clauses) -> dict[str, Any]:
    differences = row["differences"]
    if differences is None and row["item"] is not None:  # not decided yet
        order = {name: row[f"o_{name}"] for name in VALUES}
        differences = compare(order, row).as_json()
    return {
        **{name: value for name, value in row.items()
           if name != "ack_message_id" and not name.startswith("o_")},
        "unit_price": money_text(row["unit_price"]),
        "differences": differences,
        "superseded": is_superseded(row),
        "why": row["outcome"] and why(
            row["outcome"], row["reason"], row["matched_rules"], clauses, row["detail"]),
    }


@router.get("/acknowledgments/{ack_id}/raw")
def raw_acknowledgment(ack_id: Annotated[int, Path(ge=1, le=INT8_MAX)]):
    """The exact bytes received, as plain text so a browser never runs them."""
    with engine.connect() as conn:
        xml = conn.execute(
            text("SELECT raw_xml FROM ack_messages WHERE id = :id"), {"id": ack_id}
        ).scalar_one_or_none()
    if xml is None:
        raise HTTPException(404, f"Acknowledgment {ack_id} not found")
    return Response(bytes(xml), media_type="text/plain",
                    headers={"X-Content-Type-Options": "nosniff"})
