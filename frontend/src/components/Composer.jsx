import { useEffect, useRef, useState } from "react";

// One-tap commands: short label on the button, the full sentence goes to the agent.
// "This month" is not here — the summary card always shows it.
const QUICK_ACTIONS = [
  { icon: "📅", label: "Today", command: "Show my expenses from today" },
  { icon: "🗓️", label: "This week", command: "Show my expenses from this week" },
  { icon: "🕒", label: "Last 5", command: "Show my last 5 expenses" },
  { icon: "📊", label: "Last month", command: "How much did I spend last month?" },
];

// Shown under "What can I type?" — tapping one puts it into the input to edit/send.
const EXAMPLES = [
  { group: "Add", items: ["I spent 42.50 PLN on dinner yesterday", "Paid 89.99 for internet", "Wydałem 15 zł na kawę", "Потратил 200 злотых на такси"] },
  { group: "Ask", items: ["How much did I spend on food this month?", "How much did I spend on transport in October?", "Show expenses from this week"] },
  { group: "Change", items: ["Change expense 7 to 45 PLN", "Expense 3 was transport", "Delete expense 7"] },
];

// Browser speech-to-text (Chrome, Edge, Safari). Needs HTTPS or localhost.
const SpeechRecognition =
  typeof window !== "undefined" && (window.SpeechRecognition || window.webkitSpeechRecognition);
const canListen = Boolean(SpeechRecognition) && window.isSecureContext;

export default function Composer({ text, setText, sending, onSubmit, onCommand, inputRef }) {
  const [showHelp, setShowHelp] = useState(false);
  const [listening, setListening] = useState(false);
  const recognition = useRef(null);

  useEffect(() => () => recognition.current?.abort(), []);

  function toggleListening() {
    if (listening) {
      recognition.current?.stop();
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = navigator.language || "en-US";
    rec.interimResults = false;
    rec.onresult = (ev) => setText(ev.results[0][0].transcript);
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recognition.current = rec;
    setListening(true);
    rec.start();
  }

  function pickExample(example) {
    setText(example);
    setShowHelp(false);
    inputRef.current?.focus();
  }

  return (
    <section className="card composer">
      <form className="command" onSubmit={onSubmit}>
        <input
          ref={inputRef}
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={listening ? "Listening…" : "e.g. I spent 42.50 PLN on dinner yesterday"}
          maxLength={500}
          disabled={sending}
          enterKeyHint="send"
          aria-label="Command"
        />
        {canListen && (
          <button
            type="button"
            className={`icon-btn mic${listening ? " live" : ""}`}
            onClick={toggleListening}
            disabled={sending}
            aria-label={listening ? "Stop listening" : "Speak a command"}
            title="Speak a command"
          >
            🎤
          </button>
        )}
        <button type="submit" className="send" disabled={sending || !text.trim()}>
          {sending ? (
            <span className="dots" aria-label="Thinking">
              <i />
              <i />
              <i />
            </span>
          ) : (
            "Send"
          )}
        </button>
      </form>

      <div className="chips">
        {QUICK_ACTIONS.map((a) => (
          <button
            key={a.label}
            type="button"
            className="chip"
            title={a.command}
            disabled={sending}
            onClick={() => onCommand(a.command)}
          >
            <span aria-hidden="true">{a.icon}</span> {a.label}
          </button>
        ))}
        <button
          type="button"
          className={`chip help${showHelp ? " active" : ""}`}
          onClick={() => setShowHelp((v) => !v)}
          aria-expanded={showHelp}
        >
          <span aria-hidden="true">💡</span> What can I type?
        </button>
      </div>

      {showHelp && (
        <div className="help-panel">
          {EXAMPLES.map((g) => (
            <div key={g.group}>
              <h3>{g.group}</h3>
              {g.items.map((ex) => (
                <button key={ex} type="button" className="example" onClick={() => pickExample(ex)}>
                  {ex}
                </button>
              ))}
            </div>
          ))}
          <p className="muted small">
            English, Polish or Russian. Amounts are in PLN. Each command is handled on its own,
            so always include the full information.
          </p>
        </div>
      )}
    </section>
  );
}
