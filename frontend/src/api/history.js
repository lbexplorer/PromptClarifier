/**
 * Load prompt history from the backend's local persistence file.
 *
 * @returns {Promise<object[]>} Persisted history records.
 * @throws {Error} Throws when the backend cannot return a valid history payload.
 */
export async function fetchHistoryRecords() {
  const response = await fetch("/api/history");
  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "历史记录读取失败");
  }

  return Array.isArray(data.records) ? data.records : [];
}

/**
 * Persist prompt history through the backend so records survive app restarts.
 *
 * @param {object[]} records - Frontend history records.
 * @returns {Promise<object[]>} Records acknowledged by the backend.
 * @throws {Error} Throws when the backend cannot persist history.
 */
export async function persistHistoryRecords(records) {
  const response = await fetch("/api/history", {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ records }),
  });
  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "历史记录保存失败");
  }

  return Array.isArray(data.records) ? data.records : [];
}
