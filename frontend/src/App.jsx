import { useCallback, useEffect, useRef, useState } from "react";
import {
  deleteExpense,
  emptyTrash,
  fetchExpenses,
  fetchHealth,
  fetchSummary,
  fetchTrash,
  purgeExpense,
  restoreExpense,
  sendQuery,
} from "./api.js";
import Composer from "./components/Composer.jsx";
import ExpenseTable from "./components/ExpenseTable.jsx";
import Reply from "./components/Reply.jsx";
import Summary from "./components/Summary.jsx";
import Trash from "./components/Trash.jsx";
import { monthRange, pln } from "./format.js";

// App = state + wiring. Each piece of UI lives in src/components/.
//   Composer      -> text input, quick actions, examples, voice input
//   Reply         -> the agent's answer to the last command
//   Summary       -> month total + per-category bars (from GET /expenses/summary)
//   ExpenseTable  -> the month's expenses (from GET /expenses), edit / delete
//   Trash         -> deleted expenses: restore or delete for good
export default function App() {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  // { kind: "ok" | "warn" | "error", text, items?, action?: { label, run } }
  const [reply, setReply] = useState(null);
  const [expenses, setExpenses] = useState([]);
  const [summary, setSummary] = useState(null);
  const [prevSummary, setPrevSummary] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [monthOffset, setMonthOffset] = useState(0); // 0 = this month, -1 = last month...
  const [filter, setFilter] = useState(null); // category shown in the table, null = all
  const [trash, setTrash] = useState([]);
  const [trashOpen, setTrashOpen] = useState(false);
  const [llmConfigured, setLlmConfigured] = useState(true);
  const [theme, toggleTheme] = useTheme();
  const inputRef = useRef(null);

  const month = monthRange(monthOffset);
  const prevMonth = monthRange(monthOffset - 1);

  // Reload table + summaries for the shown month. Runs on start, on month change
  // and after EVERY action, so the screen always matches the database.
  const refresh = useCallback(async () => {
    try {
      const [list, sum, prev, deleted] = await Promise.all([
        fetchExpenses(month.from, month.to),
        fetchSummary(month.from, month.to),
        fetchSummary(prevMonth.from, prevMonth.to),
        fetchTrash(),
      ]);
      setExpenses(list);
      setTrash(deleted);
      setSummary(sum);
      setPrevSummary(prev);
      setLoadError(null);
    } catch (e) {
      setLoadError(e.message);
    }
  }, [month.from, month.to, prevMonth.from, prevMonth.to]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Someone who just cloned the project has no API key yet: tell them how to add one.
  useEffect(() => {
    fetchHealth()
      .then((h) => setLlmConfigured(h.llm_configured !== false))
      .catch(() => {});
  }, []);

  // A category filter belongs to one month; switching months clears it.
  useEffect(() => setFilter(null), [monthOffset]);

  // "/" focuses the input (desktop shortcut).
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "/" && document.activeElement?.tagName !== "INPUT") {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Send one command to the agent. Shared by the input and the quick actions.
  // Returns true when the agent executed it.
  async function run(command) {
    if (!command || sending) return false;
    setSending(true);
    try {
      const res = await sendQuery(command);
      const kind = res.status === "ok" ? "ok" : res.status === "error" ? "error" : "warn";
      // For "list" commands, show the returned rows inside the reply.
      const items = res.intent === "list_expenses" ? res.data?.expenses : null;
      const deleted =
        res.intent === "delete_expense" && res.status === "ok" ? res.data?.expense : null;
      setReply({ kind, text: res.message, items, action: deleted ? undoDelete(deleted) : null });
      return res.status === "ok";
    } catch (err) {
      setReply({ kind: "error", text: err.message });
      return false;
    } finally {
      setSending(false);
      refresh();
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    // Clear the input only on success, so a "missing amount" reply keeps the text to fix.
    if (await run(text.trim())) setText("");
  }

  // Editing goes through the agent too: prefill the command, the user types the change.
  function handleEdit(expense) {
    setText(`Change expense ${expense.id} to `);
    window.scrollTo({ top: 0, behavior: "smooth" });
    inputRef.current?.focus();
  }

  const describe = (e) => `#${e.id}: ${pln(e.amount)} — ${e.description} (${e.date})`;

  // Run an API call, show its result in the reply box, then refresh the screen.
  async function act(call, success) {
    try {
      const result = await call();
      setReply(success(result));
    } catch (err) {
      setReply({ kind: "error", text: err.message });
    } finally {
      refresh();
    }
  }

  const undoDelete = (expense) => ({ label: "Undo", run: () => handleRestore(expense) });

  // Ask first (a phone tap can easily miss); after that the reply still offers "Undo".
  function handleDelete(expense) {
    if (!window.confirm(`Move expense ${describe(expense)} to the trash?`)) return;
    act(
      () => deleteExpense(expense.id),
      () => ({
        kind: "ok",
        text: `Moved to the trash: ${describe(expense)}.`,
        action: undoDelete(expense),
      }),
    );
  }

  const handleRestore = (expense) =>
    act(
      () => restoreExpense(expense.id),
      () => ({ kind: "ok", text: `Restored ${describe(expense)}.` }),
    );

  function handlePurge(expense) {
    // This one really deletes data, so ask first.
    const question = `Delete expense ${describe(expense)} forever? This can't be undone.`;
    if (!window.confirm(question)) return;
    act(
      () => purgeExpense(expense.id),
      () => ({ kind: "ok", text: `Deleted forever: ${describe(expense)}.` }),
    );
  }

  function handleEmptyTrash() {
    if (!window.confirm(`Delete all ${trash.length} expenses in the trash forever?`)) return;
    act(emptyTrash, (r) => ({ kind: "ok", text: `Trash emptied (${r.deleted} deleted forever).` }));
  }

  return (
    <main className="container">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">
            💸
          </span>
          <div>
            <h1>Expense Assistant</h1>
            <p className="muted">Type what you spent — AI sorts it out.</p>
          </div>
        </div>
        <button
          type="button"
          className="icon-btn"
          onClick={toggleTheme}
          aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
          title="Toggle theme"
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
      </header>

      {!llmConfigured && (
        <div className="reply reply-warn setup" role="status">
          <span className="reply-icon" aria-hidden="true">
            🔑
          </span>
          <div className="reply-body">
            <strong>The AI isn't set up yet.</strong> Get a free key at{" "}
            <a href="https://console.groq.com/keys" target="_blank" rel="noreferrer">
              console.groq.com/keys
            </a>
            , put it into <code>backend/.env</code> as <code>LLM_API_KEY=…</code> and restart the
            backend. The table, summary and trash already work without it.
          </div>
        </div>
      )}

      <Composer
        text={text}
        setText={setText}
        sending={sending}
        onSubmit={handleSubmit}
        onCommand={run}
        inputRef={inputRef}
        onVoiceError={(message) => setReply({ kind: "warn", text: message })}
      />

      <Reply reply={reply} onClose={() => setReply(null)} />
      {loadError && (
        <Reply reply={{ kind: "error", text: loadError }} onClose={() => setLoadError(null)} />
      )}

      <Summary
        month={month}
        prevMonth={prevMonth}
        summary={summary}
        prevSummary={prevSummary}
        offset={monthOffset}
        setOffset={setMonthOffset}
        filter={filter}
        setFilter={setFilter}
      />

      <ExpenseTable
        expenses={expenses}
        month={month}
        filter={filter}
        clearFilter={() => setFilter(null)}
        onEdit={handleEdit}
        onDelete={handleDelete}
        isCurrentMonth={monthOffset === 0}
        trashCount={trash.length}
        openTrash={() => setTrashOpen(true)}
      />

      {trashOpen && (
        <Trash
          items={trash}
          onRestore={handleRestore}
          onPurge={handlePurge}
          onEmpty={handleEmptyTrash}
          onClose={() => setTrashOpen(false)}
        />
      )}

      <footer className="muted small">
        Totals are computed by the database, not by the AI.
      </footer>
    </main>
  );
}

// Light/dark theme. Follows the system setting until the user picks one;
// the choice is remembered in this browser (localStorage may be unavailable).
function useTheme() {
  const [theme, setTheme] = useState(() => {
    try {
      const saved = localStorage.getItem("theme");
      if (saved === "light" || saved === "dark") return saved;
    } catch {
      /* private mode etc. */
    }
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      theme === "dark" ? "#12151c" : "#f5f6fa",
    );
  }, [theme]);

  function toggle() {
    const next = theme === "dark" ? "light" : "dark";
    setTheme(next);
    try {
      localStorage.setItem("theme", next);
    } catch {
      /* ignore */
    }
  }

  return [theme, toggle];
}
