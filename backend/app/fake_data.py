"""Fake orders and supplier replies. The same seed always gives the same data.

    python -m app.fake_data --count 1000 --seed 42
"""

import argparse
import random
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text

from app.db import engine

ITEMS = {
    "laptop": 50000, "monitor": 12000, "keyboard": 1500,
    "mouse": 800, "docking station": 9000, "headset": 3000,
}
FIRST_DATE = date(2026, 1, 1)  # fixed, so results do not depend on today

# How the supplier's reply differs from the order, and how often.
SCENARIOS = {
    "exact": 30, "late": 20, "costlier": 15, "late_and_costlier": 10,
    "short": 10, "short_late_costlier": 5, "early": 3, "cheaper": 3,
    "wrong_item": 2, "unknown_order": 2,
}
DELAY_DAYS = [1, 2, 3, 4, 7]  # 3 and 4 sit on both sides of a 3-day limit
PRICE_RISE_PERCENT = [1, 3, 5, 6, 10]  # 5 and 6 sit on both sides of a 5% limit


def generate(count: int, seed: int) -> tuple[list[dict], list[dict], Counter]:
    """Return orders, one reply per order, and how often each scenario occurs."""
    rng = random.Random(seed)
    orders, replies, used = [], [], Counter()

    for number in range(1, count + 1):
        item = rng.choice(list(ITEMS))
        order = {
            "order_id": f"ORD-{seed}-{number:06d}",
            "item": item,
            "quantity": rng.randint(10, 200),
            "unit_price": Decimal(ITEMS[item] + 100 * rng.randint(0, 20)),
            "delivery_date": FIRST_DATE + timedelta(days=rng.randint(0, 180)),
        }
        orders.append(order)

        scenario = rng.choices(list(SCENARIOS), weights=SCENARIOS.values())[0]
        used[scenario] += 1
        replies.append(
            {"message_id": f"MSG-{seed}-{number:06d}", **_reply(order, scenario, rng)}
        )
    return orders, replies, used


def _reply(order: dict, scenario: str, rng: random.Random) -> dict:
    reply = dict(order)
    if "late" in scenario:
        reply["delivery_date"] += timedelta(days=rng.choice(DELAY_DAYS))
    if "costlier" in scenario:
        percent = rng.choice(PRICE_RISE_PERCENT)
        # Prices are whole hundreds, so this is exact: no rounding.
        reply["unit_price"] += order["unit_price"] * percent / 100
    if "short" in scenario:
        reply["quantity"] = rng.randint(0, order["quantity"] - 1)
    if scenario == "early":
        reply["delivery_date"] -= timedelta(days=rng.randint(1, 5))
    if scenario == "cheaper":
        reply["unit_price"] -= order["unit_price"] * rng.randint(1, 10) / 100
    if scenario == "wrong_item":
        reply["item"] = rng.choice([i for i in ITEMS if i != order["item"]])
    if scenario == "unknown_order":
        reply["order_id"] = "UNKNOWN-" + order["order_id"]
    return reply


def load(orders: list[dict], replies: list[dict]) -> None:
    """Insert straight into Postgres. Running it twice adds nothing new."""
    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO orders (order_id, item, quantity, unit_price, delivery_date)
                VALUES (:order_id, :item, :quantity, :unit_price, :delivery_date)
                ON CONFLICT (order_id) DO NOTHING
            """),
            orders,
        )
        conn.execute(
            text("""
                INSERT INTO replies (message_id, order_id, item, quantity,
                                     unit_price, delivery_date)
                VALUES (:message_id, :order_id, :item, :quantity,
                        :unit_price, :delivery_date)
                ON CONFLICT (message_id) DO NOTHING
            """),
            replies,
        )


def _positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main() -> None:
    parser = argparse.ArgumentParser(description="Load fake orders and replies")
    parser.add_argument("--count", type=_positive, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    orders, replies, used = generate(args.count, args.seed)
    load(orders, replies)
    print(f"Generated {len(orders)} orders and {len(replies)} replies (seed {args.seed})")
    for scenario, total in used.most_common():
        print(f"  {scenario:<20} {total}")


if __name__ == "__main__":
    main()
