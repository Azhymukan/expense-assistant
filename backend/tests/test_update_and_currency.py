"""Editing an expense by text (update_expense) and refusing non-PLN amounts. LLM is mocked."""

import datetime as dt
import json
from decimal import Decimal

import pytest

from app.agent import DecisionError, parse_decision
from app.schemas import Category
from tests.conftest import TODAY, decision

# ---------- repository ----------


def test_repo_update_changes_only_given_fields(repo):
    e = repo.add(Decimal("42.50"), Category.food, dt.date(2026, 11, 15), "dinner")
    updated = repo.update(e.id, amount=Decimal("45"))
    assert updated.amount_grosze == 4500
    assert updated.category is Category.food
    assert updated.description == "dinner"
    assert updated.date == dt.date(2026, 11, 15)
    assert updated.created_at == e.created_at


def test_repo_update_non_existent_returns_none(repo):
    assert repo.update(99, amount=Decimal("1")) is None


# ---------- agent: update_expense ----------


def test_update_amount(make_agent, repo):
    e = repo.add(Decimal("42.50"), Category.food, TODAY, "dinner")
    agent, _ = make_agent(decision(intent="update_expense", id=e.id, amount=45))
    res = agent.handle(f"Change expense {e.id} to 45 PLN")

    assert res.status == "ok"
    assert res.message.startswith(f"Updated expense #{e.id}: 45.00 PLN — food (dinner")
    assert repo.get(e.id).amount_grosze == 4500
    assert res.data["before"]["amount_grosze"] == 4250


def test_update_category_keeps_amount(make_agent, repo):
    e = repo.add(Decimal("120"), Category.other, TODAY, "fuel")
    agent, _ = make_agent(decision(intent="update_expense", id=e.id, category="transport"))
    res = agent.handle(f"Expense {e.id} was transport")
    assert res.status == "ok"
    saved = repo.get(e.id)
    assert saved.category is Category.transport
    assert saved.amount_grosze == 12000


def test_update_non_existent_expense(make_agent):
    agent, _ = make_agent(decision(intent="update_expense", id=7, amount=10))
    res = agent.handle("Change expense 7 to 10 PLN")
    assert res.status == "not_found"
    assert res.message == "Expense #7 does not exist."


def test_update_without_id_asks_user(make_agent):
    agent, llm = make_agent(decision(intent="update_expense", amount=10))
    res = agent.handle("Change it to 10 PLN")
    assert res.status == "missing_data"
    assert "No expense ID" in res.message
    assert len(llm.calls) == 1  # missing data is not "repaired"


def test_update_with_nothing_to_change_asks_user(make_agent, repo):
    e = repo.add(Decimal("5"), Category.food, TODAY, "snack")
    agent, _ = make_agent(decision(intent="update_expense", id=e.id))
    res = agent.handle(f"Change expense {e.id}")
    assert res.status == "missing_data"
    assert "Nothing to change" in res.message
    assert repo.get(e.id).amount_grosze == 500


def test_update_to_future_date_is_rejected():
    raw = json.dumps(decision(intent="update_expense", id=1, date="2026-11-20"))
    with pytest.raises(DecisionError) as exc:
        parse_decision(raw, TODAY)
    assert "in the future" in exc.value.errors[0]


# ---------- currency ----------


def test_foreign_currency_saves_nothing(make_agent, repo):
    agent, llm = make_agent(
        decision(intent="add_expense", amount=10, category="food", currency="EUR")
    )
    res = agent.handle("I spent 10 euro on coffee")
    assert res.status == "rejected"
    assert "Only PLN" in res.message and "EUR" in res.message
    assert repo.list_expenses() == []
    assert len(llm.calls) == 1


def test_foreign_currency_update_changes_nothing(make_agent, repo):
    e = repo.add(Decimal("5"), Category.food, TODAY, "snack")
    agent, _ = make_agent(decision(intent="update_expense", id=e.id, amount=3, currency="usd"))
    res = agent.handle(f"Change expense {e.id} to 3 dollars")
    assert res.status == "rejected"
    assert repo.get(e.id).amount_grosze == 500


@pytest.mark.parametrize("currency", [None, "PLN", "pln"])
def test_pln_or_no_currency_is_saved(make_agent, repo, currency):
    agent, _ = make_agent(decision(intent="add_expense", amount=15, currency=currency))
    assert agent.handle("Wydałem 15 zł").status == "ok"
    assert len(repo.list_expenses()) == 1


def test_currency_is_ignored_for_summary(make_agent):
    # "How much did I spend in euro?" still sums the stored PLN; nothing is saved anyway.
    agent, _ = make_agent(decision(intent="summary", currency="EUR"))
    assert agent.handle("How much did I spend?").status == "ok"


@pytest.mark.parametrize("bad", ["euro", "€", "E1R", 5])
def test_invalid_currency_code_goes_to_repair(bad):
    raw = json.dumps(decision(intent="add_expense", amount=10, currency=bad))
    with pytest.raises(DecisionError) as exc:
        parse_decision(raw, TODAY)
    assert "currency" in exc.value.errors[0]
