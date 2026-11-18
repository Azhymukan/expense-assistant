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
    throw new Error(
      `Cannot reach the backend at ${API_URL}. Start it in the backend folder with ` +
        "`uvicorn app.main:app --reload` and reload this page.",
    );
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

export const fetchHealth = () => request("/health");

export const sendQuery = (text) =>
  request("/query", { method: "POST", body: JSON.stringify({ text }) });

// All expenses of one period (the table shows one month at a time, so there is no row cap).
export const fetchExpenses = (dateFrom, dateTo) =>
  request(`/expenses?date_from=${dateFrom}&date_to=${dateTo}`);

export const fetchSummary = (dateFrom, dateTo) =>
  request(`/expenses/summary?date_from=${dateFrom}&date_to=${dateTo}`);

// Delete = move to the trash; it can be restored or deleted for good from there.
export const deleteExpense = (id) => request(`/expenses/${id}`, { method: "DELETE" });
export const fetchTrash = () => request("/expenses/trash");
export const restoreExpense = (id) => request(`/expenses/${id}/restore`, { method: "POST" });
export const purgeExpense = (id) => request(`/expenses/${id}/permanent`, { method: "DELETE" });
export const emptyTrash = () => request("/expenses/trash", { method: "DELETE" });
