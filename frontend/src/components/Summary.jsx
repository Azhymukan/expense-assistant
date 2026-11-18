import { categoryOf, pln } from "../format.js";

// Month total (from SQL), change vs the previous month and a bar per category.
// Tapping a category filters the expense table below.
export default function Summary({
  month,
  prevMonth,
  summary,
  prevSummary,
  offset,
  setOffset,
  filter,
  setFilter,
}) {
  const total = summary ? Number(summary.total) : 0;
  const prevTotal = prevSummary ? Number(prevSummary.total) : 0;
  // Percentage change is presentation only; both totals were computed by the backend.
  const change = prevTotal > 0 ? Math.round(((total - prevTotal) / prevTotal) * 100) : null;

  return (
    <section className="card summary">
      <div className="month-nav">
        <button
          type="button"
          className="icon-btn"
          aria-label="Previous month"
          onClick={() => setOffset((o) => o - 1)}
        >
          ‹
        </button>
        <h2>{month.label}</h2>
        <button
          type="button"
          className="icon-btn"
          aria-label="Next month"
          disabled={offset >= 0}
          onClick={() => setOffset((o) => o + 1)}
        >
          ›
        </button>
        {offset < 0 && (
          <button type="button" className="link" onClick={() => setOffset(0)}>
            Back to now
          </button>
        )}
      </div>

      <div className="total-row">
        <div className="total">{summary ? pln(summary.total) : "—"}</div>
        {summary && (
          <div className="total-meta">
            <span>
              {summary.count} {summary.count === 1 ? "expense" : "expenses"}
            </span>
            {change !== null && (
              <span className={`delta ${change > 0 ? "up" : "down"}`}>
                {change > 0 ? "▲" : change < 0 ? "▼" : "="} {Math.abs(change)}% vs{" "}
                {prevMonth.short}
              </span>
            )}
          </div>
        )}
      </div>

      {summary?.by_category.length ? (
        <ul className="bars">
          {summary.by_category.map((c) => {
            const meta = categoryOf(c.category);
            const share = total > 0 ? (Number(c.total) / total) * 100 : 0;
            const active = filter === c.category;
            return (
              <li key={c.category}>
                <button
                  type="button"
                  className={`bar-row${active ? " active" : ""}${filter && !active ? " dim" : ""}`}
                  style={{ "--cat": `var(--cat-${c.category})` }}
                  onClick={() => setFilter(active ? null : c.category)}
                  aria-pressed={active}
                  title={active ? "Show all categories" : `Show only ${meta.label}`}
                >
                  <span className="bar-icon" aria-hidden="true">
                    {meta.icon}
                  </span>
                  <span className="bar-label">
                    {meta.label} <span className="bar-pct">{Math.round(share)}%</span>
                  </span>
                  <span className="bar-amount">{pln(c.total)}</span>
                  {/* Full-width track so bars of all categories are comparable. */}
                  <span className="bar-track">
                    <span className="bar-fill" style={{ width: `${Math.max(share, 2)}%` }} />
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="muted">No expenses in {month.label}.</p>
      )}
    </section>
  );
}
