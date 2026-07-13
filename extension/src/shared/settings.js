import { DEFAULT_SETTINGS } from "./constants.js";


export function normalizeApiBaseUrl(value) {
  const rawValue = String(value || "").trim();
  if (!rawValue) {
    throw new Error("请输入后端地址。");
  }

  let url;
  try {
    url = new URL(rawValue);
  } catch {
    throw new Error("后端地址格式无效。");
  }

  const isLocalHost = url.hostname === "127.0.0.1" || url.hostname === "localhost";
  if (isLocalHost && url.protocol !== "http:" && url.protocol !== "https:") {
    throw new Error("本地后端只支持 HTTP 或 HTTPS。");
  }
  if (!isLocalHost && url.protocol !== "https:") {
    throw new Error("非本地后端必须使用 HTTPS。");
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new Error("后端地址不能包含凭据、查询参数或锚点。");
  }

  return `${url.origin}${url.pathname.replace(/\/+$/, "")}`;
}

export function getPermissionPattern(apiBaseUrl) {
  const url = new URL(normalizeApiBaseUrl(apiBaseUrl));
  return `${url.origin}/*`;
}

export function isLocalApiBaseUrl(apiBaseUrl) {
  const url = new URL(normalizeApiBaseUrl(apiBaseUrl));
  return url.hostname === "127.0.0.1" || url.hostname === "localhost";
}

export function isManagedLocalApiBaseUrl(apiBaseUrl) {
  if (!isLocalApiBaseUrl(apiBaseUrl)) {
    return false;
  }
  const url = new URL(normalizeApiBaseUrl(apiBaseUrl));
  return url.protocol === "http:" && (url.port || "80") === "8000";
}

export async function loadSettings(storageArea = globalThis.chrome?.storage?.local) {
  if (!storageArea) {
    return { ...DEFAULT_SETTINGS };
  }
  const stored = await storageArea.get(Object.keys(DEFAULT_SETTINGS));
  const enabled = typeof stored.enabled === "boolean" ? stored.enabled : DEFAULT_SETTINGS.enabled;

  let apiBaseUrl = DEFAULT_SETTINGS.apiBaseUrl;
  try {
    apiBaseUrl = normalizeApiBaseUrl(stored.apiBaseUrl || DEFAULT_SETTINGS.apiBaseUrl);
  } catch {
    // Invalid persisted data falls back to the safe local default.
  }

  return { enabled, apiBaseUrl };
}

export async function saveSettings(settings, storageArea = globalThis.chrome?.storage?.local) {
  const normalized = {
    enabled: Boolean(settings.enabled),
    apiBaseUrl: normalizeApiBaseUrl(settings.apiBaseUrl),
  };
  await storageArea?.set(normalized);
  return normalized;
}
