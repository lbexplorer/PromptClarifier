const COMPOSER_SELECTORS = [
  "#prompt-textarea",
  "[data-testid='composer-input']",
  "main form textarea",
  "main form [contenteditable='true']",
  "form textarea[placeholder]",
  "form [contenteditable='true'][role='textbox']",
];


function normalizeEditableText(value) {
  return String(value || "").replace(/\r\n/g, "\n").replace(/\u00a0/g, " ");
}

function isTextArea(element) {
  return element instanceof HTMLTextAreaElement || element instanceof HTMLInputElement;
}

function isHorizontalFlex(element, windowRef) {
  const style = windowRef?.getComputedStyle?.(element);
  return style?.display?.includes("flex") && ["row", "row-reverse"].includes(style.flexDirection || "row");
}

function resolveComposerBoundary(input, documentRef) {
  let composerRoot = input.closest("[data-testid='composer']") || input.closest("form") || input.parentElement;
  let mountTarget = composerRoot?.parentElement || null;
  const windowRef = documentRef.defaultView;

  // Climb out of horizontal action rows so the injected host can occupy a full
  // line above the composer without moving or wrapping ChatGPT-owned controls.
  while (
    composerRoot
    && mountTarget
    && mountTarget !== documentRef.body
    && mountTarget !== documentRef.documentElement
    && isHorizontalFlex(mountTarget, windowRef)
  ) {
    composerRoot = mountTarget;
    mountTarget = composerRoot.parentElement;
  }

  if (!composerRoot || !mountTarget || mountTarget === documentRef.body || mountTarget === documentRef.documentElement) {
    return null;
  }
  return { input, composerRoot, mountTarget };
}

function contextScore(context, windowRef) {
  const rect = context.composerRoot.getBoundingClientRect();
  const viewportHeight = windowRef?.innerHeight || 0;
  const viewportWidth = windowRef?.innerWidth || 0;
  const intersectsViewport = rect.bottom > 0 && rect.top < viewportHeight && rect.right > 0 && rect.left < viewportWidth;
  const hasArea = rect.width > 0 && rect.height > 0;
  return (intersectsViewport ? 1_000_000 : 0) + (hasArea ? 100_000 : 0) + Math.max(0, rect.bottom);
}

export function sameComposerContext(left, right) {
  if (!left || !right) {
    return left === right;
  }
  return left.input === right.input
    && left.composerRoot === right.composerRoot
    && left.mountTarget === right.mountTarget;
}

function dispatchTextInput(element, text) {
  let beforeInput;
  try {
    beforeInput = new InputEvent("beforeinput", {
      bubbles: true,
      cancelable: true,
      composed: true,
      inputType: "insertText",
      data: text,
    });
  } catch {
    beforeInput = new Event("beforeinput", { bubbles: true, cancelable: true, composed: true });
  }
  const shouldApply = element.dispatchEvent(beforeInput);
  if (!shouldApply) {
    return false;
  }

  if (isTextArea(element)) {
    const prototype = element instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype;
    const valueSetter = Object.getOwnPropertyDescriptor(prototype, "value")?.set;
    valueSetter?.call(element, text);
  } else {
    let insertedByBrowser = false;
    if (typeof document.execCommand === "function") {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(element);
      selection?.removeAllRanges();
      selection?.addRange(range);
      insertedByBrowser = document.execCommand("insertText", false, text);
      selection?.removeAllRanges();
    }
    if (!insertedByBrowser || normalizeEditableText(element.innerText || element.textContent) !== text) {
      element.replaceChildren(document.createTextNode(text));
    }
  }

  let inputEvent;
  try {
    inputEvent = new InputEvent("input", {
      bubbles: true,
      composed: true,
      inputType: "insertText",
      data: text,
    });
  } catch {
    inputEvent = new Event("input", { bubbles: true, composed: true });
  }
  element.dispatchEvent(inputEvent);
  return true;
}

export class ChatGPTAdapter {
  constructor(documentRef = document) {
    this.document = documentRef;
    this.currentContext = null;
    this.observer = null;
    this.changeTimer = null;
    this.onComposerChange = null;
  }

  findComposer() {
    const contexts = [];
    const seenInputs = new Set();
    for (const selector of COMPOSER_SELECTORS) {
      const candidates = this.document.querySelectorAll(selector);
      for (const candidate of candidates) {
        if (seenInputs.has(candidate) || !candidate.isConnected || candidate.getAttribute("aria-hidden") === "true" || candidate.disabled) {
          continue;
        }
        seenInputs.add(candidate);
        if (candidate.id === "prompt-textarea" || candidate.closest("form")) {
          const context = resolveComposerBoundary(candidate, this.document);
          if (context) {
            contexts.push(context);
          }
        }
      }
    }
    const windowRef = this.document.defaultView;
    contexts.sort((left, right) => contextScore(right, windowRef) - contextScore(left, windowRef));
    return contexts[0] || null;
  }

  readPrompt(context = this.currentContext) {
    const composer = context?.input || context;
    if (!composer?.isConnected) {
      throw new Error("未找到可用的 ChatGPT 输入框。");
    }
    if (isTextArea(composer)) {
      return normalizeEditableText(composer.value);
    }
    return normalizeEditableText(composer.innerText || composer.textContent);
  }

  writePrompt(text, context = this.currentContext) {
    const composer = context?.input || context;
    if (!composer?.isConnected) {
      throw new Error("ChatGPT 输入框已发生变化，请重新操作。");
    }
    const nextText = normalizeEditableText(text);
    composer.focus();
    if (!dispatchTextInput(composer, nextText)) {
      throw new Error("网页阻止了提示词替换，请重新操作。");
    }
    composer.focus();
    return this.readPrompt(composer) === nextText;
  }

  focusPrompt(context = this.currentContext) {
    const composer = context?.input || context;
    composer?.focus?.();
  }

  observeComposer(callback) {
    this.dispose();
    this.onComposerChange = callback;

    const checkComposer = () => {
      this.changeTimer = null;
      const nextContext = this.findComposer();
      if (
        sameComposerContext(nextContext, this.currentContext)
        && nextContext?.input?.isConnected
        && nextContext?.composerRoot?.isConnected
        && nextContext?.mountTarget?.isConnected
      ) {
        return;
      }
      this.currentContext = nextContext;
      this.onComposerChange?.(nextContext);
    };

    const scheduleCheck = () => {
      if (this.changeTimer !== null) {
        return;
      }
      this.changeTimer = window.setTimeout(checkComposer, 80);
    };

    this.observer = new MutationObserver(scheduleCheck);
    this.observer.observe(this.document.documentElement, { childList: true, subtree: true });
    checkComposer();
    return () => this.dispose();
  }

  dispose() {
    this.observer?.disconnect();
    this.observer = null;
    if (this.changeTimer !== null) {
      window.clearTimeout(this.changeTimer);
      this.changeTimer = null;
    }
    this.onComposerChange = null;
    this.currentContext = null;
  }
}
