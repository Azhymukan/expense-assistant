import { useCallback, useEffect, useState } from "react";
import { deleteExpense, fetchExpenses, fetchSummary, sendQuery } from "./api.js";

// One-tap commands: a short label for the button, the full sentence goes to the agent.
// "This month" total is not here — it is always visible in the summary below.
const QUICK_ACTIONS = [
  { label: "Today", command: "Show my expenses from today" },
  { label: "This week", command: "Show my expenses from this week" },
  { label: "Last 5", command: "Show my last 5 expenses" },
  { label: "Last month total", command: "How much did I spend last month?" },
];

// Month range in local time as YYYY-MM-DD strings. offset 0 = this month, -1 = last month...
function monthRange(offset) {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() + offset, 1);
  const pad = (n) => String(n).padStart(2, "0");
  const y = first.getFullYear();
  const m = first.getMonth() + 1;
  const lastDay = new Date(y, m, 0).getDate();
  return {
    from: `${y}-${pad(m)}-01`,
    to: `${y}-${pad(m)}-${pad(lastDay)}`,
    label: first.toLocaleString("en", { month: "long", year: "numeric" }),
  };
}

const pln = (amount) => `${Number(amount).toFixed(2)} PLN`;

export default function App() {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [reply, setReply] = useState(null); // { kind: "ok" | "warn" | "error", text, items? }
  const [expenses, setExpenses] = useState([]);
  const [summary, setSummary] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [monthOffset, setMonthOffset] = useState(0); // which month the summary + table show
  const month = monthRange(monthOffset);

  // Refresh table + summary for the shown month. Called on start, on month change
  // and after EVERY action.
  const refresh = useCallback(async () => {
    try {
      const [list, sum] = await Promise.all([
        fetchExpenses(month.from, month.to),
        fetchSummary(month.from, month.to),
      ]);
      setExpenses(list);
      setSummary(sum);
      setLoadError(null);
    } catch (e) {
      setLoadError(e.message);
    }
  }, [month.from, month.to]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Shared by the input form and the quick-action buttons.
  // Returns true when the agent executed the command.
  async function run(command) {
    if (!command || sending) return false;
    setSending(true);
    try {
      const res = await sendQuery(command);
      const kind = res.status === "ok" ? "ok" : res.status === "error" ? "error" : "warn";
      // For "list" commands, show the returned rows inside the reply box.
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

  async function handleDelete(e) {
    // Deleting can't be undone and a phone tap can easily miss — ask first.
    const what = `#${e.id}: ${pln(e.amount)} — ${e.description} (${e.date})`;
    if (!window.confirm(`Delete expense ${what}?`)) return;
    try {
      await deleteExpense(e.id);
      setReply({ kind: "ok", text: `Deleted expense ${what}.` });
    } catch (err) {
      setReply({ kind: "error", text: err.message });
    } finally {
      refresh();
    }
  }

  return (
    <main className="container">
      <header>
        <h1>Expense Assistant</h1>
        <p className="muted">Just type what you spent — the AI sorts it into categories.</p>
      </header>

      <form className="command" onSubmit={handleSubmit}>
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="e.g. I spent 42.50 PLN on dinner yesterday"
          maxLength={500}
          disabled={sending}
          autoFocus
        />
        <button type="submit" disabled={sending || !text.trim()}>
          {sending ? "Thinking…" : "Send"}
        </button>
      </form>
      <div className="examples">
        {QUICK_ACTIONS.map((a) => (
          <button
            key={a.label}
            type="button"
            className="chip"
            title={a.command}
            disabled={sending}
            onClick={() => run(a.command)}
          >
            {a.label}
          </button>
        ))}
      </div>

      {reply && (
        <div className={`reply reply-${reply.kind}`} role="status">
          <strong>Agent:</strong> {reply.text}
          {reply.items?.length > 0 && (
            <ul>
              {reply.items.map((e) => (
                <li key={e.id}>
                  #{e.id} · {e.date} · {e.category} · {e.description} · {pln(e.amount)}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {loadError && <div className="reply reply-error">{loadError}</div>}

      <section className="summary">
        <div className="month-nav">
          <button
            type="button"
            className="ghost"
            aria-label="Previous month"
            onClick={() => setMonthOffset((o) => o - 1)}
          >
            ‹
          </button>
          <h2>{month.label}</h2>
          <button
            type="button"
            className="ghost"
            aria-label="Next month"
            disabled={monthOffset >= 0}
            onClick={() => setMonthOffset((o) => o + 1)}
          >
            ›
          </button>
        </div>
        <div className="total">{summary ? pln(summary.total) : "—"}</div>
        <div className="categories">
          {summary?.by_category.length ? (
            summary.by_category.map((c) => (
              <div key={c.category} className="cat">
                <span className={`badge badge-${c.category}`}>{c.category}</span>
                <span>{pln(c.total)}</span>
              </div>
            ))
          ) : (
            <span className="muted">No expenses in {month.label}.</span>
          )}
        </div>
      </section>

      <section>
        <h2>Expenses · {month.label}</h2>
        <table>
          <thead>
            <tr>
              <th>ID</th>
              <th>Date</th>
              <th>Category</th>
              <th>Description</th>
              <th className="num">Amount</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {expenses.length === 0 && (
              <tr className="empty">
                <td colSpan={6} className="muted center">
                  {monthOffset === 0
                    ? "Nothing here yet — add your first expense above."
                    : `No expenses in ${month.label}.`}
                </td>
              </tr>
            )}
            {expenses.map((e) => (
              <tr key={e.id}>
                {/* Class names place each cell in the phone "card" layout (styles.css). */}
                <td className="c-id">#{e.id}</td>
                <td className="c-date">{e.date}</td>
                <td className="c-cat">
                  <span className={`badge badge-${e.category}`}>{e.category}</span>
                </td>
                <td className="c-desc">{e.description}</td>
                <td className="num c-amount">{pln(e.amount)}</td>
                <td className="c-del">
                  <button className="danger" onClick={() => handleDelete(e)}>
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </main>
  );
}
