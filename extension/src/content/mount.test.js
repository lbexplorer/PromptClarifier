// @vitest-environment jsdom

import { afterEach, describe, expect, it } from "vitest";

import { createComposerMount, HOST_ATTRIBUTE } from "./mount.js";


afterEach(() => document.body.replaceChildren());

describe("composer mount", () => {
  it("mounts a normal-flow host immediately before the composer root", () => {
    const mountTarget = document.createElement("section");
    const composerRoot = document.createElement("form");
    const input = document.createElement("textarea");
    composerRoot.appendChild(input);
    mountTarget.appendChild(composerRoot);
    document.body.appendChild(mountTarget);

    const mounted = createComposerMount({ input, composerRoot, mountTarget }, ":host { color: red; }");

    expect(mountTarget.children[0]).toBe(mounted.host);
    expect(mountTarget.children[1]).toBe(composerRoot);
    expect(mounted.host.style.position).toBe("relative");
    expect(mounted.host.style.width).toBe("100%");
    expect(mounted.host.style.position).not.toBe("fixed");
    expect(mounted.mountNode.getRootNode()).toBe(mounted.host.shadowRoot);
  });

  it("keeps only one extension host when remounting", () => {
    const mountTarget = document.createElement("section");
    const composerRoot = document.createElement("form");
    const input = document.createElement("textarea");
    composerRoot.appendChild(input);
    mountTarget.appendChild(composerRoot);
    document.body.appendChild(mountTarget);
    const context = { input, composerRoot, mountTarget };

    createComposerMount(context, "");
    createComposerMount(context, "");

    expect(document.querySelectorAll(`[${HOST_ATTRIBUTE}]`)).toHaveLength(1);
  });
});
