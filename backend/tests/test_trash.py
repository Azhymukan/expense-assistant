"""Trash (soft delete): deleted expenses can be restored or removed for good."""

import datetime as dt
import sqlite3
from decimal import Decimal

from app.database import ExpenseRepository
from app.schemas import Category
from tests.conftest import TODAY, decision

D = dt.date(2026, 11, 10)


def test_deleted_expense_leaves_lists_and_totals(repo):
    keep = repo.add(Decimal("10"), Category.food, D, "keep")
    gone = repo.add(Decimal("99"), Category.food, D, "gone")
    repo.delete(gone.id)

    assert [e.id for e in repo.list_expenses()] == [keep.id]
    summary = repo.summary()
    assert summary.total == Decimal("10.00")  # the trash never counts in totals
    assert summary.count == 1
    assert repo.get(gone.id) is None
    assert repo.get(gone.id, in_trash=True).deleted_at is not None


def test_restore_brings_expense_back(repo):
    e = repo.add(Decimal("5"), Category.health, D, "pills")
    repo.delete(e.id)
    restored = repo.restore(e.id)
    assert restored.deleted_at is None
    assert repo.summary().total == Decimal("5.00")
    assert repo.list_trash() == []


def test_restore_of_active_expense_does_nothing(repo):
    e = repo.add(Decimal("5"), Category.health, D)
    assert repo.restore(e.id) is None


def test_purge_only_works_from_the_trash(repo):
    e = repo.add(Decimal("5"), Category.other, D)
    assert repo.purge(e.id) is None  # active expense: refused
    assert repo.get(e.id) is not None
    repo.delete(e.id)
    assert repo.purge(e.id).id == e.id
    assert repo.get(e.id, in_trash=True) is None


def test_empty_trash_keeps_active_expenses(repo):
    active = repo.add(Decimal("1"), Category.food, D)
    for _ in range(3):
        repo.delete(repo.add(Decimal("2"), Category.food, D).id)
    assert repo.empty_trash() == 3
    assert [e.id for e in repo.list_expenses()] == [active.id]


def test_old_database_gets_the_trash_column(tmp_path):
    """A database created before the trash existed is migrated and keeps its data."""
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE expenses (id INTEGER PRIMARY KEY AUTOINCREMENT, amount INTEGER NOT NULL,"
            " category TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', date TEXT NOT NULL,"
            " created_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO expenses (amount, category, description, date, created_at)"
            " VALUES (4250, 'food', 'dinner', '2026-11-15', '2026-11-15T18:00:00+00:00')"
        )
    repo = ExpenseRepository(path)
    [old] = repo.list_expenses()
    assert old.description == "dinner" and old.deleted_at is None
    repo.delete(old.id)
    assert repo.list_trash()[0].id == old.id


# ---------- agent ----------


def test_delete_by_text_moves_to_trash(make_agent, repo):
    e = repo.add(Decimal("5"), Category.food, TODAY, "snack")
    agent, _ = make_agent(decision(intent="delete_expense", id=e.id))
    res = agent.handle(f"Delete expense {e.id}")
    assert res.status == "ok"
    assert "trash" in res.message
    assert repo.get(e.id, in_trash=True) is not None


def test_cannot_update_an_expense_in_the_trash(make_agent, repo):
    e = repo.add(Decimal("5"), Category.food, TODAY, "snack")
    repo.delete(e.id)
    agent, _ = make_agent(decision(intent="update_expense", id=e.id, amount=7))
    assert agent.handle(f"Change expense {e.id} to 7 PLN").status == "not_found"


# ---------- API ----------


def test_trash_endpoints(api, repo):
    e = repo.add(Decimal("5"), Category.food, D, "snack")
    assert api.delete(f"/expenses/{e.id}").status_code == 200
    assert [x["id"] for x in api.get("/expenses/trash").json()] == [e.id]
    assert api.get("/expenses").json() == []

    assert api.post(f"/expenses/{e.id}/restore").status_code == 200
    assert api.get("/expenses/trash").json() == []
    assert api.post(f"/expenses/{e.id}/restore").status_code == 404

    api.delete(f"/expenses/{e.id}")
    assert api.delete(f"/expenses/{e.id}/permanent").status_code == 200
    assert api.delete(f"/expenses/{e.id}/permanent").status_code == 404


def test_permanent_delete_refuses_active_expense(api, repo):
    e = repo.add(Decimal("5"), Category.food, D)
    r = api.delete(f"/expenses/{e.id}/permanent")
    assert r.status_code == 404
    assert "not in the trash" in r.json()["detail"]
    assert len(api.get("/expenses").json()) == 1


def test_empty_trash_endpoint(api, repo):
    for _ in range(2):
        repo.delete(repo.add(Decimal("1"), Category.food, D).id)
    assert api.delete("/expenses/trash").json() == {"deleted": 2}
    assert api.get("/expenses/trash").json() == []
