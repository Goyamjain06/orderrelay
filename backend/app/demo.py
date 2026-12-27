"""The home page example, and "Reset demo", which exists only in demo mode.

Demo mode wipes and refills its database, so it refuses to start on any
database whose name does not end in "_demo".
"""

import os
from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import Connection, text

from app import sample
from app.ack_plan import plan
from app.ack_xml import read_ack
from app.compare import compare
from app.db import engine
from app.schemas import PurchaseOrderIn, money_text

public = APIRouter(tags=["demo"])
demo_only = APIRouter(tags=["demo"])

TABLES = ("human_reviews", "audit_log", "decisions", "ack_lines", "ack_messages",
          "replies", "orders", "rule_versions", "rules")


def demo_mode() -> bool:
    if os.environ.get("DEMO_MODE", "").lower() != "true":
        return False
    if not (engine.url.database or "").endswith("_demo"):
        raise RuntimeError(
            f"DEMO_MODE deletes data, so it refuses to use {engine.url.database!r}: "
            "the database name must end in _demo")
    return True


def save_purchase_order(conn: Connection, po: PurchaseOrderIn) -> None:
    """Each line becomes one order, so the engine works on it as before."""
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


def reset(conn: Connection) -> None:
    """Back to the sample order and nothing else. IDs are not reused, so a
    worker that is finishing an old reply cannot touch a new one."""
    conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
    save_purchase_order(
        conn, PurchaseOrderIn.model_validate(sample.purchase_order(date.today())))


def fill_if_empty() -> None:
    with engine.begin() as conn:
        if not conn.execute(text("SELECT count(*) FROM orders")).scalar_one():
            reset(conn)


@demo_only.post("/demo/reset")
def reset_demo():
    with engine.begin() as conn:
        reset(conn)
    return {"result": "reset", "po_number": sample.PO_NUMBER}


@public.get("/sample")
def get_sample():
    """The example on the home page, read and compared by the real code."""
    demo = demo_mode()
    today = _day_of_sample_order() if demo else date.today()
    order = PurchaseOrderIn.model_validate(sample.purchase_order(today))
    ordered = {line.line_number: line.model_dump() for line in order.lines}
    xml = sample.acknowledgment(today)
    lines = []
    for number, line in enumerate(plan(read_ack(xml.encode()), ordered), start=1):
        lines.append({
            "line_number": str(number),
            "acknowledgments": line.acknowledgments,
            **line.values, "unit_price": money_text(line.values["unit_price"]),
            "differences": compare(ordered[number], line.values).as_json(),
        })
    return {
        "demo_mode": demo,
        "po_number": sample.PO_NUMBER,
        "ordered": [{**line, "unit_price": money_text(line["unit_price"])}
                    for line in ordered.values()],
        "lines": lines,
        "xml": xml,
        "rule": sample.RULE,
    }


def _day_of_sample_order() -> date:
    """The answer must fit the stored order, even days after the last reset."""
    with engine.connect() as conn:
        due = conn.execute(
            text("SELECT min(delivery_date) FROM orders WHERE po_number = :po"),
            {"po": sample.PO_NUMBER},
        ).scalar_one()
    return due - timedelta(days=sample.DUE_IN_DAYS) if due else date.today()
