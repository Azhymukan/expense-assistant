"""Totals must be computed exactly by SQL (integer grosze, no float errors)."""

import datetime as dt
from decimal import Decimal

from app.database import from_grosze, to_grosze
from app.schemas import Category


def test_sum_is_exact_to_the_grosz(repo):
    # 0.1 + 0.2 != 0.3 with floats — with integer grosze it is exact.
    repo.add(Decimal("0.10"), Category.food, dt.date(2026, 11, 1))
    repo.add(Decimal("0.20"), Category.food, dt.date(2026, 11, 2))
    assert repo.summary().total == Decimal("0.30")


def test_summary_grouped_by_category(repo):
    repo.add(Decimal("42.50"), Category.food, dt.date(2026, 11, 1))
    repo.add(Decimal("7.50"), Category.food, dt.date(2026, 11, 2))
    repo.add(Decimal("120"), Category.transport, dt.date(2026, 11, 3))
    repo.add(Decimal("30"), Category.entertainment, dt.date(2026, 11, 4))

    s = repo.summary()
    assert s.total == Decimal("200.00")
    assert s.count == 4
    by_cat = {c.category: (c.total, c.count) for c in s.by_category}
    assert by_cat == {
        Category.transport: (Decimal("120.00"), 1),
        Category.food: (Decimal("50.00"), 2),
        Category.entertainment: (Decimal("30.00"), 1),
    }
    # sorted by total, descending
    assert [c.category for c in s.by_category][0] is Category.transport


def test_summary_date_range_is_inclusive(repo):
    repo.add(Decimal("1"), Category.food, dt.date(2026, 10, 31))
    repo.add(Decimal("2"), Category.food, dt.date(2026, 11, 1))
    repo.add(Decimal("3"), Category.food, dt.date(2026, 11, 30))
    repo.add(Decimal("4"), Category.food, dt.date(2026, 12, 1))
    s = repo.summary(date_from=dt.date(2026, 11, 1), date_to=dt.date(2026, 11, 30))
    assert s.total == Decimal("5.00")


def test_summary_filtered_by_category(repo):
    repo.add(Decimal("10"), Category.food, dt.date(2026, 11, 1))
    repo.add(Decimal("25.55"), Category.health, dt.date(2026, 11, 1))
    s = repo.summary(category=Category.health)
    assert s.total == Decimal("25.55")
    assert [c.category for c in s.by_category] == [Category.health]


def test_summary_of_empty_db_is_zero(repo):
    s = repo.summary()
    assert s.total == Decimal("0.00")
    assert s.count == 0
    assert s.by_category == []


def test_many_small_amounts(repo):
    for _ in range(1000):
        repo.add(Decimal("0.01"), Category.other, dt.date(2026, 11, 1))
    assert repo.summary().total == Decimal("10.00")


def test_grosze_conversion():
    assert to_grosze(Decimal("42.5")) == 4250
    assert to_grosze(Decimal("0.01")) == 1
    assert from_grosze(4250) == Decimal("42.50")
