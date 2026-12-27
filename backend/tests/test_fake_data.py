from decimal import Decimal

from sqlalchemy import text

from app.fake_data import SCENARIOS, generate, load
from app.schemas import OrderIn, ReplyIn


def test_same_seed_gives_same_data():
    assert generate(200, seed=42) == generate(200, seed=42)


def test_different_seed_gives_different_data():
    assert generate(200, seed=42) != generate(200, seed=43)


def test_every_scenario_appears():
    _, _, used = generate(1000, seed=42)
    assert set(used) == set(SCENARIOS)


def test_generated_data_is_valid_for_the_api():
    orders, replies, _ = generate(1000, seed=42)
    for order in orders:
        OrderIn.model_validate({**order, "delivery_date": str(order["delivery_date"])})
    for reply in replies:
        ReplyIn.model_validate({**reply, "delivery_date": str(reply["delivery_date"])})


def test_data_contains_the_exact_boundaries():
    """Day 3 needs replies that are exactly 3 days late and exactly 5% dearer."""
    orders, replies, _ = generate(1000, seed=42)
    by_id = {order["order_id"]: order for order in orders}
    pairs = [(by_id[r["order_id"]], r) for r in replies if r["order_id"] in by_id]

    assert any((r["delivery_date"] - o["delivery_date"]).days == 3 for o, r in pairs)
    assert any(r["unit_price"] == o["unit_price"] * Decimal("1.05") for o, r in pairs)


def test_loading_twice_adds_nothing(conn):
    orders, replies, _ = generate(50, seed=42)
    load(orders, replies)
    load(orders, replies)
    assert conn.execute(text("SELECT count(*) FROM orders")).scalar_one() == 50
    assert conn.execute(text("SELECT count(*) FROM replies")).scalar_one() == 50
