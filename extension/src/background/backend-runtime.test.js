import { describe, expect, it, vi } from "vitest";

import { ExtensionRequestError } from "../shared/errors.js";
import { optimizePromptWithRecovery } from "./backend-runtime.js";


function networkError() {
  return new ExtensionRequestError("offline", { code: "NETWORK_ERROR" });
}

describe("backend runtime recovery", () => {
  it("uses an already running backend without touching the native host", async () => {
    const optimizePrompt = vi.fn().mockResolvedValue({ optimized_prompt: "结果" });
    const ensureNativeBackend = vi.fn();
    await expect(optimizePromptWithRecovery("输入", {
      optimizePrompt,
      ensureNativeBackend,
    })).resolves.toEqual({ optimized_prompt: "结果" });
    expect(ensureNativeBackend).not.toHaveBeenCalled();
  });

  it("starts a missing local backend and retries the original request", async () => {
    const optimizePrompt = vi.fn()
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce({ optimized_prompt: "自动恢复后的结果" });
    const ensureNativeBackend = vi.fn().mockResolvedValue({ ok: true, status: "starting" });
    const checkBackend = vi.fn()
      .mockRejectedValueOnce(networkError())
      .mockResolvedValueOnce({ status: "ok" });
    const onBackendStatus = vi.fn();

    const result = await optimizePromptWithRecovery("输入", {
      optimizePrompt,
      ensureNativeBackend,
      checkBackend,
      loadSettingsImpl: vi.fn().mockResolvedValue({ apiBaseUrl: "http://127.0.0.1:8000" }),
      onBackendStatus,
      waitOptions: { wait: vi.fn(), intervalMs: 0, timeoutMs: 1000 },
    });

    expect(result.optimized_prompt).toBe("自动恢复后的结果");
    expect(optimizePrompt).toHaveBeenCalledTimes(2);
    expect(ensureNativeBackend).toHaveBeenCalledOnce();
    expect(onBackendStatus.mock.calls.map(([status]) => status)).toEqual(["starting", "ready"]);
  });

  it("does not invoke a local host for an HTTPS backend", async () => {
    const ensureNativeBackend = vi.fn();
    await expect(optimizePromptWithRecovery("输入", {
      optimizePrompt: vi.fn().mockRejectedValue(networkError()),
      ensureNativeBackend,
      loadSettingsImpl: vi.fn().mockResolvedValue({ apiBaseUrl: "https://api.example.com" }),
    })).rejects.toMatchObject({ code: "NETWORK_ERROR" });
    expect(ensureNativeBackend).not.toHaveBeenCalled();
  });

  it("does not start the managed backend for a custom local port", async () => {
    const ensureNativeBackend = vi.fn();
    await expect(optimizePromptWithRecovery("输入", {
      optimizePrompt: vi.fn().mockRejectedValue(networkError()),
      ensureNativeBackend,
      loadSettingsImpl: vi.fn().mockResolvedValue({ apiBaseUrl: "http://localhost:9000" }),
    })).rejects.toMatchObject({ code: "NETWORK_ERROR" });
    expect(ensureNativeBackend).not.toHaveBeenCalled();
  });
});
