"""The home page example, and "Reset demo", which exists only in demo mode.

Demo mode wipes and refills its database, so it refuses to start on any
database whose name does not end in "_demo".
"""

import os
import secrets
import threading
from datetime import date, timedelta

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, text
from sqlalchemy.exc import OperationalError

from app import demo_guard, history, sample
from app.ack_plan import plan
from app.ack_xml import read_ack
from app.compare import compare
from app.db import engine
from app.llm import RecordedProvider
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
    """Back to the sample order and the synthetic history. IDs are not reused, so a
    worker that is finishing an old reply cannot touch a new one."""
    # The table the worker locks first. Taking it first too means waiting for
    # the worker's current reply instead of a deadlock with it.
    conn.execute(text("LOCK TABLE replies IN ACCESS EXCLUSIVE MODE"))
    if history.is_loaded(conn):
        history.delete_everything_else(conn)
    else:
        conn.execute(text(f"TRUNCATE {', '.join(TABLES)}"))
        history.load(conn)
    save_purchase_order(
        conn, PurchaseOrderIn.model_validate(sample.purchase_order(date.today())))


# Names the current run. Only the browser that started it is told that it did,
# so only that browser offers "Continue".
_run = ""


def start_clean() -> str:
    """Reset now, and try again if a request was half way through a change."""
    global _run
    for attempt in (1, 2, 3):
        try:
            with engine.begin() as conn:
                reset(conn)
            break
        except OperationalError:  # Postgres ended a deadlock
            if attempt == 3:
                raise
    demo_guard.forget()
    _run = secrets.token_hex(8)
    return _run


class Reset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    force: bool = False


_one_reset = threading.Lock()


@demo_only.post("/demo/reset")
def reset_demo(request: Request, body: Reset | None = None):
    """Everyone shares one demo, so say so before wiping someone else's run."""
    visitor = demo_guard.visitor_of(request.scope)
    with _one_reset:
        minutes = demo_guard.minutes_since_someone_else(visitor)
        if minutes is not None and not (body and body.force):
            when = "less than a minute" if minutes == 0 else (
                f"{minutes} minute{'' if minutes == 1 else 's'}")
            return JSONResponse(status_code=409, content={
                "in_use": True,
                "detail": f"Someone else used this shared demo {when} ago. "
                          "Starting again deletes what they did."})
        run = start_clean()
        demo_guard.note_write(visitor)  # this visitor is using it now
    return {"result": "reset", "po_number": sample.PO_NUMBER, "run": run}


@public.get("/sample")
def get_sample():
    """The example on the home page, read and compared by the real code."""
    demo = demo_mode()
    today = _day_of_sample_order() if demo else date.today()
    order = PurchaseOrderIn.model_validate(sample.purchase_order(today))
    ordered = {line.line_number: line.model_dump() for line in order.lines}
    return {
        "demo_mode": demo,
        "run": _run or None,
        "po_number": sample.PO_NUMBER,
        "ordered": [{**line, "unit_price": money_text(line["unit_price"])}
                    for line in ordered.values()],
        **_read_sample(sample.acknowledgment(today), ordered),
        "revised": _read_sample(sample.acknowledgment(today, revised=True), ordered),
        "rule": sample.RULE,
        "recorded": _recorded(),
    }


def _read_sample(xml: str, ordered) -> dict:
    lines = []
    for number, line in enumerate(plan(read_ack(xml.encode()), ordered), start=1):
        lines.append({
            "line_number": str(number),
            "acknowledgments": line.acknowledgments,
            **line.values, "unit_price": money_text(line.values["unit_price"]),
            "differences": compare(ordered[number], line.values).as_json(),
        })
    return {"xml": xml, "lines": lines}


def _recorded() -> dict | None:
    """Which model answers are replayed, if this server has no model."""
    if os.environ.get("LLM_PROVIDER") != "recorded":
        return None
    provider = RecordedProvider()
    return {"model": provider.model, "recorded_at": provider.recorded_at,
            "examples": list(provider.answers)}


def _day_of_sample_order() -> date:
    """The answer must fit the stored order, even days after the last reset."""
    with engine.connect() as conn:
        due = conn.execute(
            text("SELECT min(delivery_date) FROM orders WHERE po_number = :po"),
            {"po": sample.PO_NUMBER},
        ).scalar_one()
    return due - timedelta(days=sample.DUE_IN_DAYS) if due else date.today()
