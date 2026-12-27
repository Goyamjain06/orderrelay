"""Request bodies. Anything invalid is refused with HTTP 422."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Self

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator

INT4_MAX = 2_147_483_647  # largest value a Postgres INTEGER can hold
INT8_MAX = 9_223_372_036_854_775_807  # and a BIGINT, used for ids


def _no_floats(value: Any) -> Any:
    """Money must arrive as "50500.10" or 50500, never as a JSON float."""
    if isinstance(value, (float, bool)):
        raise ValueError('send money as a string, e.g. "50500.10"')
    return value


def _date_text_only(value: Any) -> Any:
    """Otherwise a bare number would be read as a Unix timestamp."""
    if not isinstance(value, str):
        raise ValueError('send the date as text, e.g. "2026-01-31"')
    return value


Money = Annotated[
    Decimal, BeforeValidator(_no_floats), Field(max_digits=14, decimal_places=2)
]


def money_text(value: Decimal | None) -> str | None:
    """Money leaves the API as text too, so no client reads it as a float."""
    return None if value is None else str(value)


Date = Annotated[date, BeforeValidator(_date_text_only)]
# Postgres TEXT cannot store NUL characters, so refuse them here.
Text = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=200, pattern=r"^[^\x00]+$"
    ),
]


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: Text
    item: Text
    quantity: int = Field(gt=0, le=INT4_MAX, strict=True)
    unit_price: Money = Field(gt=0)
    delivery_date: Date


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: Text
    order_id: Text
    item: Text
    quantity: int = Field(ge=0, le=INT4_MAX, strict=True)
    unit_price: Money = Field(ge=0)
    delivery_date: Date


class POLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    line_number: int = Field(gt=0, le=INT4_MAX, strict=True)
    item: Text
    supplier_item: Text
    uom: Text
    quantity: int = Field(gt=0, le=INT4_MAX, strict=True)
    unit_price: Money = Field(gt=0)
    delivery_date: Date


class PurchaseOrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    po_number: Text
    lines: list[POLineIn] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _each_line_once(self) -> Self:
        numbers = [line.line_number for line in self.lines]
        if len(set(numbers)) < len(numbers):
            raise ValueError("the same line_number appears twice")
        return self
