from fastapi import FastAPI, HTTPException, Response
from sqlalchemy import text

from app.db import engine
from app.schemas import OrderIn, ReplyIn

app = FastAPI(title="OrderRelay")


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
    return {**row, "unit_price": str(row["unit_price"])}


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
    return {**row, "unit_price": str(row["unit_price"])}
