import { useCallback, useEffect, useRef, useState } from "react";

import { MESSAGE_TYPES } from "../../shared/constants.js";
import { ErrorPanel } from "./ErrorPanel.jsx";
import { OptimizeButton } from "./OptimizeButton.jsx";
import { ProgressPanel } from "./ProgressPanel.jsx";
import { ResultPopover } from "./ResultPopover.jsx";
import { StatusToast } from "./StatusToast.jsx";


function createRequestId() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function nowMilliseconds() {
  return globalThis.performance?.now?.() ?? Date.now();
}

async function copyText(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const element = document.createElement("textarea");
  element.value = text;
  element.style.position = "fixed";
  element.style.opacity = "0";
  document.body.appendChild(element);
  element.select();
  document.execCommand("copy");
  element.remove();
}

export function InjectedApp({ context, controller, sendMessage = (message) => chrome.runtime.sendMessage(message) }) {
  const [status, setStatus] = useState("idle");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState(null);
  const [isCompact, setIsCompact] = useState(false);
  const [backendStage, setBackendStage] = useState("connecting");
  const activeRequestRef = useRef(null);
  const originalPromptRef = useRef("");
  const toastTimerRef = useRef(null);

  const updateButtonMode = useCallback(() => {
    if (context?.composerRoot?.isConnected) {
      const width = context.composerRoot.getBoundingClientRect().width || context.composerRoot.clientWidth;
      if (width > 0) {
        setIsCompact(width < 560);
      }
    }
  }, [context]);

  useEffect(() => {
    updateButtonMode();
    const resizeObserver = typeof ResizeObserver === "function" ? new ResizeObserver(updateButtonMode) : null;
    resizeObserver?.observe(context.composerRoot);
    window.addEventListener("resize", updateButtonMode);
    return () => {
      resizeObserver?.disconnect();
      window.removeEventListener("resize", updateButtonMode);
    };
  }, [context, updateButtonMode]);

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === "Escape" && (status === "result" || status === "error")) {
        setStatus("idle");
        setResult(null);
        setError("");
        controller.focusPrompt();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [controller, status]);

  useEffect(() => () => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
  }, []);

  useEffect(() => {
    if (!globalThis.chrome?.runtime?.onMessage) {
      return undefined;
    }
    const listener = (message, sender) => {
      if (sender.id !== chrome.runtime.id
        || message?.type !== MESSAGE_TYPES.BACKEND_STATUS
        || message.requestId !== activeRequestRef.current?.requestId) {
        return;
      }
      setBackendStage(message.status);
    };
    chrome.runtime.onMessage.addListener(listener);
    return () => chrome.runtime.onMessage.removeListener(listener);
  }, []);

  function showToast(nextToast, duration = 2200) {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
    }
    setToast(nextToast);
    if (duration > 0) {
      toastTimerRef.current = window.setTimeout(() => {
        setToast(null);
        if (nextToast.kind === "replaced") {
          setStatus("idle");
        }
      }, duration);
    }
  }

  async function handleOptimize() {
    if (status === "reading" || status === "optimizing" || status === "replacing") {
      return;
    }
    const optimizationStartedAt = nowMilliseconds();
    setError("");
    setResult(null);
    setToast(null);
    setBackendStage("connecting");
    setStatus("reading");

    let rawPrompt;
    try {
      rawPrompt = controller.readPrompt().trim();
      if (!rawPrompt) {
        throw new Error("请先输入需要优化的提示词。");
      }
    } catch (readError) {
      setError(readError.message || "读取输入框失败。");
      setStatus("error");
      return;
    }

    const requestId = createRequestId();
    const request = controller.beginRequest(requestId);
    activeRequestRef.current = request;
    setStatus("optimizing");

    try {
      const response = await sendMessage({
        type: MESSAGE_TYPES.OPTIMIZE_PROMPT,
        requestId,
        rawPrompt,
      });
      if (!controller.isCurrent(request) || activeRequestRef.current !== request) {
        return;
      }
      if (!response?.ok || response.requestId !== requestId) {
        throw new Error(response?.error?.message || "优化请求失败，请稍后重试。");
      }
      setResult({
        ...response.data,
        client_elapsed_ms: Math.max(0, Math.round(nowMilliseconds() - optimizationStartedAt)),
      });
      setStatus("result");
    } catch (requestError) {
      if (!controller.isCurrent(request)) {
        return;
      }
      setError(requestError.message || "无法连接优化服务。");
      setStatus("error");
    }
  }

  async function handleReplace() {
    if (!result?.optimized_prompt) {
      return;
    }
    setStatus("replacing");
    try {
      originalPromptRef.current = controller.readPrompt();
      const replaced = controller.writePrompt(result.optimized_prompt);
      if (!replaced) {
        throw new Error("网页未接受替换内容，请重试。");
      }
      setResult(null);
      setStatus("replaced");
      showToast({ kind: "replaced", message: "已替换为优化后的提示词" }, 8000);
    } catch (replaceError) {
      setError(replaceError.message || "替换输入框失败。");
      setStatus("error");
    }
  }

  async function handleUndo() {
    try {
      controller.writePrompt(originalPromptRef.current);
      setToast(null);
      setStatus("idle");
      controller.focusPrompt();
    } catch (undoError) {
      setError(undoError.message || "撤销失败。");
      setStatus("error");
    }
  }

  async function handleCopy() {
    try {
      await copyText(result.optimized_prompt);
      showToast({ kind: "copied", message: "优化后的提示词已复制" });
    } catch {
      setError("复制失败，请手动选择文本复制。");
      setStatus("error");
    }
  }

  function handleClose() {
    activeRequestRef.current = null;
    setStatus("idle");
    setResult(null);
    setError("");
    controller.focusPrompt();
  }

  return (
    <div className="pc-extension-stack">
      {status === "optimizing" && <ProgressPanel backendStage={backendStage} />}
      {status === "result" && result && (
        <ResultPopover
          result={result}
          onReplace={handleReplace}
          onCopy={handleCopy}
          onClose={handleClose}
        />
      )}
      {status === "error" && (
        <ErrorPanel message={error} onRetry={handleOptimize} onClose={handleClose} />
      )}
      {toast && (
        <StatusToast
          message={toast.message}
          actionLabel={toast.kind === "replaced" ? "撤销" : ""}
          onAction={toast.kind === "replaced" ? handleUndo : undefined}
        />
      )}
      <div className="pc-toolbar-row">
        <OptimizeButton status={status} compact={isCompact} onClick={handleOptimize} />
      </div>
    </div>
  );
}
