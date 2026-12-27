"""Compare an order with a supplier's reply. Pure: no database, no clock."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass(frozen=True)
class Differences:
    """Every number is reply minus order, so 0 means "as ordered"."""

    item_matches: bool
    quantity_change: int  # negative: fewer units than ordered
    quantity_change_percent: Decimal  # of the ordered quantity
    unit_price_change: Decimal  # positive: more expensive
    price_change_percent: Decimal
    delay_days: int  # positive: late, negative: early

    @property
    def none(self) -> bool:
        """The reply is exactly what was ordered."""
        return self.item_matches and not (
            self.quantity_change or self.unit_price_change or self.delay_days)

    def as_json(self) -> dict[str, Any]:
        """For the audit log. Decimals become strings, never floats."""
        return {
            "item_matches": self.item_matches,
            "quantity_change": self.quantity_change,
            "quantity_change_percent": format(self.quantity_change_percent, "f"),
            "unit_price_change": format(self.unit_price_change, "f"),
            "price_change_percent": format(self.price_change_percent, "f"),
            "delay_days": self.delay_days,
        }


def compare(order: Mapping[str, Any], reply: Mapping[str, Any]) -> Differences:
    price_change = reply["unit_price"] - order["unit_price"]
    quantity_change = reply["quantity"] - order["quantity"]
    return Differences(
        item_matches=reply["item"] == order["item"],
        quantity_change=quantity_change,
        # Not rounded either, for the same reason as the price below.
        quantity_change_percent=Decimal(quantity_change * 100) / order["quantity"],
        unit_price_change=price_change,
        # Multiply before dividing and never round to 2 decimals: 5.0001% must
        # stay above 5%. Decimal keeps 28 digits, far finer than the smallest
        # step our NUMERIC(14,2) prices can produce. An order price is never 0.
        price_change_percent=price_change * 100 / order["unit_price"],
        delay_days=(reply["delivery_date"] - order["delivery_date"]).days,
    )
