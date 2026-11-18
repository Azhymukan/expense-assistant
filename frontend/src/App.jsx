import { useCallback, useEffect, useRef, useState } from "react";
import { deleteExpense, fetchExpenses, fetchSummary, sendQuery } from "./api.js";
import Composer from "./components/Composer.jsx";
import ExpenseTable from "./components/ExpenseTable.jsx";
import Reply from "./components/Reply.jsx";
import Summary from "./components/Summary.jsx";
import { monthRange, pln } from "./format.js";

// App = state + wiring. Each piece of UI lives in src/components/.
//   Composer      -> text input, quick actions, examples, voice input
//   Reply         -> the agent's answer to the last command
//   Summary       -> month total + per-category bars (from GET /expenses/summary)
//   ExpenseTable  -> the month's expenses (from GET /expenses), edit / delete
export default function App() {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState(null); // { kind: "ok" | "warn" | "error", text, items? }
  const [expenses, setExpenses] = useState([]);
  const [summary, setSummary] = useState(null);
  const [prevSummary, setPrevSummary] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [monthOffset, setMonthOffset] = useState(0); // 0 = this month, -1 = last month...
  const [filter, setFilter] = useState(null); // category shown in the table, null = all
  const [theme, toggleTheme] = useTheme();
  const inputRef = useRef(null);

  const month = monthRange(monthOffset);
  const prevMonth = monthRange(monthOffset - 1);

  // Reload table + summaries for the shown month. Runs on start, on month change
  // and after EVERY action, so the screen always matches the database.
  const refresh = useCallback(async () => {
    try {
      const [list, sum, prev] = await Promise.all([
        fetchExpenses(month.from, month.to),
        fetchSummary(month.from, month.to),
        fetchSummary(prevMonth.from, prevMonth.to),
      ]);
      setExpenses(list);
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
      setReply({ kind, text: res.message, items });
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

  async function handleDelete(expense) {
    // Deleting can't be undone and a phone tap can easily miss — ask first.
    const what = `#${expense.id}: ${pln(expense.amount)} — ${expense.description} (${expense.date})`;
    if (!window.confirm(`Delete expense ${what}?`)) return;
    try {
      await deleteExpense(expense.id);
      setReply({ kind: "ok", text: `Deleted expense ${what}.` });
    } catch (err) {
      setReply({ kind: "error", text: err.message });
    } finally {
      refresh();
    }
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

      <Composer
        text={text}
        setText={setText}
        sending={sending}
        onSubmit={handleSubmit}
        onCommand={run}
        inputRef={inputRef}
      />

      <Reply reply={reply} onClose={() => setReply(null)} />
      {loadError && <Reply reply={{ kind: "error", text: loadError }} onClose={() => setLoadError(null)} />}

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
      />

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
