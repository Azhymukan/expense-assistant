// Small wrapper around fetch. Every error is turned into an Error with a
// human-readable message (FastAPI puts it in `detail`).
const API_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API_URL}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
  } catch {
    throw new Error("Cannot reach the backend. Is it running on " + API_URL + "?");
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = body?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg).join("; ")
          : `Request failed (HTTP ${res.status})`;
    throw new Error(message);
  }
  return body;
}

export const sendQuery = (text) =>
  request("/query", { method: "POST", body: JSON.stringify({ text }) });

// All expenses of one period (the table shows one month at a time, so there is no row cap).
export const fetchExpenses = (dateFrom, dateTo) =>
  request(`/expenses?date_from=${dateFrom}&date_to=${dateTo}`);

export const fetchSummary = (dateFrom, dateTo) =>
  request(`/expenses/summary?date_from=${dateFrom}&date_to=${dateTo}`);

export const deleteExpense = (id) => request(`/expenses/${id}`, { method: "DELETE" });
