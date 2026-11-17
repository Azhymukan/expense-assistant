"""The three prompts used by the agent + a deterministic date context.

Strategy (see README "Prompts"):
1. MAIN_PROMPT   — the task: intents, fields, categories, date rules.
2. JSON_PROMPT   — output contract: ONLY one JSON object with a fixed set of keys.
   Additionally the API call uses `response_format={"type": "json_object"}`.
3. REPAIR_PROMPT — sent only when OUR code (Pydantic) rejected the answer; it
   contains the previous answer + the exact validation errors. Max 1-2 attempts.

LLMs are bad at calendar arithmetic, so the backend pre-computes the important
dates (yesterday, start of week, last month, ...) and puts them in the prompt.
The model only has to pick the right one, not calculate it.
"""

import calendar
import datetime as dt
import json

from .schemas import ALLOWED_CATEGORIES

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _month_range(year: int, month: int) -> tuple[dt.date, dt.date]:
    last_day = calendar.monthrange(year, month)[1]
    return dt.date(year, month, 1), dt.date(year, month, last_day)


def build_date_context(today: dt.date) -> str:
    """Reference dates computed by Python, so the model does not have to do date math."""
    yesterday = today - dt.timedelta(days=1)
    week_start = today - dt.timedelta(days=today.weekday())  # week starts on Monday
    last_week_start = week_start - dt.timedelta(days=7)
    last_week_end = week_start - dt.timedelta(days=1)
    month_start = today.replace(day=1)
    prev_month_last = month_start - dt.timedelta(days=1)
    prev_month_start, _ = _month_range(prev_month_last.year, prev_month_last.month)

    last_7 = [today - dt.timedelta(days=i) for i in range(7)]
    last_7_lines = "\n".join(f"  - {WEEKDAYS[d.weekday()]}: {d.isoformat()}" for d in last_7)

    months = []
    for m in range(1, 13):
        # A month name refers to the most recent such month that is not in the future.
        year = today.year if m <= today.month else today.year - 1
        start, end = _month_range(year, m)
        months.append(f"  - {calendar.month_name[m]}: {start.isoformat()} .. {end.isoformat()}")
    months_lines = "\n".join(months)

    return f"""TODAY: {today.isoformat()} ({WEEKDAYS[today.weekday()]})
yesterday: {yesterday.isoformat()}
day before yesterday: {(today - dt.timedelta(days=2)).isoformat()}
this week: {week_start.isoformat()} .. {today.isoformat()}
last week: {last_week_start.isoformat()} .. {last_week_end.isoformat()}
this month: {month_start.isoformat()} .. {today.isoformat()}
last month: {prev_month_start.isoformat()} .. {prev_month_last.isoformat()}
this year: {today.replace(month=1, day=1).isoformat()} .. {today.isoformat()}
Most recent occurrence of each weekday (today included):
{last_7_lines}
Month names (most recent, not in the future):
{months_lines}"""


