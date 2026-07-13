import { BACKEND_START_TIMEOUT_MS } from "../shared/constants.js";
import { ExtensionRequestError } from "../shared/errors.js";
import { isManagedLocalApiBaseUrl, loadSettings } from "../shared/settings.js";
import { checkBackendRequest, optimizePromptRequest } from "./api.js";
import { ensureBackendViaNativeHost } from "./native-host.js";


function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

export async function waitForBackend({
  checkBackend = checkBackendRequest,
  wait = delay,
  timeoutMs = BACKEND_START_TIMEOUT_MS,
  intervalMs = 750,
} = {}) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  do {
    try {
      return await checkBackend();
    } catch (error) {
      lastError = error;
    }
    await wait(intervalMs);
  } while (Date.now() < deadline);

  throw new ExtensionRequestError("本地后端启动超时，请稍后重试或手动启动后端。", {
    code: "BACKEND_START_TIMEOUT",
    status: lastError?.status ?? null,
  });
}

export async function optimizePromptWithRecovery(rawPrompt, {
  optimizePrompt = optimizePromptRequest,
  checkBackend = checkBackendRequest,
  ensureNativeBackend = ensureBackendViaNativeHost,
  loadSettingsImpl = loadSettings,
  onBackendStatus = () => {},
  waitOptions = {},
} = {}) {
  try {
    return await optimizePrompt(rawPrompt);
  } catch (error) {
    // Native startup is a local-only recovery path. HTTPS backends keep their normal error behavior.
    if (error?.code !== "NETWORK_ERROR") {
      throw error;
    }
    const { apiBaseUrl } = await loadSettingsImpl();
    if (!isManagedLocalApiBaseUrl(apiBaseUrl)) {
      throw error;
    }

    onBackendStatus("starting");
    await ensureNativeBackend();
    await waitForBackend({ checkBackend, ...waitOptions });
    onBackendStatus("ready");
    return optimizePrompt(rawPrompt);
  }
}
