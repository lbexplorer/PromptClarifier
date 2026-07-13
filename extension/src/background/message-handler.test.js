import { describe, expect, it, vi } from "vitest";

import { MESSAGE_TYPES } from "../shared/constants.js";
import { handleExtensionMessage } from "./message-handler.js";


describe("extension message handler", () => {
  it("accepts only a prompt and request id for optimization", async () => {
    const optimizePrompt = vi.fn().mockResolvedValue({ optimized_prompt: "结果" });
    const response = await handleExtensionMessage({
      type: MESSAGE_TYPES.OPTIMIZE_PROMPT,
      requestId: "request-1",
      rawPrompt: "原始输入",
      mode: "professional",
      url: "https://untrusted.example.com",
    }, { optimizePrompt });

    expect(optimizePrompt).toHaveBeenCalledWith("原始输入");
    expect(response).toEqual({
      ok: true,
      requestId: "request-1",
      data: { optimized_prompt: "结果" },
    });
  });

  it("rejects missing request ids and unknown message types", async () => {
    await expect(handleExtensionMessage({ type: MESSAGE_TYPES.OPTIMIZE_PROMPT, rawPrompt: "测试" }))
      .rejects.toMatchObject({ code: "INVALID_MESSAGE" });
    await expect(handleExtensionMessage({ type: "FETCH_ARBITRARY_URL" }))
      .rejects.toMatchObject({ code: "UNKNOWN_MESSAGE" });
  });

  it("runs health checks without accepting a caller-provided URL", async () => {
    const checkBackend = vi.fn().mockResolvedValue({ status: "ok" });
    const result = await handleExtensionMessage({
      type: MESSAGE_TYPES.CHECK_BACKEND,
      url: "https://untrusted.example.com",
    }, { checkBackend });
    expect(checkBackend).toHaveBeenCalledWith();
    expect(result.ok).toBe(true);
  });

  it("stops only through the fixed native host operation", async () => {
    const stopBackend = vi.fn().mockResolvedValue({ status: "stopped", message: "已停止" });
    const result = await handleExtensionMessage({
      type: MESSAGE_TYPES.STOP_BACKEND,
      url: "https://untrusted.example.com",
      command: "Stop-Process",
    }, { stopBackend });
    expect(stopBackend).toHaveBeenCalledWith();
    expect(result).toEqual({ ok: true, data: { status: "stopped", message: "已停止" } });
  });
});
