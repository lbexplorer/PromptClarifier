import { describe, expect, it, vi } from "vitest";

import { NATIVE_HOST_NAME } from "../shared/constants.js";
import { ensureBackendViaNativeHost, stopBackendViaNativeHost } from "./native-host.js";


describe("Windows native host client", () => {
  it("sends only the fixed ensure action", async () => {
    const runtime = {
      sendNativeMessage: vi.fn().mockResolvedValue({ ok: true, status: "starting" }),
    };
    await expect(ensureBackendViaNativeHost({ runtime })).resolves.toMatchObject({ status: "starting" });
    expect(runtime.sendNativeMessage).toHaveBeenCalledWith(
      NATIVE_HOST_NAME,
      { action: "ensure_backend" },
    );
  });

  it("maps an absent host to the one-time installer instruction", async () => {
    const runtime = {
      sendNativeMessage: vi.fn().mockRejectedValue(
        new Error("Specified native messaging host not found."),
      ),
    };
    await expect(ensureBackendViaNativeHost({ runtime })).rejects.toMatchObject({
      code: "NATIVE_HOST_NOT_INSTALLED",
      message: expect.stringContaining("安装Windows本地增强模式.bat"),
    });
  });

  it("sends only the fixed stop action", async () => {
    const runtime = {
      sendNativeMessage: vi.fn().mockResolvedValue({ ok: true, status: "stopped" }),
    };
    await expect(stopBackendViaNativeHost({ runtime })).resolves.toMatchObject({ status: "stopped" });
    expect(runtime.sendNativeMessage).toHaveBeenCalledWith(
      NATIVE_HOST_NAME,
      { action: "stop_backend" },
    );
  });
});
