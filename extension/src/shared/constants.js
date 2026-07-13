export const DEFAULT_SETTINGS = Object.freeze({
  enabled: true,
  apiBaseUrl: "http://127.0.0.1:8000",
});

export const MESSAGE_TYPES = Object.freeze({
  OPTIMIZE_PROMPT: "OPTIMIZE_PROMPT",
  CHECK_BACKEND: "CHECK_BACKEND",
  STOP_BACKEND: "STOP_BACKEND",
  BACKEND_STATUS: "BACKEND_STATUS",
});

export const REQUEST_TIMEOUT_MS = 100_000;
export const NATIVE_HOST_NAME = "com.promptclarifier.launcher";
export const BACKEND_START_TIMEOUT_MS = 30_000;

export const CHATGPT_ORIGIN = "https://chatgpt.com";
