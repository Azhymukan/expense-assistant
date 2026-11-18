"""The agent: text -> LLM decision -> validation (+repair) -> action -> reply.

Flow for one command (stateless — no conversation memory, by design):
  1. build the system prompt with TODAY's date context,
  2. ask the LLM for a JSON decision,
  3. parse + validate with Pydantic (code, not the model, decides what is valid),
  4. on failure: send a repair prompt with the exact errors (max N attempts),
  5. if required data is missing -> ask the user, save nothing,
  6. run the action on SQLite (totals computed by SQL),
  7. log everything (input, raw model answers, action, timings).
"""

import datetime as dt
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from .database import ExpenseRepository, format_pln
from .llm_client import LLMClient, LLMInvalidOutputError
from .prompts import build_repair_prompt, build_system_prompt
from .schemas import AgentResponse, Category, LLMDecision

logger = logging.getLogger("agent")

MISSING_MESSAGES = {
    "amount": "No amount given. Please enter the command again, including the amount.",
    "id": (
        "No expense ID given. Please enter the command again with the expense number, "
        "e.g. 'Delete expense 7' or 'Change expense 7 to 45 PLN'."
    ),
    "changes": (
        "Nothing to change was given. Please say what to change, "
        "e.g. 'Change expense 7 to 45 PLN' or 'Expense 7 was transport'."
    ),
}
UNKNOWN_MESSAGE = (
    "Sorry, I can only help with expenses: adding, listing, summarizing, "
    "changing and deleting them."
)


