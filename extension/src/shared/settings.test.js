import { describe, expect, it } from "vitest";

import {
  getPermissionPattern,
  isLocalApiBaseUrl,
  isManagedLocalApiBaseUrl,
  loadSettings,
  normalizeApiBaseUrl,
  saveSettings,
} from "./settings.js";


function createStorage(initial = {}) {
  let data = { ...initial };
  return {
    async get(keys) {
      return Object.fromEntries(keys.filter((key) => key in data).map((key) => [key, data[key]]));
    },
    async set(next) {
      data = { ...data, ...next };
    },
    snapshot() {
      return data;
    },
  };
}

describe("extension settings", () => {
  it("normalizes supported local and HTTPS API base URLs", () => {
    expect(normalizeApiBaseUrl("http://127.0.0.1:8000/ ")).toBe("http://127.0.0.1:8000");
    expect(normalizeApiBaseUrl("https://api.example.com/prompt/ ")).toBe("https://api.example.com/prompt");
    expect(isLocalApiBaseUrl("http://localhost:8000")).toBe(true);
    expect(isManagedLocalApiBaseUrl("http://localhost:8000")).toBe(true);
    expect(isManagedLocalApiBaseUrl("http://localhost:9000")).toBe(false);
    expect(isManagedLocalApiBaseUrl("https://localhost:8000")).toBe(false);
    expect(getPermissionPattern("https://api.example.com/v1")).toBe("https://api.example.com/*");
  });

  it("rejects insecure remote and credential-bearing URLs", () => {
    expect(() => normalizeApiBaseUrl("http://api.example.com")).toThrow("必须使用 HTTPS");
    expect(() => normalizeApiBaseUrl("https://user:secret@example.com")).toThrow("不能包含凭据");
  });

  it("loads safe defaults and persists only enabled plus API base URL", async () => {
    const storage = createStorage({ enabled: false, apiBaseUrl: "not-a-url", ignored: "secret" });
    await expect(loadSettings(storage)).resolves.toEqual({
      enabled: false,
      apiBaseUrl: "http://127.0.0.1:8000",
    });

    await saveSettings({ enabled: true, apiBaseUrl: "https://api.example.com/" }, storage);
    expect(storage.snapshot()).toMatchObject({ enabled: true, apiBaseUrl: "https://api.example.com" });
  });
});
