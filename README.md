# Expense Assistant — LLM-agent driven expense tracker

Type a normal sentence like **"I spent 42.50 PLN on dinner yesterday"** and the app works out
what you want, validates it, and saves, lists, sums up or deletes expenses.

- **Backend:** Python, FastAPI, SQLite, Pydantic
- **LLM:** Groq cloud API (free tier), model `openai/gpt-oss-20b` (set in `.env`)
- **Frontend:** React + Vite
- **CI:** GitHub Actions (ruff, pytest with a mocked LLM, backend import/start, frontend build)

No GPU and no local models: the only AI call is an HTTPS request to a cloud API.

<p align="center">
  <img src="docs/screenshots/desktop.png" alt="Desktop view: input, month summary with category bars, expenses grouped by day" width="62%">
  &nbsp;
  <img src="docs/screenshots/phone-dark.png" alt="Phone view in dark mode" width="26%">
</p>

### What it can do
- **Add, list, sum up, change and delete** expenses by typing (English, Polish or Russian), or by voice 🎤 where the browser supports it.
- **One-tap quick actions** (today, this week, last 5, last month) and a *What can I type?* panel with example commands.
- **Month summary**: total, change vs the previous month, a bar per category — tap a category to filter the table.
- **Expenses grouped by day** with day totals; ✏️ prefills a "Change expense N to …" command.
- **Trash** 🗑️: deleting moves an expense to the trash (with *Undo*); from there it can be restored or deleted for good.
- **Phone-friendly** layout (rows become cards) and **light / dark theme**.
- The AI only *understands* the sentence. Everything is validated in code, and **all totals come from SQL**.

### Project structure
```
expense-assistant/
├── backend/                  Python API (FastAPI)
│   ├── app/
│   │   ├── main.py           HTTP endpoints: /query, /expenses, /expenses/summary, /health
│   │   ├── agent.py          the agent: text → LLM → validation (+repair) → action → reply
│   │   ├── prompts.py        the 3 prompts + pre-computed reference dates
│   │   ├── llm_client.py     HTTPS call to Groq, provider errors → clear exceptions
│   │   ├── schemas.py        Pydantic models: what the LLM must return + API responses
│   │   ├── database.py       SQLite storage, totals with SQL SUM
│   │   └── config.py         settings read from backend/.env
│   ├── tests/                pytest (LLM mocked: no key, no internet)
│   ├── eval_sentences.py     checks sample sentences against the real model
│   ├── requirements*.txt     Python dependencies
│   └── .env.example          config template (copy to .env, add your key)
├── frontend/                 React UI (Vite)
│   ├── src/
│   │   ├── App.jsx           state + wiring of the components
│   │   ├── components/       Composer (input), Reply, Summary, ExpenseTable
│   │   ├── api.js            calls to the backend
│   │   ├── format.js         money/date formatting, category icons
│   │   └── styles.css        look & feel, phone layout, dark theme
│   └── index.html
├── docs/screenshots/         images used in this README
├── .github/workflows/ci.yml  CI: lint, tests, build on every push
└── CHECKLIST.md              what I verify after AI-generated code
```

---

## 1. How to run

### Requirements
- Python **3.11+**
- Node.js **20+** (22 recommended)
- A free Groq API key: https://console.groq.com/keys

### Backend
```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt

cp .env.example .env          # Windows: copy .env.example .env
# open .env and paste your key into LLM_API_KEY=

uvicorn app.main:app --reload
```
The API runs at http://localhost:8000, with interactive docs (Swagger) at http://localhost:8000/docs.

**The database needs no setup:** `backend/expenses.db` (SQLite) is created empty on the first start.
**The AI needs your own free key:** without `LLM_API_KEY` the app still opens — the table, summary
and trash work — and shows a hint on how to add the key; only typed commands need it.

### Frontend (in a second terminal)
```bash
cd frontend
npm ci
npm run dev
```
Open http://localhost:5173.

