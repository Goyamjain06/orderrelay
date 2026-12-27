"""The only shape a rule may have. Anything else is refused, never guessed.

A rule is a list of clauses. All conditions inside a clause must match.
"""

import re
from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel, BeforeValidator, ConfigDict, Field, StrictBool, WithJsonSchema,
    model_validator,
)

INT4_MAX = 2_147_483_647
Operator = Literal["eq", "lt", "lte", "gt", "gte"]


def _decimal_text(value: Any) -> Any:
    """Accept "5" or "2.50" only: no floats, signs, exponents or NaN."""
    if isinstance(value, Decimal):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", value):
        raise ValueError('send a plain decimal as a string, e.g. "2.50"')
    return Decimal(value)


# What the LLM is shown: a string, so it never produces a float.
_AS_TEXT = WithJsonSchema({"type": "string", "pattern": r"^[0-9]+(\.[0-9]+)?$"})
Percent = Annotated[
    Decimal, BeforeValidator(_decimal_text), Field(max_digits=20), _AS_TEXT
]
Money = Annotated[
    Decimal, BeforeValidator(_decimal_text), Field(max_digits=14, decimal_places=2),
    _AS_TEXT,
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class WholeNumberCondition(Strict):
    field: Literal["days_late", "days_early", "units_short", "units_extra"]
    operator: Operator
    value: int = Field(ge=0, le=INT4_MAX, strict=True)


class PercentCondition(Strict):
    field: Literal[
        "price_increase_percent", "price_decrease_percent", "units_short_percent"
    ]
    operator: Operator
    value: Percent


class MoneyCondition(Strict):
    field: Literal["price_increase_amount", "price_decrease_amount"]
    operator: Operator
    value: Money


class ItemCondition(Strict):
    field: Literal["item_matches"]
    operator: Literal["eq"]
    value: StrictBool


Condition = Annotated[
    WholeNumberCondition | PercentCondition | MoneyCondition | ItemCondition,
    Field(discriminator="field"),
]


class Clause(Strict):
    id: str = Field(pattern=r"^[a-z0-9_]{1,60}$")
    outcome: Literal["auto_accept", "reject", "human_approval"]
    conditions: list[Condition] = Field(min_length=1)

    @property
    def is_about_wrong_item(self) -> bool:
        return any(c.field == "item_matches" and not c.value for c in self.conditions)

    @model_validator(mode="after")
    def _never_accept_a_wrong_item(self) -> Self:
        if self.outcome == "auto_accept" and self.is_about_wrong_item:
            raise ValueError("a wrong item can never be accepted automatically")
        return self


class RuleDefinition(Strict):
    clauses: list[Clause] = Field(min_length=1)

    @model_validator(mode="after")
    def _clause_ids_are_unique(self) -> Self:
        ids = [clause.id for clause in self.clauses]
        if len(ids) != len(set(ids)):
            raise ValueError("clause ids must be unique inside a rule")
        return self
