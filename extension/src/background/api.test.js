import { describe, expect, it, vi } from "vitest";

import { checkBackendRequest, normalizeOptimizeResponse, optimizePromptRequest } from "./api.js";


function createStorage(apiBaseUrl = "http://127.0.0.1:8000") {
  return {
    async get() {
      return { enabled: true, apiBaseUrl };
    },
  };
}

function jsonResponse(data, { ok = true, status = 200 } = {}) {
  return {
    ok,
    status,
    async json() {
      return data;
    },
  };
}

describe("background API client", () => {
  it("always calls the existing optimize endpoint with basic mode", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({
      optimized_prompt: "优化后的提示词",
      clarification: { confirmed: ["目标"], missing: ["格式"] },
      full_text: "完整结果",
      mode: "basic",
      model: "Mock",
      task_type: "simple_task",
    }));

    const result = await optimizePromptRequest("  原始提示词  ", {
      fetchImpl,
      storageArea: createStorage(),
      timeoutMs: 1000,
    });

    expect(fetchImpl).toHaveBeenCalledOnce();
    const [url, request] = fetchImpl.mock.calls[0];
    expect(url).toBe("http://127.0.0.1:8000/api/optimize");
    expect(JSON.parse(request.body)).toEqual({ raw_prompt: "原始提示词", mode: "basic" });
    expect(result.optimized_prompt).toBe("优化后的提示词");
    expect(result.clarification.missing).toEqual(["格式"]);
  });

  it("maps backend errors without replacing the result", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(
      { detail: "LLM request failed" },
      { ok: false, status: 502 },
    ));

    await expect(optimizePromptRequest("测试", {
      fetchImpl,
      storageArea: createStorage(),
      timeoutMs: 1000,
    })).rejects.toMatchObject({ code: "BACKEND_ERROR", status: 502, message: "LLM request failed" });
  });

  it("rejects empty or invalid optimized prompt responses", async () => {
    expect(() => normalizeOptimizeResponse({ clarification: {} })).toThrow("未返回有效");
    await expect(optimizePromptRequest(" ", {
      fetchImpl: vi.fn(),
      storageArea: createStorage(),
    })).rejects.toMatchObject({ code: "EMPTY_PROMPT" });
  });

  it("checks the configured backend health endpoint", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({
      status: "ok",
      service: "promptclarifier",
      managed: true,
      active_requests: 0,
      idle_remaining_seconds: 900,
    }));
    await expect(checkBackendRequest({ fetchImpl, storageArea: createStorage("https://api.example.com") }))
      .resolves.toEqual({
        status: "ok",
        service: "promptclarifier",
        managed: true,
        activeRequests: 0,
        idleRemainingSeconds: 900,
        apiBaseUrl: "https://api.example.com",
      });
    expect(fetchImpl).toHaveBeenCalledWith("https://api.example.com/health", { method: "GET" });
  });

  it("rejects a different service that happens to answer on the configured port", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: "ok", service: "other-service" }));
    await expect(checkBackendRequest({ fetchImpl, storageArea: createStorage() }))
      .rejects.toMatchObject({ code: "HEALTH_CHECK_FAILED" });
  });
});