class DecisionError(Exception):
    """The model's answer could not be turned into a valid decision."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def today_in(tz_name: str) -> Callable[[], dt.date]:
    tz = ZoneInfo(tz_name)
    return lambda: dt.datetime.now(tz).date()


_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def parse_decision(raw: str, today: dt.date) -> LLMDecision:
    """Parse the raw model text into a validated `LLMDecision` or raise DecisionError."""
    text = (raw or "").strip()
    # Defensive: some models still wrap JSON in ``` fences despite the JSON prompt.
    match = _FENCE_RE.match(text)
    if match:
        text = match.group(1)
    if not text:
        raise DecisionError(["the response was empty; return one JSON object"])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise DecisionError(
            [f"the response is not valid JSON ({e.msg} at position {e.pos})"]
        ) from None
    if not isinstance(data, dict):
        raise DecisionError(["the response must be a JSON object, not a list or a value"])

    try:
        decision = LLMDecision.model_validate(data)
    except ValidationError as e:
        raise DecisionError([_format_pydantic_error(err) for err in e.errors()]) from None

    # An expense dated in the future is almost certainly a date-conversion mistake.
    if (
        decision.intent in ("add_expense", "update_expense")
        and decision.date
        and decision.date > today
    ):
        raise DecisionError(
            [f"field `date` is {decision.date}, which is in the future (today is {today})"]
        )
    return decision


def _format_pydantic_error(err: dict) -> str:
    loc = ".".join(str(p) for p in err.get("loc", ()))
    msg = err.get("msg", "invalid value").removeprefix("Value error, ")
    if loc and f"`{loc}`" not in msg:
        return f"field `{loc}`: {msg}"
    return msg


@dataclass
class Trace:
    """What we log for every command."""

    text: str
    llm_calls: list[dict] = field(default_factory=list)
    action: str | None = None
    status: str | None = None

    def log(self, total_ms: float) -> None:
        logger.info(
            "query %s",
            json.dumps(
                {
                    "text": self.text,
                    "llm_calls": self.llm_calls,
                    "action": self.action,
                    "status": self.status,
                    "total_ms": round(total_ms, 1),
                },
                ensure_ascii=False,
                default=str,
            ),
        )


class ExpenseAgent:
    def __init__(
        self,
        llm: LLMClient,
        repo: ExpenseRepository,
        max_repair_attempts: int = 2,
        today: Callable[[], dt.date] | None = None,
    ):
        self.llm = llm
        self.repo = repo
        self.max_repair_attempts = max_repair_attempts
        # Injectable clock -> tests can freeze "today".
        self.today = today or (lambda: dt.date.today())

    # ---------- public ----------

    def handle(self, text: str) -> AgentResponse:
        """Handle one command. LLM provider errors (LLMError) propagate to the API layer,
        which maps them to HTTP 429/503 with a clear message."""
        started = time.perf_counter()
        trace = Trace(text=text)
        try:
            response = self._handle(text, trace)
            trace.status = response.status
            return response
        except Exception as e:
            trace.status = f"exception:{e.__class__.__name__}"
            raise
        finally:
            trace.log((time.perf_counter() - started) * 1000)

    # ---------- steps ----------

    def _handle(self, text: str, trace: Trace) -> AgentResponse:
        today = self.today()
        try:
            decision = self._decide(text, today, trace)
        except DecisionError as e:
            trace.action = "none (invalid model output)"
            return AgentResponse(
                status="error",
                message=(
                    "Sorry, I couldn't understand that command reliably. "
                    "Please rephrase it, e.g. 'I spent 42.50 PLN on dinner yesterday'."
                ),
                data={"validation_errors": e.errors},
            )

        missing = decision.missing_fields()
        if missing:
            # Do NOT guess and do NOT save anything — ask the user to repeat with the data.
            trace.action = "none (missing data)"
            return AgentResponse(
                status="missing_data",
                intent=decision.intent,
                message=MISSING_MESSAGES[missing[0]],
                data={"missing": missing},
            )

        currency = decision.foreign_currency()
        if currency and decision.intent in ("add_expense", "update_expense"):
            # Saving "10 EUR" as 10 PLN would silently corrupt every total.
            trace.action = f"none (currency {currency})"
            return AgentResponse(
                status="rejected",
                intent=decision.intent,
                message=(
                    f"Only PLN is supported, but the amount is in {currency}. "
                    "Nothing was saved. Please enter the amount in PLN."
                ),
                data={"currency": currency},
            )

        trace.action = decision.intent
        handler = {
            "add_expense": self._add,
            "list_expenses": self._list,
            "summary": self._summary,
            "delete_expense": self._delete,
            "update_expense": self._update,
            "unknown": self._unknown,
        }[decision.intent]
        return handler(decision, today)

    def _call_llm(self, messages: list[dict[str, str]], trace: Trace, kind: str) -> str:
        t0 = time.perf_counter()
        try:
            raw = self.llm.chat(messages)
        except LLMInvalidOutputError as e:
            # Provider-side JSON validation failed -> treat like an invalid answer.
            raw = e.failed_generation or ""
        trace.llm_calls.append(
            {"kind": kind, "response": raw, "ms": round((time.perf_counter() - t0) * 1000, 1)}
        )
        return raw

    def _decide(self, text: str, today: dt.date, trace: Trace) -> LLMDecision:
        messages = [
            {"role": "system", "content": build_system_prompt(today)},
            {"role": "user", "content": text},
        ]
        raw = self._call_llm(messages, trace, "main")

        attempt = 0
        while True:
            try:
                return parse_decision(raw, today)
            except DecisionError as e:
                trace.llm_calls[-1]["validation_errors"] = e.errors
                if attempt >= self.max_repair_attempts:
                    raise
                attempt += 1
                # Repair: show the model its own answer + the exact errors from our validator.
                messages = messages + [
                    {"role": "assistant", "content": raw or "(empty)"},
                    {"role": "user", "content": build_repair_prompt(raw, e.errors)},
                ]
                raw = self._call_llm(messages, trace, f"repair_{attempt}")

    # ---------- actions ----------

    def _add(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        category = d.category or Category.other  # no matching category -> "other"
        date = d.date or today  # no date given -> today
        description = d.description or category.value
        expense = self.repo.add(d.amount, category, date, description)
        return AgentResponse(
            status="ok",
            intent="add_expense",
            message=(
                f"Added: {format_pln(expense.amount)} — {expense.category.value} "
                f"({expense.description}, {expense.date}), ID {expense.id}"
            ),
            data={"expense": expense.model_dump(mode="json")},
        )

    def _list(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        expenses = self.repo.list_expenses(d.category, d.date_from, d.date_to, d.limit)
        scope = _describe_scope(d.category, d.date_from, d.date_to)
        if not expenses:
            message = f"No expenses found{scope}."
        else:
            noun = "expense" if len(expenses) == 1 else "expenses"
            message = f"Found {len(expenses)} {noun}{scope}."
        return AgentResponse(
            status="ok",
            intent="list_expenses",
            message=message,
            data={"expenses": [e.model_dump(mode="json") for e in expenses]},
        )

    def _summary(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        # The model only told us WHAT to sum; the number itself comes from SQL.
        result = self.repo.summary(d.category, d.date_from, d.date_to)
        scope = _describe_scope(d.category, d.date_from, d.date_to)
        noun = "expense" if result.count == 1 else "expenses"
        message = f"You spent {format_pln(result.total)}{scope} ({result.count} {noun})."
        if d.category is None and result.by_category:
            parts = ", ".join(
                f"{c.category.value}: {format_pln(c.total)}" for c in result.by_category
            )
            message += f" By category — {parts}."
        return AgentResponse(
            status="ok",
            intent="summary",
            message=message,
            data={"summary": result.model_dump(mode="json")},
        )

    def _delete(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        deleted = self.repo.delete(d.id)
        if deleted is None:
            return AgentResponse(
                status="not_found",
                intent="delete_expense",
                message=f"Expense #{d.id} does not exist.",
                data={"id": d.id},
            )
        return AgentResponse(
            status="ok",
            intent="delete_expense",
            # Soft delete: the expense is in the trash and can still be restored.
            message=(
                f"Moved expense #{deleted.id} to the trash: {format_pln(deleted.amount)} — "
                f"{deleted.category.value} ({deleted.description}, {deleted.date}). "
                "You can restore it from the trash."
            ),
            data={"expense": deleted.model_dump(mode="json")},
        )

    def _update(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        before = self.repo.get(d.id)
        if before is None:
            return AgentResponse(
                status="not_found",
                intent="update_expense",
                message=f"Expense #{d.id} does not exist.",
                data={"id": d.id},
            )
        after = self.repo.update(d.id, **d.changes())
        return AgentResponse(
            status="ok",
            intent="update_expense",
            message=(
                f"Updated expense #{after.id}: {format_pln(after.amount)} — "
                f"{after.category.value} ({after.description}, {after.date})."
            ),
            data={
                "before": before.model_dump(mode="json"),
                "expense": after.model_dump(mode="json"),
            },
        )

    def _unknown(self, d: LLMDecision, today: dt.date) -> AgentResponse:
        return AgentResponse(status="rejected", intent="unknown", message=UNKNOWN_MESSAGE)


def _describe_scope(
    category: Category | None, date_from: dt.date | None, date_to: dt.date | None
) -> str:
    parts = []
    if category is not None:
        parts.append(f" on {category.value}")
    if date_from and date_to:
        if date_from == date_to:
            parts.append(f" on {date_from}")
        else:
            parts.append(f" from {date_from} to {date_to}")
    elif date_from:
        parts.append(f" since {date_from}")
    elif date_to:
        parts.append(f" until {date_to}")
    return "".join(parts)
