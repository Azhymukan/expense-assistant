"""The backend pre-computes reference dates for the prompt — they must be correct."""

import datetime as dt

from app.prompts import build_date_context, build_repair_prompt, build_system_prompt


def test_date_context_for_a_monday():
    ctx = build_date_context(dt.date(2026, 11, 16))  # Monday
    assert "TODAY: 2026-11-16 (Monday)" in ctx
    assert "yesterday: 2026-11-15" in ctx
    assert "this week: 2026-11-16 .. 2026-11-16" in ctx  # week starts on Monday
    assert "last week: 2026-11-09 .. 2026-11-15" in ctx
    assert "this month: 2026-11-01 .. 2026-11-16" in ctx
    assert "last month: 2026-10-01 .. 2026-10-31" in ctx
    assert "Saturday: 2026-11-14" in ctx
    assert "October: 2026-10-01 .. 2026-10-31" in ctx
    # December hasn't happened yet this year -> previous year's December
    assert "December: 2025-12-01 .. 2025-12-31" in ctx


def test_date_context_across_year_boundary():
    ctx = build_date_context(dt.date(2026, 1, 3))  # Saturday
    assert "last month: 2025-12-01 .. 2025-12-31" in ctx
    assert "this week: 2025-12-29 .. 2026-01-03" in ctx
    assert "Saturday: 2026-01-03" in ctx


def test_february_in_leap_year():
    ctx = build_date_context(dt.date(2028, 3, 10))
    assert "February: 2028-02-01 .. 2028-02-29" in ctx


def test_system_prompt_contains_all_parts():
    prompt = build_system_prompt(dt.date(2026, 11, 16))
    assert "INTENTS" in prompt
    assert "OUTPUT FORMAT" in prompt
    for category in ["food", "transport", "entertainment", "bills", "shopping", "health", "other"]:
        assert category in prompt


def test_repair_prompt_contains_errors_and_previous_answer():
    p = build_repair_prompt('{"category": "fuel"}', ["field `category` is `fuel`"])
    assert '{"category": "fuel"}' in p
    assert "- field `category` is `fuel`" in p


def test_repair_prompt_truncates_huge_answers():
    assert "(truncated)" in build_repair_prompt("x" * 5000, ["e"])
