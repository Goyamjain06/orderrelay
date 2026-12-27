from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from app.db import engine
from app.schemas import OrderIn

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
