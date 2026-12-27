"""What a supplier's answer does to the total of one line. Pure, Decimal only."""

from collections.abc import Mapping
from typing import Any

from app.schemas import money_text


def cost_impact(row: Mapping[str, Any]) -> dict[str, Any] | None:
    """`row` has the reply's quantity and unit_price, and the order's as o_...

    None when there is no order, or no values to compare.
    """
    if row["o_quantity"] is None or row["quantity"] is None:
        return None
    ordered = row["o_quantity"] * row["o_unit_price"]
    new = row["quantity"] * row["unit_price"]
    return {
        "quantity": row["quantity"],
        "quantity_changed": row["quantity"] != row["o_quantity"],
        "ordered_total": money_text(ordered),
        "new_total": money_text(new),
        "change": money_text(new - ordered),
    }
