import { categoryOf, dayLabel, groupByDay, pln, plnFromGrosze, shortDate } from "../format.js";

// Expenses of the shown month, grouped by day (newest first).
// Desktop: a real table (ID, date, category, description, amount, actions).
// Phone: the same rows are restyled as two-line cards in styles.css.
export default function ExpenseTable({
  expenses,
  month,
  filter,
  clearFilter,
  onEdit,
  onDelete,
  isCurrentMonth,
  trashCount,
  openTrash,
}) {
  const shown = filter ? expenses.filter((e) => e.category === filter) : expenses;
  const groups = groupByDay(shown);

  return (
    <section className="card">
      <div className="section-head">
        <h2>Expenses</h2>
        <div className="head-actions">
          {filter && (
            <button type="button" className="chip active" onClick={clearFilter}>
              {categoryOf(filter).icon} {categoryOf(filter).label}
              <span aria-hidden="true">×</span>
            </button>
          )}
          <button type="button" className="chip" onClick={openTrash} title="Deleted expenses">
            🗑️ Trash{trashCount > 0 && <span className="count">{trashCount}</span>}
          </button>
        </div>
      </div>

      {shown.length === 0 ? (
        <div className="empty-state">
          <div className="empty-icon" aria-hidden="true">
            🪙
          </div>
          <p>
            {isCurrentMonth && !filter
              ? "Nothing here yet — type your first expense above."
              : `No expenses in ${month.label}${filter ? ` for ${categoryOf(filter).label}` : ""}.`}
          </p>
        </div>
      ) : (
        <table className="expenses">
          <thead>
            <tr>
              <th>ID</th>
              <th>Date</th>
              <th>Category</th>
              <th>Description</th>
              <th className="num">Amount</th>
              <th>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          {groups.map((g) => (
            <tbody key={g.date}>
              <tr className="day">
                <th colSpan={4} scope="rowgroup">
                  {dayLabel(g.date)}
                </th>
                <th className="num" colSpan={2}>
                  {plnFromGrosze(g.totalGrosze)}
                </th>
              </tr>
              {g.items.map((e) => {
                const cat = categoryOf(e.category);
                return (
                  <tr key={e.id} className="row" style={{ "--cat": `var(--cat-${e.category})` }}>
                    <td className="c-id">
                      #{e.id}
                      <span className="phone-only"> · {cat.label}</span>
                    </td>
                    <td className="c-date">{shortDate(e.date)}</td>
                    <td className="c-cat">
                      <span className="cat-icon" aria-hidden="true">
                        {cat.icon}
                      </span>
                      <span className="badge">{cat.label}</span>
                    </td>
                    <td className="c-desc">{e.description}</td>
                    <td className="num c-amount">{pln(e.amount)}</td>
                    <td className="c-actions">
                      <button
                        type="button"
                        className="icon-btn"
                        onClick={() => onEdit(e)}
                        aria-label={`Edit expense ${e.id}`}
                        title="Edit"
                      >
                        ✏️
                      </button>
                      <button
                        type="button"
                        className="icon-btn danger"
                        onClick={() => onDelete(e)}
                        aria-label={`Move expense ${e.id} to the trash`}
                        title="Move to trash"
                      >
                        🗑️
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          ))}
        </table>
      )}
    </section>
  );
}
