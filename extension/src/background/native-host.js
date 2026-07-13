import { NATIVE_HOST_NAME } from "../shared/constants.js";
import { ExtensionRequestError } from "../shared/errors.js";


function isMissingNativeHostError(error) {
  const message = String(error?.message || error || "").toLowerCase();
  return message.includes("native messaging host not found")
    || message.includes("specified native messaging host")
    || message.includes("access to the specified native messaging host is forbidden");
}

export async function ensureBackendViaNativeHost({ runtime = chrome.runtime } = {}) {
  return sendNativeHostAction("ensure_backend", { runtime });
}

async function sendNativeHostAction(action, { runtime = chrome.runtime } = {}) {
  let response;
  try {
    response = await runtime.sendNativeMessage(NATIVE_HOST_NAME, { action });
  } catch (error) {
    if (isMissingNativeHostError(error)) {
      throw new ExtensionRequestError(
        "未安装 Windows 本地增强模式。请运行项目根目录的“安装Windows本地增强模式.bat”完成一次性安装；也可以手动启动后端。",
        { code: "NATIVE_HOST_NOT_INSTALLED" },
      );
    }
    throw new ExtensionRequestError("本地增强模式启动失败，请重新安装或手动启动后端。", {
      code: "NATIVE_HOST_FAILED",
    });
  }

  if (!response?.ok) {
    throw new ExtensionRequestError(
      typeof response?.message === "string" && response.message.trim()
        ? response.message.trim()
        : "本地增强模式未能启动后端。",
      { code: "NATIVE_HOST_FAILED" },
    );
  }
  return response;
}

export async function stopBackendViaNativeHost({ runtime = chrome.runtime } = {}) {
  return sendNativeHostAction("stop_backend", { runtime });
}
