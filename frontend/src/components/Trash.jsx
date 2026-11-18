import { useEffect } from "react";
import { categoryOf, pln, shortDate } from "../format.js";

// Deleted expenses. Restore puts one back; "Delete forever" removes it from the database.
export default function Trash({ items, onRestore, onPurge, onEmpty, onClose }) {
  // Close with Escape.
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onClick={onClose}>
      <section
        className="card sheet"
        role="dialog"
        aria-modal="true"
        aria-label="Trash"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="section-head">
          <h2>🗑️ Trash</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close trash">
            ×
          </button>
        </div>
        <p className="muted small">
          Deleted expenses don't count in totals. Restore them, or delete them for good.
        </p>

        {items.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon" aria-hidden="true">
              ✨
            </div>
            <p>The trash is empty.</p>
          </div>
        ) : (
          <>
            <ul className="trash-list">
              {items.map((e) => {
                const cat = categoryOf(e.category);
                return (
                  <li key={e.id} style={{ "--cat": `var(--cat-${e.category})` }}>
                    <span className="cat-icon" aria-hidden="true">
                      {cat.icon}
                    </span>
                    <span className="grow">
                      <strong>{e.description}</strong>
                      <span className="muted small">
                        {" "}
                        · #{e.id} · {cat.label} · {shortDate(e.date)}
                      </span>
                    </span>
                    <strong className="nowrap">{pln(e.amount)}</strong>
                    <span className="trash-actions">
                      <button type="button" className="chip" onClick={() => onRestore(e)}>
                        ↩ Restore
                      </button>
                      <button type="button" className="chip danger" onClick={() => onPurge(e)}>
                        Delete forever
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
            <button type="button" className="chip danger empty-btn" onClick={onEmpty}>
              Empty trash ({items.length})
            </button>
          </>
        )}
      </section>
    </div>
  );
}
