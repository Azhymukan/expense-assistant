import { useCallback, useEffect, useState } from "react";
import { deleteExpense, fetchExpenses, fetchSummary, sendQuery } from "./api.js";

const EXAMPLES = [
  "I spent 42.50 PLN on dinner yesterday",
  "Add 120 PLN for fuel",
  "How much did I spend on food this month?",
  "Show my last 5 expenses",
];

// Current month range in local time, as YYYY-MM-DD strings.
function currentMonthRange() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const y = now.getFullYear();
  const m = now.getMonth() + 1;
  const lastDay = new Date(y, m, 0).getDate();
  return {
    from: `${y}-${pad(m)}-01`,
    to: `${y}-${pad(m)}-${pad(lastDay)}`,
    label: now.toLocaleString("en", { month: "long", year: "numeric" }),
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
  const month = currentMonthRange();

  // Refresh table + summary. Called on start and after EVERY action.
  const refresh = useCallback(async () => {
    try {
      const [list, sum] = await Promise.all([fetchExpenses(), fetchSummary(month.from, month.to)]);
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

  async function handleSubmit(e) {
    e.preventDefault();
    const command = text.trim();
    if (!command || sending) return;
    setSending(true);
    try {
      const res = await sendQuery(command);
      const kind = res.status === "ok" ? "ok" : res.status === "error" ? "error" : "warn";
      // For "list" commands, show the returned rows inside the reply box.
      const items = res.intent === "list_expenses" ? res.data?.expenses : null;
      setReply({ kind, text: res.message, items });
      if (res.status === "ok") setText("");
    } catch (err) {
      setReply({ kind: "error", text: err.message });
    } finally {
      setSending(false);
      refresh();
    }
  }

  async function handleDelete(id) {
    try {
      await deleteExpense(id);
      setReply({ kind: "ok", text: `Deleted expense #${id}.` });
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
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" className="chip" onClick={() => setText(ex)}>
            {ex}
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
        <h2>{month.label}</h2>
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
            <span className="muted">No expenses this month yet.</span>
          )}
        </div>
      </section>

      <section>
        <h2>Expenses</h2>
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
              <tr>
                <td colSpan={6} className="muted center">
                  Nothing here yet — add your first expense above.
                </td>
              </tr>
            )}
            {expenses.map((e) => (
              <tr key={e.id}>
                <td>{e.id}</td>
                <td>{e.date}</td>
                <td>
                  <span className={`badge badge-${e.category}`}>{e.category}</span>
                </td>
                <td>{e.description}</td>
                <td className="num">{pln(e.amount)}</td>
                <td>
                  <button className="danger" onClick={() => handleDelete(e.id)}>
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
