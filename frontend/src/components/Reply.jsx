import { categoryOf, pln, shortDate } from "../format.js";

const ICONS = { ok: "✅", warn: "⚠️", error: "❌" };

// The agent's answer to the last command (or an error message).
export default function Reply({ reply, onClose }) {
  if (!reply) return null;
  return (
    <div className={`reply reply-${reply.kind}`} role="status">
      <span className="reply-icon" aria-hidden="true">
        {ICONS[reply.kind]}
      </span>
      <div className="reply-body">
        <div>{reply.text}</div>
        {reply.items?.length > 0 && (
          <ul className="reply-list">
            {reply.items.map((e) => (
              <li key={e.id}>
                <span aria-hidden="true">{categoryOf(e.category).icon}</span>
                <span className="grow">
                  {e.description} <span className="muted">· #{e.id} · {shortDate(e.date)}</span>
                </span>
                <strong>{pln(e.amount)}</strong>
              </li>
            ))}
          </ul>
        )}
        {reply.action && (
          <button type="button" className="chip reply-action" onClick={reply.action.run}>
            ↩ {reply.action.label}
          </button>
        )}
      </div>
      <button type="button" className="icon-btn close" onClick={onClose} aria-label="Dismiss">
        ×
      </button>
    </div>
  );
}
