import { createRoot } from "react-dom/client";

import injectedStyles from "./styles/injected.css?inline";
import { getSiteAdapter } from "./adapters/registry.js";
import { PromptClarifierController } from "./controller.js";
import { InjectedApp } from "./components/InjectedApp.jsx";
import { createComposerMount } from "./mount.js";
import { loadSettings } from "../shared/settings.js";


async function bootstrap() {
  const adapter = getSiteAdapter();
  if (!adapter) {
    return;
  }

  const controller = new PromptClarifierController(adapter);
  let mounted = null;
  let running = false;

  function unmount() {
    mounted?.root.unmount();
    mounted?.host.remove();
    mounted = null;
  }

  function handleComposerChange(context) {
    unmount();
    if (!context) {
      return;
    }
    const composerMount = createComposerMount(context, injectedStyles);
    mounted = { host: composerMount.host, root: createRoot(composerMount.mountNode) };
    mounted.root.render(<InjectedApp context={context} controller={controller} />);
  }

  async function applySettings() {
    const settings = await loadSettings();
    if (settings.enabled && !running) {
      running = true;
      controller.start(handleComposerChange);
    } else if (!settings.enabled && running) {
      running = false;
      controller.stop();
      unmount();
    }
  }

  await applySettings();
  const handleStorageChange = (changes, areaName) => {
    if (areaName === "local" && changes.enabled) {
      applySettings().catch(() => {});
    }
  };
  chrome.storage.onChanged.addListener(handleStorageChange);

  window.addEventListener("pagehide", () => {
    chrome.storage.onChanged.removeListener(handleStorageChange);
    controller.dispose();
    unmount();
  }, { once: true });
}

bootstrap().catch(() => {
  // A content-script bootstrap failure must not affect the host page.
});