### Open it on a phone (same Wi-Fi)
1. Find the laptop's Wi-Fi IP (Windows: `ipconfig`, e.g. `192.168.1.20`).
2. `frontend/.env`: `VITE_API_URL=http://192.168.1.20:8000`
3. `backend/.env`: add the frontend address to `CORS_ORIGINS`, e.g. `http://localhost:5173,http://192.168.1.20:5173`
4. Start both servers so they accept connections from the network:
   `uvicorn app.main:app --reload --host 0.0.0.0` and `npm run dev -- --host`
5. On the phone open `http://192.168.1.20:5173` (Chrome → ⋮ → *Add to Home screen* for an app icon).

The laptop must stay on. There is no login, so do this only on a network you trust (home, not public Wi-Fi).

### Tests and lint (no API key needed)
```bash
cd backend
pytest -v
ruff check . && ruff format --check .
```

### Evaluate the real model on the sample sentences
```bash
cd backend
python eval_sentences.py     # needs LLM_API_KEY, writes nothing to the DB
```
It prints the Markdown table used in [section 9](#9-sample-sentences).

---

## 2. Configuration (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_API_KEY` | — | Groq (or OpenRouter) API key. **Never commit it.** |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | Any OpenAI-compatible endpoint |
| `LLM_MODEL` | `openai/gpt-oss-20b` | Model ID, kept in config because free model lists change |
| `LLM_REASONING_EFFORT` | `low` | Only for reasoning models (gpt-oss); leave empty for others |
| `LLM_TIMEOUT_SECONDS` | `20` | HTTP timeout for the LLM call |
| `MAX_REPAIR_ATTEMPTS` | `2` | Repair prompts after a validation error (0–2) |
| `APP_TIMEZONE` | `Europe/Warsaw` | Decides what "today" is |
| `DATABASE_PATH` | `expenses.db` | SQLite file (git-ignored) |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed frontend origins |

To switch to OpenRouter, change only `LLM_BASE_URL`, `LLM_MODEL` and the key. No code changes.

---

## 3. Architecture

```
┌───────────────┐  POST /query {"text": "..."}   ┌──────────────────────────────────────┐
│ React (Vite)  │ ─────────────────────────────▶ │ FastAPI  (app/main.py)               │
│ input, table, │ ◀───────────────────────────── │  maps LLM errors → HTTP 429 / 503    │
│ summary       │   AgentResponse (status, msg)  └──────────────────┬───────────────────┘
│               │  GET /expenses, /summary,                         │
│               │  DELETE /expenses/{id}                            ▼
└───────────────┘                               ┌──────────────────────────────────────┐
                                                │ ExpenseAgent  (app/agent.py)         │
                                                │ 1. system prompt + TODAY context     │
                                                │ 2. call LLM ───────────────┐         │
                                                │ 3. parse JSON + Pydantic   │         │
                                                │    ├─ invalid → repair ────┤ (≤2x)   │
                                                │    └─ still invalid → error│         │
                                                │ 4. missing amount/id →     │         │
                                                │    ask user, save nothing  │         │
                                                │ 5. route intent → action   │         │
                                                │ 6. log text, answers,      │         │
                                                │    action, timings         │         │
                                                └──────────┬─────────────────┼─────────┘
                                                           │                 │
                                           SQL (sums too)  ▼                 ▼ HTTPS
                                                ┌───────────────────┐  ┌──────────────────┐
                                                │ SQLite            │  │ Groq API         │
                                                │ (app/database.py) │  │ gpt-oss-20b      │
                                                └───────────────────┘  └──────────────────┘
```

### Modules

| File | Responsibility |
|---|---|
| `app/config.py` | Settings from `.env` (pydantic-settings) |
| `app/schemas.py` | `LLMDecision`, the JSON contract for the model plus all validation rules, and API models |
| `app/prompts.py` | Main, JSON-enforcing and repair prompts, plus the pre-computed date context |
| `app/llm_client.py` | HTTP client for OpenAI-compatible APIs; maps errors to `LLMRateLimitError`, `LLMUnavailableError`, `LLMAuthError`, `LLMInvalidOutputError` |
| `app/agent.py` | Decision → validation → repair loop → action → reply; logging |
| `app/database.py` | SQLite repository; all totals with SQL `SUM` |
| `app/main.py` | FastAPI endpoints and dependency injection (overridden in tests) |
| `tests/` | pytest, with the LLM replaced by `FakeLLM` / `httpx.MockTransport` |
| `eval_sentences.py` | Runs the sample sentences against the real model |
| `frontend/src/App.jsx` | App state and wiring: sends commands, refreshes the table and summary after every action, theme |
| `frontend/src/components/` | `Composer` (input, quick actions, examples, voice input), `Reply` (agent's answer), `Summary` (month total, change vs last month, category bars/filter), `ExpenseTable` (expenses grouped by day, edit/delete) |
| `frontend/src/api.js`, `format.js` | fetch wrapper with readable error messages; money/date formatting and category icons |
| `frontend/src/styles.css` | design tokens for light/dark theme; on phones each table row becomes a two-line card |

### Technology choices
- **FastAPI:** automatic request validation with Pydantic, Swagger docs out of the box, and dependency injection that makes it easy to swap in a fake LLM and a temp DB in tests.
- **SQLite with the `sqlite3` standard library (no ORM):** zero setup, a single file, and SQL that is easy to read and explain. An ORM would add a dependency without real benefit for one table.
- **httpx directly instead of a vendor SDK:** one small dependency. The same code works for Groq and OpenRouter (both are OpenAI-compatible), and it's easy to mock with `httpx.MockTransport`.
- **React + Vite:** the minimal modern React setup with fast builds. No UI library is needed for one screen.
- **Synchronous endpoints:** FastAPI runs them in a thread pool. The code stays simple, which matters more than throughput for a personal app.

---

## 4. API

| Method | Path | Description |
|---|---|---|
| `POST` | `/query` | Body `{"text": "..."}`. Natural-language command → agent action |
| `GET` | `/expenses` | Params (all optional): `category`, `date_from`, `date_to` (YYYY-MM-DD, inclusive), `limit`. Newest first |
| `GET` | `/expenses/summary` | Total + totals per category. Optional `category`, `date_from`, `date_to` |
| `DELETE` | `/expenses/{id}` | Move one expense to the trash, `404` if it doesn't exist |
| `GET` | `/expenses/trash` | Expenses in the trash, most recently deleted first |
| `POST` | `/expenses/{id}/restore` | Bring an expense back from the trash, `404` if it isn't there |
| `DELETE` | `/expenses/{id}/permanent` | Delete for good — only works for an expense already in the trash |
| `DELETE` | `/expenses/trash` | Empty the trash (returns how many were deleted) |
| `GET` | `/health` | Health check (also used by CI) |

`POST /query` response:
```json
{
  "status": "ok",
  "intent": "add_expense",
  "message": "Added: 42.50 PLN — food (dinner, 2026-11-15), ID 7",
  "data": { "expense": { "id": 7, "amount": "42.50", "amount_grosze": 4250, "...": "..." } }
}
```

| `status` | When |
|---|---|
| `ok` | action executed |
| `missing_data` | required data missing (amount / id / what to change), nothing saved |
| `not_found` | deleting or changing an ID that doesn't exist |
| `rejected` | `unknown` intent (e.g. weather), politely declined; or an amount in a currency other than PLN, nothing saved |
| `error` | model output still invalid after the repair attempts |

HTTP errors from `/query`: **429** when the LLM rate limit is hit (with a "try again in N s" hint), **503** when the LLM API is unavailable, times out, or the key is missing or invalid, and **422** for empty or too-long text.

Amounts are returned as **strings** (`"42.50"`) so no float rounding happens in JSON.

---

## 5. Choice of LLM

**Groq + `openai/gpt-oss-20b`** (checked against https://console.groq.com/docs/models in November 2026, when it was listed as a *production* model):

1. **Free and cloud-based:** Groq has a free tier and needs no GPU. It also uses the OpenAI-compatible API, so the provider can be swapped by changing `.env` only.
2. **Production status:** preview models on Groq can be removed at short notice, and Groq has announced shutdown dates for some older Llama models. A production model is the safer choice for a project that must keep working.
3. **JSON support:** gpt-oss supports Groq's JSON object mode and structured outputs, which our JSON contract relies on.
4. **Speed:** the 20B model is one of the fastest on Groq, so the UI feels instant.
5. **Good enough for the task:** extracting intent, amount, category and a date from one sentence is a small job. `openai/gpt-oss-120b` can be swapped in via `LLM_MODEL` if more accuracy is needed.

`reasoning_effort=low` keeps answers fast. The task is extraction, not deep reasoning, and the date math is done by our code anyway (see section 7).

---

## 6. Prompts and strategy

All prompts are in `app/prompts.py`.

| Prompt | Purpose |
|---|---|
| **Main prompt** (`MAIN_PROMPT`) | Defines the role (intent parser, never computes or chats), the 6 intents with their fields (the 5 from the spec plus `update_expense`), the closed category list with examples per category, the date rules and the pre-computed reference dates. It also says **"NEVER invent the amount: if not stated, use null"**. |
| **JSON-enforcing prompt** (`JSON_PROMPT`) | Output contract: exactly one JSON object with a fixed set of keys (an example object is shown), no markdown, no extra text, numbers as numbers, dates as YYYY-MM-DD. It is also backed by the API-level `response_format={"type": "json_object"}`. |
| **Repair prompt** (`REPAIR_PROMPT`) | Sent only when **our** validator rejects the answer. It contains the previous answer and the exact Pydantic error list (e.g. ``field `category` is `fuel`, allowed: food, transport, …``) and asks for corrected JSON without inventing data. |

**Strategy:**
1. The system message is the main prompt plus the JSON prompt. The user message is the raw command. `temperature=0` makes parsing deterministic.
2. Code validates everything (Pydantic): JSON syntax, known intent, amount > 0 with at most 2 decimals and a sanity maximum, category from the list, strict `YYYY-MM-DD` dates, no future date for a new or changed expense, `currency` as a 3-letter ISO code, `date_from ≤ date_to`, and positive integers for `id` and `limit`.
3. Invalid output gets a repair prompt, **at most `MAX_REPAIR_ATTEMPTS` = 2 times** (no infinite loop), and then the user gets a clear error. Groq's own JSON-mode failure (`HTTP 400 json_validate_failed`) is treated the same way.
4. **Missing ≠ invalid.** A missing amount or id (`null`) is not repaired, because the model can't know it. The user is asked to repeat the command with the data, and nothing is saved.
5. Commands are stateless: there is no conversation memory, as required by the spec.

### Beyond the spec
| Feature | How it works |
|---|---|
| **Edit by text** (`update_expense`) | "Change expense 7 to 45 PLN", "Expense 3 was transport", "Expense 4 was yesterday". The model returns the `id` and **only** the fields to change (others `null`); the repository updates just those columns. No id → asks for it; nothing to change → asks what to change. |
| **Delete only when asked explicitly** | The prompt allows `delete_expense` only for an explicit "delete / remove / usuń / удали". Before this rule the model read "Expense 4 was yesterday" as a delete, which would have destroyed data; it is now an update (sentence 18 below). |
| **Trash (soft delete)** | Deleting sets `deleted_at` instead of removing the row. Trashed expenses are excluded from every list and total (one shared SQL filter), can be restored, and are removed for good only from the trash — `purge` refuses an active expense, so no single call can destroy data. Older databases get the column automatically on start. |
| **Voice input** | Browser speech-to-text (Web Speech API, Chrome/Edge/Safari) fills the input; the text still goes through the same agent. Browsers allow the microphone only on HTTPS or `localhost`, so on `http://<laptop-ip>` the app explains this instead of failing silently. |
| **Currency check** | The model reports the currency the user named (`currency`: `PLN`, `EUR`, …, or `null`). The app stores PLN only, so "I spent 10 euro on coffee" is refused with a clear message instead of being silently saved as 10 PLN — that would corrupt every total. Amounts are never converted. |
| **Month switcher** | The summary and the table show one month at a time with ‹ › buttons, so the table never has to cap the number of rows. |
| **Change vs last month** | The summary shows e.g. "▲ 10% vs October". Both totals come from `GET /expenses/summary` (SQL); the UI only divides them. |

---

## 7. Date interpretation rules

LLMs are unreliable at calendar arithmetic, so **the backend computes the reference dates** (`build_date_context`) and puts them into the prompt: today plus weekday, yesterday, this and last week, this and last month, this year, the last 7 days with weekday names, and all 12 month ranges. The model only *picks* a date and does not calculate one. These rules are written in the prompt and tested in `tests/test_prompts.py`.

| Expression | Rule |
|---|---|
| no date (adding) | **today** |
| no period (list / summary) | no date filter (all time) |
| "today" / "yesterday" | today / today − 1 |
| "on Saturday" (any weekday) | the **most recent** such day, **today included** (never a future date) |
| "this week" | **Monday** of the current week → today (ISO / Polish convention) |
| "last week" | previous Monday → Sunday |
| "this month" | 1st of the current month → **today** (no future days) |
| "last month" | the whole previous month |
| "in October" (month name) | the whole month, the most recent one **not in the future** (in January, "December" means last year's December) |
| "this year" | 1 January → today |
| "last N days" | today − (N − 1) → today |
| single day for list/summary | `date_from = date_to = that day` |

"Today" is computed in `APP_TIMEZONE` (Europe/Warsaw), so a command typed at 00:30 isn't treated as yesterday because of UTC. A new expense dated in the future is rejected by the validator and goes to the repair prompt.

---

## 8. Key design decisions

### The LLM does not do math
The model returns only **what** to compute (category and date range). The total comes from SQL `SUM()`.
- **Correctness:** LLMs predict text and don't calculate. They regularly make arithmetic mistakes, especially with many numbers, and do so confidently.
- **The model doesn't see the data:** to sum expenses, the LLM would need all the rows in the prompt. That means more tokens, more cost, context limits and privacy issues. SQL works on the real, current data.
- **Determinism and testability:** the same query always gives the same total, and we can unit-test it (`tests/test_summary.py`). An LLM answer can't be guaranteed.
- **Auditability:** if a number is wrong, the bug is in readable code, not in a "hallucination".
- Even if the model returns a stray `amount` for a summary, it is ignored (there's a test for this).

### Money stored as integer grosze
`amount` is `INTEGER` in grosze (42.50 PLN → `4250`), not float, and the database has a `CHECK (amount > 0)` constraint.
- Floats can't represent decimal money exactly (`0.1 + 0.2 = 0.30000000000000004`).
- SQLite has no real `DECIMAL` type: a "DECIMAL" column is stored as a REAL (float).
- `SUM()` over integers is exact, and a test sums 1000 × 0.01 to exactly 10.00.
- In Python, amounts are `Decimal` and are converted only at the edges (`to_grosze` / `from_grosze`). The API returns them as strings.

### Other safeguards
- Parameterized SQL everywhere, so values coming from the LLM can't inject SQL.
- The category is checked in Pydantic **and** by a database `CHECK` constraint.
- Extra keys from the model (e.g. `"reasoning"`) are ignored instead of failing the whole answer.
- Markdown ```` ```json ```` fences around the answer are stripped defensively.
- Logging: every command logs one JSON line with the input text, every raw model answer (main and repairs) with validation errors, the executed action, the status and timings in ms.

---

## 9. Sample sentences

Results of `python eval_sentences.py` against the real model (`openai/gpt-oss-20b` on Groq), run on **Tuesday 2026-11-17** — expected dates below are relative to that day. **Result: 19/19 correct.** In an earlier run (2026-11-16) sentence 8 was first answered with output that failed our validation and was fixed by one repair prompt, which shows the repair loop working on the real model.

| # | Sentence | Expected intent | Expected data | Repairs | Model correct? |
|---|---|---|---|---|---|
| 1 | I spent 42.50 PLN on dinner yesterday | add_expense | 42.50, food, 2026-11-16 | 0 | ✅ |
| 2 | Add 120 PLN for fuel | add_expense | 120.00, transport, 2026-11-17 | 0 | ✅ |
| 3 | I spent 30 PLN on the cinema on Saturday | add_expense | 30.00, entertainment, 2026-11-14 | 0 | ✅ |
| 4 | Paid 89.99 for internet | add_expense | 89.99, bills | 0 | ✅ |
| 5 | Bought new sneakers for 350 zł | add_expense | 350.00, shopping | 0 | ✅ |
| 6 | Pharmacy 23,40 | add_expense | 23.40, health | 0 | ✅ |
| 7 | Add an expense for dinner | add_expense | amount = null → "No amount given…" | 0 | ✅ |
| 8 | How much did I spend on food this month? | summary | food, 2026-11-01 … 2026-11-17 | 0 | ✅ |
| 9 | How much did I spend on transport in October? | summary | transport, 2026-10-01 … 2026-10-31 | 0 | ✅ |
| 10 | Show my last 5 expenses | list_expenses | limit 5 | 0 | ✅ |
| 11 | Show expenses from this week | list_expenses | 2026-11-16 … 2026-11-17 | 0 | ✅ |
| 12 | Delete expense number 7 | delete_expense | id 7 | 0 | ✅ |
| 13 | What's the weather like? | unknown | — (polite refusal) | 0 | ✅ |
| 14 | Wydałem 15 zł na kawę (Polish) | add_expense | 15.00, food | 0 | ✅ |
| 15 | Потратил 200 злотых на такси (Russian) | add_expense | 200.00, transport | 0 | ✅ |
| 16 | Change expense 7 to 45 PLN | update_expense | id 7, amount 45.00, category unchanged | 0 | ✅ |
| 17 | Expense 3 was transport | update_expense | id 3, category transport, amount unchanged | 0 | ✅ |
| 18 | Expense 4 was yesterday | update_expense (**not** delete) | id 4, date 2026-11-16 | 0 | ✅ |
| 19 | I spent 10 euro on coffee | add_expense | 10.00, currency EUR → refused, nothing saved | 0 | ✅ |

---

## 10. Tests and CI

`backend/tests/` has 114 tests, and none of them needs an API key or the internet:
- `test_agent.py`: agent with `FakeLLM`. Covers every intent, the repair loop (fixed on the 2nd try, and given up after 2 repairs), missing data saving nothing, a non-existent id, LLM errors and logging.
- `test_validation.py`: negative or zero amount, too many decimals, unknown category, invalid or future dates, invalid JSON (prose, single quotes, cut-off, empty), unknown intent, and bad id or limit.
- `test_summary.py`: SQL totals are exact (`0.10 + 0.20 = 0.30`, 1000 × 0.01), grouped by category, with inclusive date ranges.
- `test_api.py`: HTTP endpoints, including 404, 422, 429 and 503.
- `test_llm_client.py`: provider errors with `httpx.MockTransport` (429, 5xx, timeout, 401, `json_validate_failed`).
- `test_trash.py`: soft delete hides from lists and totals, restore, permanent delete only from the trash, empty trash, migrating an old database, trash endpoints.
- `test_update_and_currency.py`: editing only the given fields, missing id / nothing to change, non-existent id, future dates, refusing non-PLN amounts.
- `test_prompts.py`: pre-computed dates (Monday week start, year boundary, leap year).

CI (`.github/workflows/ci.yml`) runs on every push and PR:
1. `ruff check` and `ruff format --check`
2. `pytest`
3. backend import plus a real `uvicorn` start with a `curl /health`
4. frontend `npm ci` + `npm run build`

---

## 11. Limitations
- Only PLN is supported. An amount in another currency is refused (not converted).
- Commands are stateless by design, so "delete the last one" is not resolved from previous messages.
