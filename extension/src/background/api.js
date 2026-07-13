import { REQUEST_TIMEOUT_MS } from "../shared/constants.js";
import { ExtensionRequestError } from "../shared/errors.js";
import { loadSettings } from "../shared/settings.js";


function joinApiUrl(baseUrl, path) {
  return `${baseUrl.replace(/\/+$/, "")}${path}`;
}

async function parseResponseBody(response) {
  try {
    return await response.json();
  } catch {
    throw new ExtensionRequestError("后端返回了无法解析的数据。", {
      code: "INVALID_RESPONSE",
      status: response.status,
    });
  }
}

function responseErrorMessage(status, data) {
  if (typeof data?.detail === "string" && data.detail.trim()) {
    return data.detail.trim();
  }
  if (status === 400) {
    return "输入内容无效，请检查后重试。";
  }
  if (status === 502 || status === 503) {
    return "模型或优化服务暂不可用，请稍后重试。";
  }
  return "优化请求失败，请稍后重试。";
}

export function normalizeOptimizeResponse(data) {
  const optimizedPrompt = typeof data?.optimized_prompt === "string" ? data.optimized_prompt.trim() : "";
  if (!optimizedPrompt) {
    throw new ExtensionRequestError("后端未返回有效的优化提示词。", { code: "INVALID_RESPONSE" });
  }

  return {
    optimized_prompt: optimizedPrompt,
    clarification: {
      confirmed: Array.isArray(data?.clarification?.confirmed)
        ? data.clarification.confirmed.filter((item) => typeof item === "string" && item.trim())
        : [],
      missing: Array.isArray(data?.clarification?.missing)
        ? data.clarification.missing.filter((item) => typeof item === "string" && item.trim())
        : [],
    },
    full_text: typeof data?.full_text === "string" ? data.full_text : "",
    mode: typeof data?.mode === "string" ? data.mode : "basic",
    model: typeof data?.model === "string" ? data.model : "",
    task_type: typeof data?.task_type === "string" ? data.task_type : "",
  };
}

export async function optimizePromptRequest(
  rawPrompt,
  {
    fetchImpl = fetch,
    storageArea = chrome.storage.local,
    timeoutMs = REQUEST_TIMEOUT_MS,
  } = {},
) {
  const prompt = typeof rawPrompt === "string" ? rawPrompt.trim() : "";
  if (!prompt) {
    throw new ExtensionRequestError("请先输入需要优化的提示词。", { code: "EMPTY_PROMPT" });
  }

  const { apiBaseUrl } = await loadSettings(storageArea);
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetchImpl(joinApiUrl(apiBaseUrl, "/api/optimize"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_prompt: prompt, mode: "basic" }),
      signal: controller.signal,
    });
    const data = await parseResponseBody(response);
    if (!response.ok) {
      throw new ExtensionRequestError(responseErrorMessage(response.status, data), {
        code: "BACKEND_ERROR",
        status: response.status,
      });
    }
    return normalizeOptimizeResponse(data);
  } catch (error) {
    if (error?.name === "AbortError") {
      throw new ExtensionRequestError("优化请求超时，请检查后端状态后重试。", { code: "TIMEOUT" });
    }
    if (error instanceof ExtensionRequestError) {
      throw error;
    }
    throw new ExtensionRequestError("无法连接优化服务，请检查后端是否已启动。", {
      code: "NETWORK_ERROR",
    });
  } finally {
    clearTimeout(timeoutId);
  }
}

export async function checkBackendRequest({ fetchImpl = fetch, storageArea = chrome.storage.local } = {}) {
  const { apiBaseUrl } = await loadSettings(storageArea);
  try {
    const response = await fetchImpl(joinApiUrl(apiBaseUrl, "/health"), { method: "GET" });
    const data = await parseResponseBody(response);
    if (!response.ok || data?.status !== "ok" || data?.service !== "promptclarifier") {
      throw new ExtensionRequestError("后端健康检查未通过。", {
        code: "HEALTH_CHECK_FAILED",
        status: response.status,
      });
    }
    return {
      status: "ok",
      service: "promptclarifier",
      managed: data?.managed === true,
      activeRequests: Number.isInteger(data?.active_requests) ? data.active_requests : 0,
      idleRemainingSeconds: Number.isInteger(data?.idle_remaining_seconds) ? data.idle_remaining_seconds : null,
      apiBaseUrl,
    };
  } catch (error) {
    if (error instanceof ExtensionRequestError) {
      throw error;
    }
    throw new ExtensionRequestError("无法连接后端，请确认服务已启动。", { code: "NETWORK_ERROR" });
  }
}
