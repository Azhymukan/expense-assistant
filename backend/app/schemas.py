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
    """Closed list of categories. The model must pick one of these."""

    food = "food"
    transport = "transport"
    entertainment = "entertainment"
    bills = "bills"
    shopping = "shopping"
    health = "health"
    other = "other"


ALLOWED_CATEGORIES = [c.value for c in Category]
Intent = Literal[
    "add_expense", "list_expenses", "summary", "delete_expense", "update_expense", "unknown"
]
ALLOWED_INTENTS = [
    "add_expense",
    "list_expenses",
    "summary",
    "delete_expense",
    "update_expense",
    "unknown",
]
# The app stores PLN only. The model reports the currency the user named, and the agent
# refuses other currencies instead of silently saving "10 euro" as 10 PLN.
APP_CURRENCY = "PLN"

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
    currency: str | None = None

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

    @field_validator("currency", mode="before")
    @classmethod
    def _currency_code(cls, v: Any) -> Any:
        if v is None or v == "":
            return None
        code = str(v).strip().upper()
        if len(code) != 3 or not code.isalpha():
            raise ValueError(
                f"field `currency` is `{v}`, it must be a 3-letter ISO code like PLN or EUR, "
                "or null if the user named no currency"
            )
        return code

    @field_validator("description", mode="before")
    @classmethod
    def _clean_description(cls, v: Any) -> Any:
        if v is None:
            return None
        return str(v).strip()[:200] or None

    @model_validator(mode="after")
    def _check_intent_rules(self) -> "LLMDecision":
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError(f"`date_from` ({self.date_from}) is after `date_to` ({self.date_to})")
        if self.limit is not None and self.limit > MAX_LIST_LIMIT:
            raise ValueError(f"field `limit` is {self.limit}, maximum is {MAX_LIST_LIMIT}")
        return self

    def missing_fields(self) -> list[str]:
        """Required data the USER did not provide (we never let the model guess it)."""
        if self.intent == "add_expense" and self.amount is None:
            return ["amount"]
        if self.intent in ("delete_expense", "update_expense") and self.id is None:
            return ["id"]
        if self.intent == "update_expense" and not self.changes():
            return ["changes"]
        return []

    def changes(self) -> dict[str, Any]:
        """Fields an update_expense command wants to change (None = keep the old value)."""
        fields = {
            "amount": self.amount,
            "category": self.category,
            "date": self.date,
            "description": self.description,
        }
        return {k: v for k, v in fields.items() if v is not None}

    def foreign_currency(self) -> str | None:
        """The currency code if the user named one other than PLN, else None."""
        if self.currency and self.currency != APP_CURRENCY:
            return self.currency
        return None


# ---------- API models ----------


class Expense(BaseModel):
    id: int
    amount: Decimal  # serialized as string "42.50" -> exact, no float rounding
    amount_grosze: int
    category: Category
    description: str
    date: dt.date
    created_at: str
    deleted_at: str | None = None  # set while the expense is in the trash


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
