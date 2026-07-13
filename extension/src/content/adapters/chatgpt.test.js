// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";

import { ChatGPTAdapter } from "./chatgpt.js";


afterEach(() => {
  document.body.replaceChildren();
  vi.useRealTimers();
});

describe("ChatGPTAdapter", () => {
  it("finds, reads and writes a textarea composer while dispatching input", () => {
    document.body.innerHTML = '<main><section><form><textarea id="prompt-textarea">原始内容</textarea></form></section></main>';
    const adapter = new ChatGPTAdapter(document);
    const context = adapter.findComposer();
    const composer = context.input;
    const inputListener = vi.fn();
    composer.addEventListener("input", inputListener);

    expect(context.composerRoot).toBe(composer.closest("form"));
    expect(context.mountTarget).toBe(composer.closest("section"));
    expect(adapter.readPrompt(context)).toBe("原始内容");
    expect(adapter.writePrompt("优化后\n第二行", context)).toBe(true);
    expect(composer.value).toBe("优化后\n第二行");
    expect(inputListener).toHaveBeenCalledOnce();
  });

  it("reads and writes a contenteditable composer", () => {
    const form = document.createElement("form");
    const composer = document.createElement("div");
    composer.id = "prompt-textarea";
    composer.setAttribute("contenteditable", "true");
    composer.textContent = "原始内容";
    form.appendChild(composer);
    const mountTarget = document.createElement("section");
    mountTarget.appendChild(form);
    document.body.appendChild(mountTarget);

    const adapter = new ChatGPTAdapter(document);
    const context = adapter.findComposer();
    expect(context.input).toBe(composer);
    expect(adapter.writePrompt("优化后的内容", context)).toBe(true);
    expect(composer.textContent).toBe("优化后的内容");
  });

  it("observes composer replacement without duplicate callbacks for the same node", async () => {
    vi.useFakeTimers();
    const adapter = new ChatGPTAdapter(document);
    const callback = vi.fn();
    adapter.observeComposer(callback);
    expect(callback).toHaveBeenLastCalledWith(null);

    document.body.innerHTML = '<main><section><form><textarea id="prompt-textarea">测试</textarea></form></section></main>';
    await Promise.resolve();
    await vi.advanceTimersByTimeAsync(100);
    expect(callback.mock.calls.at(-1)[0].input).toBe(document.getElementById("prompt-textarea"));
    expect(callback).toHaveBeenCalledTimes(2);

    document.body.appendChild(document.createElement("div"));
    await Promise.resolve();
    await vi.advanceTimersByTimeAsync(100);
    expect(callback).toHaveBeenCalledTimes(2);
    adapter.dispose();
  });

  it("selects the visible composer nearest the viewport bottom when multiple inputs exist", () => {
    document.body.innerHTML = `
      <main>
        <section><form><textarea id="prompt-textarea">旧输入框</textarea></form></section>
        <section><form><textarea data-testid="composer-input">当前输入框</textarea></form></section>
      </main>
    `;
    const inputs = document.querySelectorAll("textarea");
    inputs[0].closest("form").getBoundingClientRect = () => ({ top: -100, bottom: -40, left: 0, right: 700, width: 700, height: 60 });
    inputs[1].closest("form").getBoundingClientRect = () => ({ top: 700, bottom: 780, left: 200, right: 900, width: 700, height: 80 });

    const adapter = new ChatGPTAdapter(document);
    expect(adapter.findComposer().input).toBe(inputs[1]);
  });
});
