from decimal import Decimal

import pytest

from app.cost import cost_impact


def impact(quantity, price, o_quantity=100, o_price="8000.00"):
    return cost_impact({
        "quantity": quantity, "unit_price": price and Decimal(price),
        "o_quantity": o_quantity, "o_unit_price": o_price and Decimal(o_price)})


@pytest.mark.parametrize("quantity, price, changed, new, change", [
    (100, "8560.00", False, "856000.00", "56000.00"),
    (100, "7999.99", False, "799999.00", "-1.00"),
    (100, "8000.00", False, "800000.00", "0.00"),
    (30, "8000.00", True, "240000.00", "-560000.00"),
    (80, "8500.10", True, "680008.00", "-119992.00"),
    (0, "8000.00", True, "0.00", "-800000.00"),
])
def test_cost_impact(quantity, price, changed, new, change):
    assert impact(quantity, price) == {
        "quantity": quantity, "quantity_changed": changed,
        "ordered_total": "800000.00", "new_total": new, "change": change}


def test_the_largest_values_stay_exact():
    result = impact(2_147_483_647, "999999999999.99", 1, "0.01")
    assert result["new_total"] == "2147483646999978525163.53"


def test_nothing_to_compare():
    assert impact(None, None) is None               # e.g. a backorder
    assert impact(5, "1.00", None, None) is None    # an unknown order