MAIN_PROMPT = """You are the intent parser of a personal expense-tracking app.
The user writes ONE short command (in English, Polish or Russian). Your only job is to
recognize the intent and extract the data. You never compute totals and never talk.

INTENTS
- add_expense: the user spent money / wants to record an expense.
    fields: amount, category, date, description
- list_expenses: the user wants to SEE expenses ("show", "list", "last 5").
    optional fields: category, date_from, date_to, limit
- summary: the user asks HOW MUCH was spent (a total).
    optional fields: category, date_from, date_to
- delete_expense: ONLY when the user explicitly asks to delete/remove an expense by its
  number ("delete", "remove", "usuń", "удали"). Deleting cannot be undone, so if the user
  does not say delete/remove, it is NOT delete_expense.
    fields: id
- update_expense: the user wants to change/correct an existing expense by its number
  ("change expense 7 to 45 PLN", "expense 7 was transport", "expense 4 was yesterday",
  "expense 2 should be 30").
    fields: id + ONLY the fields the user wants to change; every other field is null.
- unknown: anything else (weather, jokes, general questions, budgets, ...).

FIELDS
- amount: number in PLN, e.g. 42.50. Use a dot as decimal separator. NEVER invent it:
  if the user did not state an amount, set amount to null.
- category: exactly one of: {categories}.
  food = groceries, restaurants, coffee, snacks, dinner, lunch;
  transport = fuel, taxi, Uber, Bolt, bus, train, tickets, parking, car service;
  entertainment = cinema, concerts, games, streaming, hobbies, going out;
  bills = rent, electricity, internet, phone, subscriptions for utilities, insurance;
  shopping = clothes, electronics, household items, gifts;
  health = pharmacy, medicine, doctor, dentist, gym;
  other = anything that does not clearly fit above.
  For add_expense, if nothing matches use "other". For list/summary/update use null unless
  the user named a category.
- date (add_expense): YYYY-MM-DD. If the user gave no date, use TODAY.
  For update_expense: only the NEW date if the user wants to change it, else null.
- date_from / date_to (list/summary): YYYY-MM-DD, inclusive. null = no limit.
  If the user gave no period, both are null.
- description: a short (1-5 words) description of what was bought, in the user's words,
  e.g. "dinner", "fuel". null if nothing useful.
  For update_expense: only a NEW description the user explicitly gives, else null.
- limit (list_expenses): how many expenses to show ("last 5" -> 5), else null.
- id (delete_expense, update_expense): the expense number as an integer, else null.
- currency: 3-letter ISO code of the currency the user named with the amount:
  zł / złoty / zloty / PLN / злотых -> "PLN"; euro / € -> "EUR"; dollar / $ -> "USD".
  null if the user named no currency. Never convert amounts between currencies.

DATE RULES (use the reference dates below, do not calculate dates yourself)
- "today" -> TODAY; "yesterday" -> yesterday.
- A weekday name ("on Saturday", "w sobotę") -> its most recent occurrence, today included.
- "this week" -> Monday of this week .. TODAY.  "last week" -> previous Monday .. Sunday.
- "this month" -> 1st day of this month .. TODAY. "last month" -> full previous month.
- A month name ("in October") -> the whole month (most recent one not in the future).
- "this year" -> 1 January .. TODAY.
- "last N days" -> (TODAY minus N-1 days) .. TODAY.
- A single day for list/summary ("yesterday") -> date_from = date_to = that day.

REFERENCE DATES
{date_context}
"""

# The JSON contract. Kept separate from the task description on purpose:
# formatting rules don't get lost among the business rules.
JSON_SCHEMA_EXAMPLE = {
    "intent": "add_expense",
    "amount": 42.5,
    "category": "food",
    "date": "2026-01-14",
    "description": "dinner",
    "date_from": None,
    "date_to": None,
    "limit": None,
    "id": None,
    "currency": "PLN",
}

JSON_PROMPT = f"""OUTPUT FORMAT — STRICT
Respond with ONE JSON object and NOTHING else: no markdown, no ``` fences, no comments,
no explanations, no text before or after.
The object must contain exactly these keys (use null for anything that does not apply):
{json.dumps(JSON_SCHEMA_EXAMPLE, indent=2)}
- "intent" must be one of: add_expense, list_expenses, summary, delete_expense,
  update_expense, unknown.
- "amount" is a JSON number (not a string), "limit" and "id" are integers.
- dates are strings in YYYY-MM-DD format.
"""


REPAIR_PROMPT = """Your previous answer was rejected by the validator.

Previous answer:
{previous}

Validation errors:
{errors}

Return the corrected JSON object for the ORIGINAL user command. Follow the output format
exactly: one JSON object, the same keys, no extra text. Do not invent data the user did
not give — use null instead (e.g. a missing amount must be null).
"""


def build_system_prompt(today: dt.date) -> str:
    main = MAIN_PROMPT.format(
        categories=", ".join(ALLOWED_CATEGORIES), date_context=build_date_context(today)
    )
    return f"{main}\n{JSON_PROMPT}"


def build_repair_prompt(previous: str, errors: list[str]) -> str:
    # Truncate the previous answer so a runaway response can't blow up the context.
    prev = previous if len(previous) <= 2000 else previous[:2000] + "...(truncated)"
    return REPAIR_PROMPT.format(previous=prev, errors="\n".join(f"- {e}" for e in errors))
