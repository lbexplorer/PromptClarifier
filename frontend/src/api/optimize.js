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
 * Submit a streaming prompt optimization request to the backend API.
 *
 * @param {{raw_prompt: string, mode: string}} payload - Raw prompt text and mode.
 * @param {{onMeta?: Function, onToken?: Function}} callbacks - Stream callbacks.
 * @returns {Promise<object>} Final OptimizeResponse from the `done` event.
 * @throws {Error} Throws when the stream fails or does not produce a final response.
 */
export async function optimizePromptStream(payload, callbacks = {}) {
  const response = await fetch("/api/optimize/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || "流式优化请求失败");
  }

  if (!response.body?.getReader) {
    throw new Error("当前环境不支持流式读取");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResponse = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) {
      break;
    }

    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() || "";

    for (const line of lines) {
      const event = parseStreamEvent(line);
      if (!event) {
        continue;
      }

      if (event.type === "meta") {
        callbacks.onMeta?.(event);
      } else if (event.type === "token") {
        callbacks.onToken?.(event.text || "");
      } else if (event.type === "done") {
        finalResponse = event.response;
      } else if (event.type === "error") {
        throw new Error(event.detail || "流式优化失败");
      }
    }
  }

  buffer += decoder.decode();
  const trailingEvent = parseStreamEvent(buffer);
  if (trailingEvent?.type === "done") {
    finalResponse = trailingEvent.response;
  } else if (trailingEvent?.type === "error") {
    throw new Error(trailingEvent.detail || "流式优化失败");
  }

  if (!finalResponse) {
    throw new Error("流式优化未返回最终结果");
  }

  return finalResponse;
}

function parseStreamEvent(line) {
  const text = line.trim();
  if (!text) {
    return null;
  }

  try {
    return JSON.parse(text);
  } catch (error) {
    throw new Error("流式优化返回了无效事件");
  }
}

/**
 * Analyze an optimized prompt without running optimization again.
 *
 * @param {{raw_prompt: string, optimized_prompt: string, mode: string, task_type: string, evaluator_mode?: string}} payload
 * - Original and optimized prompt context for the rule-based evaluator.
 * @returns {Promise<object>} Parsed PromptEvaluation returned by /api/evaluate.
 * @throws {Error} Throws the backend error detail when the request fails.
 */
export async function evaluatePrompt(payload) {
  const response = await fetch("/api/evaluate", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "提示词分析失败");
  }

  return data;
}

/**
 * Run one user-triggered iterative optimization pass.
 *
 * @param {object} payload - Previous prompt version, analysis context, and
 * optional Human Guidance answer.
 * @returns {Promise<object>} Parsed IterationResponse returned by /api/iterate.
 * @throws {Error} Throws the backend error detail when the request fails.
 */
export async function iteratePrompt(payload) {
  const response = await fetch("/api/iterate", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  const data = await response.json();

  if (!response.ok) {
    throw new Error(data.detail || "迭代优化请求失败");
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
