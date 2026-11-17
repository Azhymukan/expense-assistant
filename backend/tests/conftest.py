"""Shared fixtures. Tests never call a real LLM: `FakeLLM` returns scripted answers."""

import datetime as dt
import json

import pytest
from fastapi.testclient import TestClient

from app.agent import ExpenseAgent
from app.database import ExpenseRepository
from app.main import app, get_agent, get_repository

# Fixed "today" so date-related tests are deterministic: Monday, 16 November 2026.
TODAY = dt.date(2026, 11, 16)


class FakeLLM:
    """Scripted LLM: returns queued responses in order and records every call.

    A queued item can be a dict (sent as JSON), a raw string, or an Exception (raised).
    """

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls: list[list[dict[str, str]]] = []

    def chat(self, messages):
        self.calls.append(messages)
        if not self.responses:
            raise AssertionError("FakeLLM: no more scripted responses")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, dict):
            return json.dumps(item)
        return item


def decision(**fields) -> dict:
    """Full JSON decision with all keys present (like the real model returns)."""
    base = {
        "intent": "unknown",
        "amount": None,
        "category": None,
        "date": None,
        "description": None,
        "date_from": None,
        "date_to": None,
        "limit": None,
        "id": None,
        "currency": None,
    }
    base.update(fields)
    return base


@pytest.fixture
def repo(tmp_path) -> ExpenseRepository:
    return ExpenseRepository(str(tmp_path / "test.db"))


@pytest.fixture
def make_agent(repo):
    def _make(*responses, max_repair_attempts: int = 2):
        llm = FakeLLM(*responses)
        agent = ExpenseAgent(
            llm=llm, repo=repo, max_repair_attempts=max_repair_attempts, today=lambda: TODAY
        )
        return agent, llm

    return _make


@pytest.fixture
def api(repo):
    """TestClient with a temp DB and a swappable fake LLM: `api.llm.responses = [...]`."""
    llm = FakeLLM()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_agent] = lambda: ExpenseAgent(
        llm=llm, repo=repo, max_repair_attempts=2, today=lambda: TODAY
    )
    client = TestClient(app)
    client.llm = llm
    yield client
    app.dependency_overrides.clear()
