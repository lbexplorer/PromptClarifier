// @vitest-environment jsdom

import { describe, expect, it, vi } from "vitest";

import { PromptClarifierController } from "./controller.js";


describe("PromptClarifierController", () => {
  it("invalidates responses after the active composer changes", () => {
    const first = document.createElement("textarea");
    const second = document.createElement("textarea");
    const firstRoot = document.createElement("form");
    const secondRoot = document.createElement("form");
    const mountTarget = document.createElement("section");
    firstRoot.appendChild(first);
    secondRoot.appendChild(second);
    mountTarget.append(firstRoot, secondRoot);
    document.body.appendChild(mountTarget);
    const firstContext = { input: first, composerRoot: firstRoot, mountTarget };
    const secondContext = { input: second, composerRoot: secondRoot, mountTarget };
    let observerCallback;
    const adapter = {
      observeComposer(callback) {
        observerCallback = callback;
        callback(firstContext);
        return vi.fn();
      },
      readPrompt: vi.fn(),
      writePrompt: vi.fn(),
      focusPrompt: vi.fn(),
      dispose: vi.fn(),
    };
    const controller = new PromptClarifierController(adapter);
    controller.start(() => {});
    const request = controller.beginRequest("request-1");
    expect(controller.isCurrent(request)).toBe(true);

    observerCallback(secondContext);
    expect(controller.isCurrent(request)).toBe(false);
  });
});
