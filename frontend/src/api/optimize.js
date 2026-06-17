/**
 * Submit a prompt optimization request to the backend API.
 *
 * @param {{raw_prompt: string, mode: string}} payload - Raw prompt text and the
 * selected optimization mode from the UI.
 * @returns {Promise<object>} Parsed OptimizeResponse returned by /api/optimize.
 * @throws {Error} Throws the backend error detail when the request fails.
 */
export async function optimizePrompt(payload) {
  const response = await fetch("/api/optimize", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "优化请求失败");
  }

  return data;
}

/**
 * Request a prompt construction trace without invoking the model.
 *
 * @param {{raw_prompt: string, mode: string}} payload - Raw prompt text and the
 * selected optimization mode from the UI.
 * @returns {Promise<object>} Parsed PromptBuildResult returned by
 * /api/debug/messages.
 * @throws {Error} Throws the backend error detail when the request fails.
 */
export async function debugPromptMessages(payload) {
  const response = await fetch("/api/debug/messages", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "提示词构建调试失败");
  }

  return data;
}
