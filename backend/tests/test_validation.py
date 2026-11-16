"""Validation of the model's output is done in code (Pydantic + parse_decision)."""

import datetime as dt
import json
from decimal import Decimal

import pytest

from app.agent import DecisionError, parse_decision
from app.schemas import Category, LLMDecision
from tests.conftest import TODAY, decision


def parse(**fields) -> LLMDecision:
    return parse_decision(json.dumps(decision(**fields)), TODAY)


def errors_of(raw: str) -> str:
    with pytest.raises(DecisionError) as exc:
        parse_decision(raw, TODAY)
    return " | ".join(exc.value.errors)


def test_valid_add_expense():
    d = parse(intent="add_expense", amount=42.5, category="food", date="2026-11-15")
    assert d.amount == Decimal("42.5")
    assert d.category is Category.food
    assert d.date == dt.date(2026, 11, 15)
    assert d.missing_fields() == []


@pytest.mark.parametrize("amount", [-10, 0, "-5.00"])
def test_negative_or_zero_amount_is_rejected(amount):
    raw = json.dumps(decision(intent="add_expense", amount=amount, category="food"))
    assert "greater than 0" in errors_of(raw)


def test_amount_with_too_many_decimals_is_rejected():
    raw = json.dumps(decision(intent="add_expense", amount=1.234, category="food"))
    assert "2 decimal places" in errors_of(raw)


def test_amount_not_a_number_is_rejected():
    raw = json.dumps(decision(intent="add_expense", amount="a lot", category="food"))
    assert "not a number" in errors_of(raw)


def test_unrealistic_amount_is_rejected():
    raw = json.dumps(decision(intent="add_expense", amount=5_000_000, category="food"))
    assert "unrealistically large" in errors_of(raw)


def test_amount_string_with_comma_is_accepted():
    d = parse(intent="add_expense", amount="42,50", category="food")
    assert d.amount == Decimal("42.50")


def test_unknown_category_is_rejected_with_allowed_list():
    raw = json.dumps(decision(intent="add_expense", amount=120, category="fuel"))
    err = errors_of(raw)
    assert "`fuel`" in err
    assert "transport" in err and "other" in err


def test_category_is_case_insensitive():
    assert parse(intent="add_expense", amount=1, category="Food").category is Category.food


@pytest.mark.parametrize("bad_date", ["2026-13-40", "15/11/2026", "yesterday", "20261115"])
def test_invalid_date_is_rejected(bad_date):
    raw = json.dumps(decision(intent="add_expense", amount=10, category="food", date=bad_date))
    assert "date" in errors_of(raw)


def test_future_date_for_new_expense_is_rejected():
    raw = json.dumps(decision(intent="add_expense", amount=10, category="food", date="2026-12-01"))
    assert "in the future" in errors_of(raw)


def test_date_range_order_is_checked():
    raw = json.dumps(decision(intent="summary", date_from="2026-11-10", date_to="2026-11-01"))
    assert "after" in errors_of(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "Sure! Here is the JSON: {intent: add_expense}",
        "{'intent': 'add_expense'}",
        '{"intent": "add_expense", "amount": 10',
        "",
    ],
)
def test_invalid_json_is_rejected(raw):
    err = errors_of(raw)
    assert "JSON" in err or "empty" in err


def test_json_array_is_rejected():
    assert "JSON object" in errors_of("[1, 2, 3]")


def test_markdown_fences_are_tolerated():
    body = json.dumps(decision(intent="add_expense", amount=5, category="food"))
    raw = f"```json\n{body}\n```"
    assert parse_decision(raw, TODAY).amount == Decimal("5")


def test_unknown_intent_is_rejected():
    assert "intent" in errors_of(json.dumps(decision(intent="buy_stocks")))


def test_extra_keys_are_ignored():
    raw = json.dumps({**decision(intent="unknown"), "reasoning": "weather question"})
    assert parse_decision(raw, TODAY).intent == "unknown"


def test_missing_amount_is_missing_data_not_validation_error():
    d = parse(intent="add_expense", amount=None, category="food", description="dinner")
    assert d.missing_fields() == ["amount"]


def test_missing_id_for_delete():
    assert parse(intent="delete_expense").missing_fields() == ["id"]


@pytest.mark.parametrize("bad_id", [0, -3, "seven", 1.5])
def test_invalid_id_is_rejected(bad_id):
    assert "id" in errors_of(json.dumps(decision(intent="delete_expense", id=bad_id)))


def test_id_given_as_string_number_is_accepted():
    assert parse(intent="delete_expense", id="#7").id == 7


@pytest.mark.parametrize("bad_limit", [0, -1, 1000])
def test_invalid_limit_is_rejected(bad_limit):
    assert "limit" in errors_of(json.dumps(decision(intent="list_expenses", limit=bad_limit)))
