"""Agent tests with a mocked LLM — no API key, no network."""

import datetime as dt
from decimal import Decimal

import pytest

from app.llm_client import LLMInvalidOutputError, LLMRateLimitError, LLMUnavailableError
from app.schemas import Category
from tests.conftest import TODAY, decision


def test_add_expense_saves_to_db(make_agent, repo):
    agent, llm = make_agent(
        decision(
            intent="add_expense",
            amount=42.5,
            category="food",
            date="2026-11-15",
            description="dinner",
        )
    )
    res = agent.handle("I spent 42.50 PLN on dinner yesterday")

    assert res.status == "ok"
    assert res.message.startswith("Added: 42.50 PLN — food")
    saved = repo.list_expenses()
    assert len(saved) == 1
    assert saved[0].amount_grosze == 4250
    assert saved[0].date == dt.date(2026, 11, 15)
    # today's date must be passed to the model in the prompt
    assert "TODAY: 2026-11-16 (Monday)" in llm.calls[0][0]["content"]
    assert llm.calls[0][1] == {"role": "user", "content": "I spent 42.50 PLN on dinner yesterday"}


def test_add_expense_defaults_date_to_today_and_category_to_other(make_agent, repo):
    agent, _ = make_agent(decision(intent="add_expense", amount=15, description="something"))
    res = agent.handle("Add 15 PLN for something")
    assert res.status == "ok"
    saved = repo.list_expenses()[0]
    assert saved.date == TODAY
    assert saved.category is Category.other


def test_missing_amount_saves_nothing(make_agent, repo):
    agent, llm = make_agent(decision(intent="add_expense", category="food", description="dinner"))
    res = agent.handle("Add an expense for dinner")

    assert res.status == "missing_data"
    assert res.message == "No amount given. Please enter the command again, including the amount."
    assert repo.list_expenses() == []
    assert len(llm.calls) == 1  # missing data is NOT repaired — the user is asked instead


def test_repair_prompt_fixes_invalid_category(make_agent, repo):
    agent, llm = make_agent(
        decision(intent="add_expense", amount=120, category="fuel"),  # invalid
        decision(intent="add_expense", amount=120, category="transport", description="fuel"),
    )
    res = agent.handle("Add 120 PLN for fuel")

    assert res.status == "ok"
    assert repo.list_expenses()[0].category is Category.transport
    assert len(llm.calls) == 2
    repair_msg = llm.calls[1][-1]["content"]
    assert "rejected by the validator" in repair_msg
    assert "`fuel`" in repair_msg  # the exact error is sent back to the model
    assert llm.calls[1][-2]["role"] == "assistant"  # previous answer included


def test_repair_after_invalid_json(make_agent, repo):
    agent, llm = make_agent(
        "Sure! You spent 30 PLN on cinema.",
        decision(intent="add_expense", amount=30, category="entertainment", date="2026-11-14"),
    )
    res = agent.handle("I spent 30 PLN on the cinema on Saturday")
    assert res.status == "ok"
    assert "not valid JSON" in llm.calls[1][-1]["content"]


def test_provider_json_validation_failure_triggers_repair(make_agent, repo):
    agent, llm = make_agent(
        LLMInvalidOutputError("{bad json"),
        decision(intent="add_expense", amount=9.99, category="food"),
    )
    assert agent.handle("coffee 9.99").status == "ok"
    assert len(llm.calls) == 2


def test_repair_attempts_are_limited(make_agent, repo):
    bad = decision(intent="add_expense", amount=-5, category="food")
    agent, llm = make_agent(bad, bad, bad, bad)
    res = agent.handle("I spent -5 PLN on food")

    assert res.status == "error"
    assert "rephrase" in res.message
    assert len(llm.calls) == 3  # 1 main call + 2 repairs, then stop (no infinite loop)
    assert repo.list_expenses() == []


