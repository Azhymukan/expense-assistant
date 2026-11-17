"""SQLite storage for expenses.

Money is stored as INTEGER grosze (1 PLN = 100 grosze), not as float:
- floats can't represent 0.10 exactly (0.1 + 0.2 != 0.3),
- SQLite has no real DECIMAL type (it would silently store REAL),
- SUM() over integers in SQL is exact, so totals are always correct to the grosz.
Conversion to/from Decimal happens only at the edges (`to_grosze`, `from_grosze`).

All totals/summaries are computed here with SQL — never by the LLM.
"""

import datetime as dt
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal

from .schemas import Category, CategoryTotal, Expense, SummaryResult

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    amount       INTEGER NOT NULL CHECK (amount > 0),   -- grosze
    category     TEXT    NOT NULL CHECK (category IN
                   ('food','transport','entertainment','bills','shopping','health','other')),
    description  TEXT    NOT NULL DEFAULT '',
    date         TEXT    NOT NULL,                       -- YYYY-MM-DD
    created_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_expenses_date ON expenses(date);
"""


def to_grosze(amount: Decimal) -> int:
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_grosze(grosze: int) -> Decimal:
    return (Decimal(grosze) / 100).quantize(Decimal("0.01"))


def format_pln(amount: Decimal) -> str:
    return f"{amount:.2f} PLN"


class ExpenseRepository:
    """Thin data-access layer. A new connection per operation keeps it thread-safe
    (FastAPI runs sync endpoints in a thread pool)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self.init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @staticmethod
    def _row_to_expense(row: sqlite3.Row) -> Expense:
        return Expense(
            id=row["id"],
            amount=from_grosze(row["amount"]),
            amount_grosze=row["amount"],
            category=row["category"],
            description=row["description"],
            date=row["date"],
            created_at=row["created_at"],
        )

    def add(
        self, amount: Decimal, category: Category, date: dt.date, description: str = ""
    ) -> Expense:
        created_at = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO expenses (amount, category, description, date, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (to_grosze(amount), category.value, description, date.isoformat(), created_at),
            )
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._row_to_expense(row)

    def get(self, expense_id: int) -> Expense | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        return self._row_to_expense(row) if row else None

    def delete(self, expense_id: int) -> Expense | None:
        """Returns the deleted expense, or None if it did not exist."""
        existing = self.get(expense_id)
        if existing is None:
            return None
        with self._connect() as conn:
            conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        return existing

    def update(
        self,
        expense_id: int,
        amount: Decimal | None = None,
        category: Category | None = None,
        date: dt.date | None = None,
        description: str | None = None,
    ) -> Expense | None:
        """Change only the given fields (None = keep). Returns the updated expense,
        or None if it does not exist."""
        # Column names come from this fixed list, values are parameters -> no SQL injection.
        changes = {
            "amount": to_grosze(amount) if amount is not None else None,
            "category": category.value if category is not None else None,
            "date": date.isoformat() if date is not None else None,
            "description": description,
        }
        changes = {col: val for col, val in changes.items() if val is not None}
        if self.get(expense_id) is None:
            return None
        if changes:
            assignments = ", ".join(f"{col} = ?" for col in changes)
            with self._connect() as conn:
                conn.execute(
                    f"UPDATE expenses SET {assignments} WHERE id = ?",
                    [*changes.values(), expense_id],
                )
        return self.get(expense_id)

    @staticmethod
    def _filters(
        category: Category | None, date_from: dt.date | None, date_to: dt.date | None
    ) -> tuple[str, list]:
        # Parameterized query -> no SQL injection even though values came from an LLM.
        clauses, params = [], []
        if category is not None:
            clauses.append("category = ?")
            params.append(category.value)
        if date_from is not None:
            clauses.append("date >= ?")
            params.append(date_from.isoformat())
        if date_to is not None:
            clauses.append("date <= ?")
            params.append(date_to.isoformat())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def list_expenses(
        self,
        category: Category | None = None,
        date_from: dt.date | None = None,
        date_to: dt.date | None = None,
        limit: int | None = None,
    ) -> list[Expense]:
        where, params = self._filters(category, date_from, date_to)
        sql = f"SELECT * FROM expenses {where} ORDER BY date DESC, id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_expense(r) for r in rows]

    def summary(
        self,
        category: Category | None = None,
        date_from: dt.date | None = None,
        date_to: dt.date | None = None,
    ) -> SummaryResult:
        """Totals grouped by category — computed by SQL SUM over integer grosze."""
        where, params = self._filters(category, date_from, date_to)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT category, SUM(amount) AS total, COUNT(*) AS cnt FROM expenses {where} "
                "GROUP BY category ORDER BY total DESC",
                params,
            ).fetchall()
            overall = conn.execute(
                f"SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS cnt FROM expenses {where}",
                params,
            ).fetchone()
        return SummaryResult(
            total=from_grosze(overall["total"]),
            count=overall["cnt"],
            by_category=[
                CategoryTotal(category=r["category"], total=from_grosze(r["total"]), count=r["cnt"])
                for r in rows
            ],
            date_from=date_from,
            date_to=date_to,
            category=category,
        )
