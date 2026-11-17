"""Run the sample sentences against the REAL model and print a Markdown table.

Usage (needs LLM_API_KEY in .env, does NOT write to the database):
    python eval_sentences.py

Paste the printed table into README.md ("Sample sentences" section).
Expected dates are computed relative to today, so the table is valid any day.
"""

import datetime as dt
import sys
import time

from app.agent import DecisionError, ExpenseAgent, Trace, today_in
from app.config import get_settings
from app.database import ExpenseRepository
from app.llm_client import LLMError, LLMRateLimitError, OpenAICompatibleClient
from app.prompts import _month_range


def expected_cases(today: dt.date) -> list[tuple[str, dict]]:
    yesterday = today - dt.timedelta(days=1)
    last_saturday = today - dt.timedelta(days=(today.weekday() - 5) % 7)
    week_start = today - dt.timedelta(days=today.weekday())
    october_year = today.year if today.month >= 10 else today.year - 1
    oct_from, oct_to = _month_range(october_year, 10)
    month_start = today.replace(day=1)
    return [
        (
            "I spent 42.50 PLN on dinner yesterday",
            {"intent": "add_expense", "amount": "42.50", "category": "food", "date": yesterday},
        ),
        (
            "Add 120 PLN for fuel",
            {"intent": "add_expense", "amount": "120", "category": "transport", "date": today},
        ),
        (
            "I spent 30 PLN on the cinema on Saturday",
            {
                "intent": "add_expense",
                "amount": "30",
                "category": "entertainment",
                "date": last_saturday,
            },
        ),
        (
            "Paid 89.99 for internet",
            {"intent": "add_expense", "amount": "89.99", "category": "bills"},
        ),
        (
            "Bought new sneakers for 350 zł",
            {"intent": "add_expense", "amount": "350", "category": "shopping"},
        ),
        ("Pharmacy 23,40", {"intent": "add_expense", "amount": "23.40", "category": "health"}),
        ("Add an expense for dinner", {"intent": "add_expense", "amount": None}),
        (
            "How much did I spend on food this month?",
            {"intent": "summary", "category": "food", "date_from": month_start, "date_to": today},
        ),
        (
            "How much did I spend on transport in October?",
            {
                "intent": "summary",
                "category": "transport",
                "date_from": oct_from,
                "date_to": oct_to,
            },
        ),
        ("Show my last 5 expenses", {"intent": "list_expenses", "limit": 5}),
        (
            "Show expenses from this week",
            {"intent": "list_expenses", "date_from": week_start, "date_to": today},
        ),
        ("Delete expense number 7", {"intent": "delete_expense", "id": 7}),
        ("What's the weather like?", {"intent": "unknown"}),
        ("Wydałem 15 zł na kawę", {"intent": "add_expense", "amount": "15", "category": "food"}),
        (
            "Потратил 200 злотых на такси",
            {"intent": "add_expense", "amount": "200", "category": "transport"},
        ),
        (
            "Change expense 7 to 45 PLN",
            {"intent": "update_expense", "id": 7, "amount": "45", "category": None},
        ),
        (
            "Expense 3 was transport",
            {"intent": "update_expense", "id": 3, "category": "transport", "amount": None},
        ),
        (
            # Must NOT be delete_expense: deleting is only for an explicit "delete/remove".
            "Expense 4 was yesterday",
            {"intent": "update_expense", "id": 4, "date": yesterday},
        ),
        (
            "I spent 10 euro on coffee",
            {"intent": "add_expense", "amount": "10", "currency": "EUR"},
        ),
    ]


def normalize(value):
    if value is None:
        return None
    if hasattr(value, "value"):  # Enum
        return value.value
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)  # id / limit: show "7", not "7.00"
    try:
        from decimal import Decimal

        return f"{Decimal(str(value)):.2f}"
    except Exception:
        return str(value)


def decide_with_retry(agent, text, today, trace, attempts: int = 3):
    """The free tier limits tokens per minute; wait and retry instead of failing.

    Only this evaluation script retries. The app itself reports 429 to the user.
    """
    for attempt in range(attempts + 1):
        try:
            return agent._decide(text, today, trace)
        except LLMRateLimitError as e:
            if attempt == attempts:
                raise
            wait = e.retry_after or 20
            print(f"<!-- rate limit, waiting {wait:.0f}s -->", file=sys.stderr)
            time.sleep(wait + 1)
            trace.llm_calls.clear()  # count repairs of the successful try only


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console + emoji/Cyrillic
    s = get_settings()
    today = today_in(s.app_timezone)()
    # The repository is never written to: we only call the decision step.
    agent = ExpenseAgent(
        llm=OpenAICompatibleClient(s),
        repo=ExpenseRepository(":memory:"),
        max_repair_attempts=s.max_repair_attempts,
        today=lambda: today,
    )
    print(f"Model: {s.llm_model}, today: {today}\n")
    print("| # | Sentence | Expected | Model answer | Repairs | OK? |")
    print("|---|---|---|---|---|---|")
    passed = 0
    cases = expected_cases(today)
    for i, (text, expected) in enumerate(cases, 1):
        trace = Trace(text=text)
        try:
            d = decide_with_retry(agent, text, today, trace)
            got = {k: normalize(getattr(d, k)) for k in expected}
            want = {k: normalize(v) for k, v in expected.items()}
            ok = got == want
            answer = ", ".join(f"{k}={v}" for k, v in got.items())
        except (DecisionError, LLMError) as e:
            ok, answer = False, f"ERROR: {e}"
        repairs = max(0, len(trace.llm_calls) - 1)
        passed += ok
        exp = ", ".join(f"{k}={normalize(v)}" for k, v in expected.items())
        print(f"| {i} | {text} | {exp} | {answer} | {repairs} | {'✅' if ok else '❌'} |")
        time.sleep(1.5)  # stay under the free-tier rate limit
    print(f"\n{passed}/{len(cases)} correct")


if __name__ == "__main__":
    main()