def test_zero_repair_attempts(make_agent):
    agent, llm = make_agent("not json", max_repair_attempts=0)
    assert agent.handle("x").status == "error"
    assert len(llm.calls) == 1


def test_list_expenses_with_limit(make_agent, repo):
    for i in range(1, 8):
        repo.add(Decimal(i), Category.food, dt.date(2026, 11, i), f"item {i}")
    agent, _ = make_agent(decision(intent="list_expenses", limit=5))
    res = agent.handle("Show my last 5 expenses")

    assert res.status == "ok"
    items = res.data["expenses"]
    assert len(items) == 5
    assert [e["description"] for e in items] == ["item 7", "item 6", "item 5", "item 4", "item 3"]


def test_list_expenses_by_week(make_agent, repo):
    repo.add(Decimal("10"), Category.food, dt.date(2026, 11, 16), "in range")
    repo.add(Decimal("10"), Category.food, dt.date(2026, 11, 15), "last week")
    agent, _ = make_agent(
        decision(intent="list_expenses", date_from="2026-11-16", date_to="2026-11-16")
    )
    res = agent.handle("Show expenses from this week")
    assert [e["description"] for e in res.data["expenses"]] == ["in range"]


def test_summary_uses_sql_not_the_model(make_agent, repo):
    repo.add(Decimal("10.10"), Category.transport, dt.date(2026, 10, 3), "bus")
    repo.add(Decimal("20.20"), Category.transport, dt.date(2026, 10, 30), "taxi")
    repo.add(Decimal("99"), Category.food, dt.date(2026, 10, 5), "pizza")
    repo.add(Decimal("50"), Category.transport, dt.date(2026, 11, 1), "fuel")  # out of range

    # Even if the model hallucinated an "amount", it is ignored for summaries.
    agent, _ = make_agent(
        decision(
            intent="summary",
            category="transport",
            date_from="2026-10-01",
            date_to="2026-10-31",
            amount=9999,
        )
    )
    res = agent.handle("How much did I spend on transport in October?")

    assert res.status == "ok"
    assert res.data["summary"]["total"] == "30.30"
    assert "30.30 PLN on transport from 2026-10-01 to 2026-10-31" in res.message


def test_delete_existing_expense(make_agent, repo):
    e = repo.add(Decimal("5"), Category.food, TODAY, "snack")
    agent, _ = make_agent(decision(intent="delete_expense", id=e.id))
    res = agent.handle(f"Delete expense number {e.id}")
    assert res.status == "ok"
    assert repo.get(e.id) is None


def test_delete_non_existent_expense(make_agent):
    agent, _ = make_agent(decision(intent="delete_expense", id=7))
    res = agent.handle("Delete expense 7")
    assert res.status == "not_found"
    assert res.message == "Expense #7 does not exist."


def test_delete_without_id_asks_user(make_agent):
    agent, _ = make_agent(decision(intent="delete_expense"))
    res = agent.handle("Delete that expense")
    assert res.status == "missing_data"
    assert "No expense ID" in res.message


def test_unknown_intent_is_politely_declined(make_agent, repo):
    agent, _ = make_agent(decision(intent="unknown"))
    res = agent.handle("What's the weather like?")
    assert res.status == "rejected"
    assert "Sorry" in res.message
    assert repo.list_expenses() == []


@pytest.mark.parametrize("error", [LLMUnavailableError("down"), LLMRateLimitError(10)])
def test_llm_api_errors_propagate_to_api_layer(make_agent, error):
    agent, _ = make_agent(error)
    with pytest.raises(type(error)):
        agent.handle("I spent 10 PLN on food")


def test_agent_logs_each_query(make_agent, caplog):
    agent, _ = make_agent(decision(intent="unknown"))
    with caplog.at_level("INFO", logger="agent"):
        agent.handle("hello")
    log = caplog.text
    assert '"text": "hello"' in log
    assert '"action": "unknown"' in log
    assert '"total_ms"' in log
