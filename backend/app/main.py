"""FastAPI application: HTTP endpoints + dependency wiring.

Dependencies (`get_repository`, `get_llm_client`, `get_agent`) are FastAPI
dependencies on purpose: tests override them with a temp DB and a fake LLM,
so the test suite needs no API key and no internet.
"""

import datetime as dt
import logging
from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .agent import ExpenseAgent, today_in
from .config import get_settings
from .database import ExpenseRepository
from .llm_client import (
    LLMAuthError,
    LLMClient,
    LLMRateLimitError,
    LLMUnavailableError,
    OpenAICompatibleClient,
)
from .schemas import AgentResponse, Category, Expense, QueryRequest, SummaryResult

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("api")

settings = get_settings()

app = FastAPI(
    title="Expense Assistant",
    description="Natural-language expense tracker driven by an LLM agent.",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)


@lru_cache
def get_repository() -> ExpenseRepository:
    return ExpenseRepository(get_settings().database_path)


@lru_cache
def get_llm_client() -> LLMClient:
    return OpenAICompatibleClient(get_settings())


def get_agent(
    repo: ExpenseRepository = Depends(get_repository),
    llm: LLMClient = Depends(get_llm_client),
) -> ExpenseAgent:
    s = get_settings()
    return ExpenseAgent(
        llm=llm,
        repo=repo,
        max_repair_attempts=s.max_repair_attempts,
        today=today_in(s.app_timezone),
    )


@app.get("/health")
def health() -> dict:
    s = get_settings()
    # The UI uses `llm_configured` to tell a new user to add their API key.
    return {"status": "ok", "model": s.llm_model, "llm_configured": bool(s.llm_api_key)}


@app.post("/query", response_model=AgentResponse)
def query(body: QueryRequest, agent: ExpenseAgent = Depends(get_agent)) -> AgentResponse:
    """Natural-language command -> agent action."""
    try:
        return agent.handle(body.text.strip())
    except LLMRateLimitError as e:
        wait = f" Try again in {int(e.retry_after) + 1} s." if e.retry_after else ""
        raise HTTPException(429, f"The AI model's rate limit was exceeded.{wait}") from e
    except LLMAuthError as e:
        logger.error("LLM auth error: %s", e)
        raise HTTPException(503, "The AI model is not configured (check LLM_API_KEY).") from e
    except LLMUnavailableError as e:
        logger.error("LLM unavailable: %s", e)
        raise HTTPException(
            503, "The AI model is currently unavailable. Please try again later."
        ) from e


@app.get("/expenses", response_model=list[Expense])
def list_expenses(
    category: Category | None = None,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    limit: int | None = Query(default=None, ge=1, le=1000),
    repo: ExpenseRepository = Depends(get_repository),
) -> list[Expense]:
    """Expenses, newest first."""
    _check_range(date_from, date_to)
    return repo.list_expenses(category, date_from, date_to, limit)


@app.get("/expenses/summary", response_model=SummaryResult)
def expenses_summary(
    category: Category | None = None,
    date_from: dt.date | None = None,
    date_to: dt.date | None = None,
    repo: ExpenseRepository = Depends(get_repository),
) -> SummaryResult:
    """Total and totals grouped by category (computed by SQL)."""
    _check_range(date_from, date_to)
    return repo.summary(category, date_from, date_to)


# ---------- trash ----------
# Declared before /expenses/{expense_id} so "trash" is never read as an id.


@app.get("/expenses/trash", response_model=list[Expense])
def list_trash(repo: ExpenseRepository = Depends(get_repository)) -> list[Expense]:
    """Deleted expenses that can still be restored, most recently deleted first."""
    return repo.list_trash()


@app.delete("/expenses/trash")
def empty_trash(repo: ExpenseRepository = Depends(get_repository)) -> dict:
    """Delete everything in the trash for good."""
    return {"deleted": repo.empty_trash()}


@app.delete("/expenses/{expense_id}", response_model=Expense)
def delete_expense(expense_id: int, repo: ExpenseRepository = Depends(get_repository)) -> Expense:
    """Move an expense to the trash (it can be restored)."""
    deleted = repo.delete(expense_id)
    if deleted is None:
        raise HTTPException(404, f"Expense #{expense_id} does not exist.")
    return deleted


@app.post("/expenses/{expense_id}/restore", response_model=Expense)
def restore_expense(expense_id: int, repo: ExpenseRepository = Depends(get_repository)) -> Expense:
    restored = repo.restore(expense_id)
    if restored is None:
        raise HTTPException(404, f"Expense #{expense_id} is not in the trash.")
    return restored


@app.delete("/expenses/{expense_id}/permanent", response_model=Expense)
def purge_expense(expense_id: int, repo: ExpenseRepository = Depends(get_repository)) -> Expense:
    """Delete for good. Works only for expenses already in the trash."""
    purged = repo.purge(expense_id)
    if purged is None:
        raise HTTPException(404, f"Expense #{expense_id} is not in the trash.")
    return purged


def _check_range(date_from: dt.date | None, date_to: dt.date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must not be after date_to")
