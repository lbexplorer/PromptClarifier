import { checkBackendRequest } from "./api.js";
import { optimizePromptWithRecovery } from "./backend-runtime.js";
import { stopBackendViaNativeHost } from "./native-host.js";
import { MESSAGE_TYPES } from "../shared/constants.js";
import { ExtensionRequestError } from "../shared/errors.js";


function validateRequestId(value) {
  return typeof value === "string" && value.length > 0 && value.length <= 128;
}

export async function handleExtensionMessage(
  message,
  {
    optimizePrompt = optimizePromptWithRecovery,
    checkBackend = checkBackendRequest,
    stopBackend = stopBackendViaNativeHost,
    onBackendStatus,
  } = {},
) {
  if (!message || typeof message !== "object") {
    throw new ExtensionRequestError("无效的扩展消息。", { code: "INVALID_MESSAGE" });
  }

  if (message.type === MESSAGE_TYPES.OPTIMIZE_PROMPT) {
    if (!validateRequestId(message.requestId)) {
      throw new ExtensionRequestError("优化请求缺少有效标识。", { code: "INVALID_MESSAGE" });
    }
    const data = onBackendStatus
      ? await optimizePrompt(message.rawPrompt, { onBackendStatus })
      : await optimizePrompt(message.rawPrompt);
    return { ok: true, requestId: message.requestId, data };
  }

  if (message.type === MESSAGE_TYPES.CHECK_BACKEND) {
    const data = await checkBackend();
    return { ok: true, data };
  }

  if (message.type === MESSAGE_TYPES.STOP_BACKEND) {
    const data = await stopBackend();
    return { ok: true, data };
  }

  throw new ExtensionRequestError("不支持的扩展消息类型。", { code: "UNKNOWN_MESSAGE" });
}
