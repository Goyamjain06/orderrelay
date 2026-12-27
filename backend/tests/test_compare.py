from datetime import date
from decimal import Decimal

import pytest

from app.compare import compare

ORDER = {
    "item": "laptop",
    "quantity": 100,
    "unit_price": Decimal("50000.00"),
    "delivery_date": date(2026, 1, 1),
}


def percent(order_price, reply_price):
    return compare(
        {**ORDER, "unit_price": Decimal(order_price)},
        {**ORDER, "unit_price": Decimal(reply_price)},
    ).price_change_percent


def test_identical_reply_has_no_differences():
    diff = compare(ORDER, ORDER)
    assert diff.item_matches
    assert diff.quantity_change == 0
    assert diff.unit_price_change == 0
    assert diff.price_change_percent == 0
    assert diff.delay_days == 0


def test_example_from_the_spec():
    """80 of 100 laptops, 3 days late, 500 more per unit."""
    diff = compare(ORDER, {
        "item": "laptop",
        "quantity": 80,
        "unit_price": Decimal("50500.00"),
        "delivery_date": date(2026, 1, 4),
    })
    assert diff.quantity_change == -20
    assert diff.unit_price_change == Decimal("500.00")
    assert diff.price_change_percent == 1
    assert diff.delay_days == 3


def test_opposite_direction_gives_opposite_signs():
    diff = compare(ORDER, {
        "item": "monitor",
        "quantity": 120,
        "unit_price": Decimal("45000.00"),
        "delivery_date": date(2025, 12, 30),
    })
    assert not diff.item_matches
    assert diff.quantity_change == 20
    assert diff.price_change_percent == -10
    assert diff.delay_days == -2


def test_exactly_five_percent():
    assert percent("50000.00", "52500.00") == 5
    assert percent("0.20", "0.21") == 5  # floats get this one wrong


@pytest.mark.parametrize(
    "order_price, reply_price, above",
    [
        ("50000.00", "52500.01", True),
        ("50000.00", "52499.99", False),
        # Largest price that fits: one paisa over or under 5%.
        ("999999999980.00", "1049999999979.01", True),
        ("999999999980.00", "1049999999978.99", False),
    ],
)
def test_one_paisa_around_five_percent_is_not_rounded_away(
    order_price, reply_price, above
):
    change = percent(order_price, reply_price)
    assert change != 5
    assert (change > 5) is above


@pytest.mark.parametrize("quantity, expected", [(90, -10), (89, -11), (120, 20)])
def test_quantity_percent_of_the_order(quantity, expected):
    diff = compare(ORDER, {**ORDER, "quantity": quantity})
    assert diff.quantity_change_percent == expected


def test_quantity_percent_is_not_rounded():
    order = {**ORDER, "quantity": 1_000_000_000}
    diff = compare(order, {**ORDER, "quantity": 899_999_999})
    assert diff.quantity_change_percent == Decimal("-10.0000001")


def test_delay_crosses_a_leap_day():
    order = {**ORDER, "delivery_date": date(2028, 2, 28)}
    reply = {**ORDER, "delivery_date": date(2028, 3, 1)}
    assert compare(order, reply).delay_days == 2


def test_json_has_no_floats_or_exponents():
    tiny = compare(
        {**ORDER, "unit_price": Decimal("999999999999.99")},
        {**ORDER, "unit_price": Decimal("1000000000000.00")},
    ).as_json()
    assert tiny["unit_price_change"] == "0.01"
    assert tiny["price_change_percent"].startswith("0.000000000001")
    assert not any(isinstance(value, float) for value in tiny.values())
