// Formatting helpers shared by the components. No business logic here:
// all totals come from the backend (SQL); the UI only adds up a day's rows
// for the group header, using integer grosze so the sum is exact.

export const CATEGORIES = {
  food: { icon: "🍔", label: "Food" },
  transport: { icon: "🚗", label: "Transport" },
  entertainment: { icon: "🎬", label: "Entertainment" },
  bills: { icon: "🧾", label: "Bills" },
  shopping: { icon: "🛍️", label: "Shopping" },
  health: { icon: "💊", label: "Health" },
  other: { icon: "📦", label: "Other" },
};

export const categoryOf = (key) => CATEGORIES[key] ?? CATEGORIES.other;

// Amounts arrive from the API as strings ("42.50") to avoid float rounding in JSON.
export const pln = (amount) => `${Number(amount).toFixed(2)} PLN`;
export const plnFromGrosze = (grosze) => pln(grosze / 100);

const pad = (n) => String(n).padStart(2, "0");
const toISO = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

// "YYYY-MM-DD" -> local Date (new Date("2026-11-17") would be UTC midnight).
function parseISO(s) {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
}

// Month range in local time. offset 0 = this month, -1 = last month, ...
export function monthRange(offset) {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() + offset, 1);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0);
  return {
    from: toISO(first),
    to: toISO(last),
    label: first.toLocaleString("en", { month: "long", year: "numeric" }),
    short: first.toLocaleString("en", { month: "long" }),
  };
}

// "Today" / "Yesterday" / "Mon, 16 Nov"
export function dayLabel(iso) {
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (iso === toISO(today)) return "Today";
  if (iso === toISO(yesterday)) return "Yesterday";
  return parseISO(iso).toLocaleDateString("en", {
    weekday: "short",
    day: "numeric",
    month: "short",
  });
}

export const shortDate = (iso) =>
  parseISO(iso).toLocaleDateString("en", { day: "numeric", month: "short" });

// Rows come sorted newest first; group consecutive rows of the same day.
export function groupByDay(expenses) {
  const groups = [];
  for (const e of expenses) {
    const last = groups[groups.length - 1];
    if (last && last.date === e.date) {
      last.items.push(e);
      last.totalGrosze += e.amount_grosze;
    } else {
      groups.push({ date: e.date, items: [e], totalGrosze: e.amount_grosze });
    }
  }
  return groups;
}
