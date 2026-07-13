import { handleExtensionMessage } from "./message-handler.js";
import { toErrorPayload } from "../shared/errors.js";
import { MESSAGE_TYPES } from "../shared/constants.js";

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id) {
    sendResponse({ ok: false, error: { code: "UNTRUSTED_SENDER", message: "拒绝外部消息。", status: null } });
    return false;
  }

  const onBackendStatus = message?.type === MESSAGE_TYPES.OPTIMIZE_PROMPT && sender.tab?.id
    ? (status) => {
        chrome.tabs.sendMessage(sender.tab.id, {
          type: MESSAGE_TYPES.BACKEND_STATUS,
          requestId: message.requestId,
          status,
        }).catch(() => {});
      }
    : undefined;

  handleExtensionMessage(message, { onBackendStatus })
    .then(sendResponse)
    .catch((error) => sendResponse({ ok: false, error: toErrorPayload(error) }));
  return true;
});
