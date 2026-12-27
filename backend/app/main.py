from typing import Annotated

from fastapi import FastAPI, HTTPException, Path, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.ack_api import router as ack_router
from app.convert import ConversionFailed
from app.db import engine
from app.demo import demo_mode, demo_only, public, start_clean
from app.demo_guard import DemoGuard
from app.decisions_api import router as decisions_router
from app.llm import LLMError, LLMTimeout, NotRecorded
from app.rules_api import router as rules_router
from app.schemas import INT8_MAX, OrderIn, ReplyIn, money_text

app = FastAPI(title="OrderRelay")
app.include_router(rules_router)
app.include_router(decisions_router)
app.include_router(ack_router)
app.include_router(public)
if demo_mode():
    app.include_router(demo_only)
    app.add_middleware(DemoGuard)
    start_clean()


def _llm_problem(status: int, what: str):
    def handler(_request, error):
        return JSONResponse(
            {"detail": f"{what} No rule was saved. ({error})"}, status_code=status
        )
    return handler


@app.exception_handler(NotRecorded)
def _not_recorded(_request, error):
    return JSONResponse({"detail": str(error)}, status_code=422)


app.add_exception_handler(LLMTimeout, _llm_problem(504, "The model took too long."))
app.add_exception_handler(LLMError, _llm_problem(503, "The model is not available."))
app.add_exception_handler(
    ConversionFailed, _llm_problem(502, "The model gave an invalid rule twice.")
)


@app.get("/health")
def health():
    """Healthy only if Postgres answers too."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.post("/orders", status_code=201)
def create_order(order: OrderIn):
    with engine.begin() as conn:
        created = conn.execute(
            text("""
                INSERT INTO orders (order_id, item, quantity, unit_price, delivery_date)
                VALUES (:order_id, :item, :quantity, :unit_price, :delivery_date)
                ON CONFLICT (order_id) DO NOTHING
                RETURNING order_id
            """),
            order.model_dump(),
        ).first()
    if created is None:
        raise HTTPException(409, f"Order {order.order_id} already exists")
    return {"order_id": order.order_id}


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM orders WHERE order_id = :order_id"),
            {"order_id": order_id},
        ).mappings().first()
    if row is None:
        raise HTTPException(404, f"Order {order_id} not found")
    # Money leaves the API as a string too, so no client reads it as a float.
    return {**row, "unit_price": money_text(row["unit_price"])}


@app.post("/replies", status_code=201)
def receive_reply(reply: ReplyIn, response: Response):
    """Store a supplier reply. Success means it is already safe in Postgres."""
    # engine.begin() commits when the block ends, so the return below runs only
    # after the commit. If the commit fails, the sender gets an error instead.
    with engine.begin() as conn:
        created = conn.execute(
            text("""
                INSERT INTO replies (message_id, order_id, item, quantity,
                                     unit_price, delivery_date)
                VALUES (:message_id, :order_id, :item, :quantity,
                        :unit_price, :delivery_date)
                ON CONFLICT (message_id) DO NOTHING
                RETURNING id
            """),
            reply.model_dump(),
        ).first()
        if created is None:
            # The first message always wins; only report how this one differs.
            first = conn.execute(
                text("SELECT * FROM replies WHERE message_id = :message_id"),
                {"message_id": reply.message_id},
            ).mappings().one()
    if created is None:
        mismatched = [
            field for field, value in reply.model_dump().items()
            if value != first[field]
        ]
        response.status_code = 200
        return {
            "message_id": reply.message_id,
            "result": "duplicate",
            "content_mismatch": bool(mismatched),
            "mismatched_fields": mismatched,
        }
    return {"message_id": reply.message_id, "result": "accepted"}


@app.get("/replies/{message_id}")
def get_reply(message_id: str):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM replies WHERE message_id = :message_id"),
            {"message_id": message_id},
        ).mappings().first()
    if row is None:
        raise HTTPException(404, f"Reply {message_id} not found")
    return {**row, "unit_price": money_text(row["unit_price"])}


@app.get("/failed-replies")
def list_failed_replies(limit: Annotated[int, Query(ge=1, le=500)] = 100):
    """Replies that used up all their attempts, oldest first."""
    with engine.connect() as conn:
        total = conn.execute(
            text("SELECT count(*) FROM replies WHERE status = 'failed'")
        ).scalar_one()
        rows = conn.execute(
            text("""
                SELECT * FROM replies WHERE status = 'failed' ORDER BY id LIMIT :limit
            """),
            {"limit": limit},
        ).mappings().all()
    return {
        "total": total,
        "replies": [{**row, "unit_price": money_text(row["unit_price"])} for row in rows],
    }


@app.post("/failed-replies/{reply_id}/retry")
def retry_failed_reply(reply_id: Annotated[int, Path(ge=1, le=INT8_MAX)]):
    """Give a failed reply 3 fresh attempts. Only failed replies can be retried."""
    with engine.begin() as conn:
        row = conn.execute(
            text("""
                UPDATE replies
                SET status = 'pending', attempts = 0, next_attempt_at = now()
                WHERE id = :id AND status = 'failed'
                RETURNING id, message_id, status, attempts
            """),
            {"id": reply_id},
        ).mappings().first()
    if row is None:
        raise HTTPException(409, f"Reply {reply_id} is not in the failed list")
    return dict(row)
