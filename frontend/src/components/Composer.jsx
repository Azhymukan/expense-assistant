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
  {
    group: "Add",
    items: [
      "I spent 42.50 PLN on dinner yesterday",
      "Paid 89.99 for internet",
      "Wydałem 15 zł na kawę",
      "Потратил 200 злотых на такси",
    ],
  },
  {
    group: "Ask",
    items: [
      "How much did I spend on food this month?",
      "How much did I spend on transport in October?",
      "Show expenses from this week",
    ],
  },
  {
    group: "Change",
    items: ["Change expense 7 to 45 PLN", "Expense 3 was transport", "Delete expense 7"],
  },
];

// Browser speech-to-text (Web Speech API): Chrome, Edge, Safari; not Firefox.
// The browser only allows the microphone on HTTPS or http://localhost.
const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

const VOICE_LANGUAGES = [
  { code: "", label: "Auto (browser language)" },
  { code: "en-US", label: "English" },
  { code: "pl-PL", label: "Polski" },
  { code: "ru-RU", label: "Русский" },
];

// Why voice input failed, in words the user can act on. Keys are Web Speech API error codes.
const VOICE_ERRORS = {
  "not-allowed":
    "Microphone access is blocked. Click the 🔒 icon next to the address, allow the microphone " +
    "and try again. On Windows also check Settings → Privacy & security → Microphone.",
  "service-not-allowed": "This browser doesn't allow speech recognition here. Try Chrome or Edge.",
  "audio-capture":
    "No microphone was found. Check that it's connected and not used by another app.",
  network:
    "The browser's speech service couldn't be reached. It needs internet, and some browsers " +
    "(e.g. Brave) don't provide it. Try Chrome or Edge.",
  "no-speech": "I didn't hear anything. Tap 🎤 and start speaking right away.",
  "language-not-supported": "This voice language isn't supported. Pick another one under 💡.",
};

function voiceUnavailableReason() {
  if (!SpeechRecognition) {
    return "This browser doesn't support voice input. Use Chrome, Edge or Safari.";
  }
  if (!window.isSecureContext) {
    return (
      "Voice input needs a secure address. The browser blocks the microphone on " +
      `${window.location.origin}. It works at http://localhost:5173 on the computer ` +
      "running the app, or once the app is online with HTTPS."
    );
  }
  return null;
}

function loadVoiceLang() {
  try {
    return localStorage.getItem("voiceLang") ?? "";
  } catch {
    return "";
  }
}

export default function Composer({
  text,
  setText,
  sending,
  onSubmit,
  onCommand,
  inputRef,
  onVoiceError,
}) {
  const [showHelp, setShowHelp] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceLang, setVoiceLang] = useState(loadVoiceLang);
  const recognition = useRef(null);

  useEffect(() => () => recognition.current?.abort(), []);

  function changeVoiceLang(code) {
    setVoiceLang(code);
    try {
      localStorage.setItem("voiceLang", code);
    } catch {
      /* ignore */
    }
  }

  function toggleListening() {
    if (listening) {
      recognition.current?.stop();
      return;
    }
    // Explain instead of silently doing nothing (http on a phone, Firefox, ...).
    const reason = voiceUnavailableReason();
    if (reason) {
      onVoiceError(reason);
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = voiceLang || navigator.language || "en-US";
    rec.interimResults = false;
    rec.onresult = (ev) => {
      setText(ev.results[0][0].transcript);
      inputRef.current?.focus();
    };
    rec.onend = () => setListening(false);
    rec.onerror = (ev) => {
      setListening(false);
      if (ev.error !== "aborted") {
        onVoiceError(VOICE_ERRORS[ev.error] ?? `Voice input failed (${ev.error}).`);
      }
    };
    recognition.current = rec;
    try {
      rec.start();
      setListening(true);
    } catch (err) {
      onVoiceError(`Voice input couldn't start: ${err.message}`);
    }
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
        <button
          type="button"
          className={`icon-btn mic${listening ? " live" : ""}`}
          onClick={toggleListening}
          disabled={sending}
          aria-label={listening ? "Stop listening" : "Speak a command"}
          title={listening ? "Listening… tap to stop" : "Speak a command"}
        >
          🎤
        </button>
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
          <label className="voice-lang small">
            🎤 Voice language{" "}
            <select value={voiceLang} onChange={(e) => changeVoiceLang(e.target.value)}>
              {VOICE_LANGUAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.label}
                </option>
              ))}
            </select>
          </label>
          <p className="muted small">
            English, Polish or Russian. Amounts are in PLN. Each command is handled on its own,
            so always include the full information.
          </p>
        </div>
      )}
    </section>
  );
}
