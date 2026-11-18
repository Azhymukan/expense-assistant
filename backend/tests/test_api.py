"""HTTP API tests (FastAPI TestClient, fake LLM, temp DB)."""

import datetime as dt
from decimal import Decimal

from app.llm_client import LLMAuthError, LLMRateLimitError, LLMUnavailableError
from app.schemas import Category
from tests.conftest import decision


def test_query_add_then_list(api):
    api.llm.responses = [decision(intent="add_expense", amount=42.5, category="food")]
    r = api.post("/query", json={"text": "I spent 42.50 PLN on dinner"})
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    expenses = api.get("/expenses").json()
    assert len(expenses) == 1
    assert expenses[0]["amount"] == "42.50"
    assert expenses[0]["category"] == "food"


def test_expenses_list_filters_and_order(api, repo):
    repo.add(Decimal("1"), Category.food, dt.date(2026, 11, 1), "a")
    repo.add(Decimal("2"), Category.transport, dt.date(2026, 11, 5), "b")
    repo.add(Decimal("3"), Category.food, dt.date(2026, 11, 10), "c")

    assert [e["description"] for e in api.get("/expenses").json()] == ["c", "b", "a"]
    r = api.get("/expenses", params={"category": "food", "limit": 1})
    assert [e["description"] for e in r.json()] == ["c"]
    r = api.get("/expenses", params={"date_from": "2026-11-02", "date_to": "2026-11-06"})
    assert [e["description"] for e in r.json()] == ["b"]


def test_expenses_invalid_params(api):
    assert api.get("/expenses", params={"category": "fuel"}).status_code == 422
    assert api.get("/expenses", params={"date_from": "2026-99-01"}).status_code == 422
    r = api.get("/expenses", params={"date_from": "2026-11-10", "date_to": "2026-11-01"})
    assert r.status_code == 422


def test_summary_endpoint(api, repo):
    repo.add(Decimal("10.25"), Category.food, dt.date(2026, 11, 1))
    repo.add(Decimal("4.75"), Category.food, dt.date(2026, 11, 2))
    repo.add(Decimal("5"), Category.bills, dt.date(2026, 10, 2))

    body = api.get("/expenses/summary", params={"date_from": "2026-11-01"}).json()
    assert body["total"] == "15.00"
    assert body["by_category"] == [{"category": "food", "total": "15.00", "count": 2}]


def test_delete_endpoint(api, repo):
    e = repo.add(Decimal("5"), Category.food, dt.date(2026, 11, 1))
    assert api.delete(f"/expenses/{e.id}").status_code == 200
    r = api.delete(f"/expenses/{e.id}")
    assert r.status_code == 404
    assert "does not exist" in r.json()["detail"]


def test_query_rate_limit_returns_429(api):
    api.llm.responses = [LLMRateLimitError(retry_after=5)]
    r = api.post("/query", json={"text": "I spent 10 PLN"})
    assert r.status_code == 429
    assert "rate limit" in r.json()["detail"]


def test_query_llm_unavailable_returns_503(api):
    api.llm.responses = [LLMUnavailableError("timeout")]
    r = api.post("/query", json={"text": "I spent 10 PLN"})
    assert r.status_code == 503
    assert "unavailable" in r.json()["detail"]


def test_query_missing_api_key_returns_503(api):
    api.llm.responses = [LLMAuthError("no key")]
    r = api.post("/query", json={"text": "I spent 10 PLN"})
    assert r.status_code == 503
    assert "LLM_API_KEY" in r.json()["detail"]


def test_query_empty_text_is_rejected(api):
    assert api.post("/query", json={"text": ""}).status_code == 422


def test_health(api):
    body = api.get("/health").json()
    assert body["status"] == "ok"
    assert isinstance(body["llm_configured"], bool)
