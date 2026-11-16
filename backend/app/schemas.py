"""Pydantic models.

Two groups:
1. `LLMDecision` — what the model must return. Validation of the model output is
   done HERE, in code. The LLM never has the final say about data correctness.
2. API models — what the backend returns to the frontend.
"""

import datetime as dt
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Category(StrEnum):
    """Closed list of categories (from the task spec)."""

    food = "food"
    transport = "transport"
    entertainment = "entertainment"
    bills = "bills"
    shopping = "shopping"
    health = "health"
    other = "other"


ALLOWED_CATEGORIES = [c.value for c in Category]
Intent = Literal["add_expense", "list_expenses", "summary", "delete_expense", "unknown"]
ALLOWED_INTENTS = ["add_expense", "list_expenses", "summary", "delete_expense", "unknown"]

# Sanity limit: protects against the model inventing absurd amounts (e.g. 4250000).
MAX_AMOUNT = Decimal("1000000")
MAX_LIST_LIMIT = 100


def _parse_iso_date(value: Any, field_name: str) -> dt.date | None:
    """Accept only strict YYYY-MM-DD strings (or None).

    Pydantic alone would also accept e.g. unix timestamps; we want the model to
    return exactly the format we asked for, otherwise -> repair prompt.
    """
    if value is None or value == "":
        return None
    if isinstance(value, dt.date):
        return value
    if not isinstance(value, str):
        raise ValueError(f"field `{field_name}` must be a string in YYYY-MM-DD format")
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        raise ValueError(
            f"field `{field_name}` is `{value}`, which is not a valid date in YYYY-MM-DD format"
        ) from None
    if len(value) != 10:  # fromisoformat also accepts "20261115"
        raise ValueError(f"field `{field_name}` must use the YYYY-MM-DD format, got `{value}`")
    return parsed


class LLMDecision(BaseModel):
    """The JSON object the LLM must return.

    One flat model for all intents keeps the JSON contract simple for the model.
    Per-intent rules are checked in `_check_intent_rules`.

    IMPORTANT distinction:
    - a field that is *missing* (null) for a required value, e.g. no amount,
      is NOT a validation error -> we ask the USER for the data (see `missing_fields`);
    - a field that is *invalid* (negative amount, unknown category, bad date)
      IS a validation error -> we send a repair prompt to the MODEL.
    """

    # Extra keys (e.g. "reasoning") are ignored instead of failing the whole answer.
    model_config = ConfigDict(extra="ignore")

    intent: Intent
    amount: Decimal | None = None
    category: Category | None = None
    date: dt.date | None = None
    description: str | None = Field(default=None, max_length=200)
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    limit: int | None = None
    id: int | None = None

    @field_validator("intent", mode="before")
    @classmethod
    def _intent_known(cls, v: Any) -> Any:
        if v not in ALLOWED_INTENTS:
            raise ValueError(f"field `intent` is `{v}`, allowed: {', '.join(ALLOWED_INTENTS)}")
        return v

    @field_validator("category", mode="before")
    @classmethod
    def _category_known(cls, v: Any) -> Any:
        if v is None or v == "":
            return None
        if isinstance(v, str) and v.strip().lower() in ALLOWED_CATEGORIES:
            return v.strip().lower()
        raise ValueError(
            f"field `category` is `{v}`, allowed: {', '.join(ALLOWED_CATEGORIES)} "
            "(use `other` if nothing matches)"
        )

    @field_validator("amount", mode="before")
    @classmethod
    def _amount_valid(cls, v: Any) -> Any:
        if v is None or v == "":
            return None
        if isinstance(v, bool):  # bool is a subclass of int in Python
            raise ValueError("field `amount` must be a number")
        try:
            # str() first, so a float like 42.1 becomes Decimal("42.1"), not 42.0999...
            amount = Decimal(str(v).replace(",", ".").strip())
        except (InvalidOperation, ValueError):
            raise ValueError(f"field `amount` is `{v}`, which is not a number") from None
        if not amount.is_finite():
            raise ValueError("field `amount` must be a finite number")
        if amount <= 0:
            raise ValueError(f"field `amount` is `{v}`, it must be greater than 0")
        if amount > MAX_AMOUNT:
            raise ValueError(f"field `amount` is `{v}`, which is unrealistically large")
        if amount.as_tuple().exponent < -2:
            raise ValueError(f"field `amount` is `{v}`, it can have at most 2 decimal places")
        return amount

    @field_validator("date", "date_from", "date_to", mode="before")
    @classmethod
    def _dates_valid(cls, v: Any, info) -> Any:
        return _parse_iso_date(v, info.field_name)

    @field_validator("limit", "id", mode="before")
    @classmethod
    def _positive_int(cls, v: Any, info) -> Any:
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            raise ValueError(f"field `{info.field_name}` must be an integer")
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        if isinstance(v, str) and v.strip().lstrip("#").isdigit():
            v = int(v.strip().lstrip("#"))
        if not isinstance(v, int):
            raise ValueError(f"field `{info.field_name}` is `{v}`, it must be an integer")
        if v <= 0:
            raise ValueError(f"field `{info.field_name}` is `{v}`, it must be greater than 0")
        return v

    @field_validator("description", mode="before")
    @classmethod
    def _clean_description(cls, v: Any) -> Any:
        if v is None:
            return None
        return str(v).strip()[:200] or None

    @model_validator(mode="after")
    def _check_intent_rules(self) -> "LLMDecision":
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError(
                f"`date_from` ({self.date_from}) is after `date_to` ({self.date_to})"
            )
        if self.limit is not None and self.limit > MAX_LIST_LIMIT:
            raise ValueError(f"field `limit` is {self.limit}, maximum is {MAX_LIST_LIMIT}")
        return self

    def missing_fields(self) -> list[str]:
        """Required data the USER did not provide (we never let the model guess it)."""
        if self.intent == "add_expense" and self.amount is None:
            return ["amount"]
        if self.intent == "delete_expense" and self.id is None:
            return ["id"]
        return []


# ---------- API models ----------


class Expense(BaseModel):
    id: int
    amount: Decimal  # serialized as string "42.50" -> exact, no float rounding
    amount_grosze: int
    category: Category
    description: str
    date: dt.date
    created_at: str


class CategoryTotal(BaseModel):
    category: Category
    total: Decimal
    count: int


class SummaryResult(BaseModel):
    total: Decimal
    count: int
    by_category: list[CategoryTotal]
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    category: Category | None = None


class QueryRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


AgentStatus = Literal["ok", "missing_data", "not_found", "rejected", "error"]


class AgentResponse(BaseModel):
    status: AgentStatus
    intent: Intent | None = None
    message: str
    data: dict[str, Any] | None = None
