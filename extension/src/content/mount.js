export const HOST_ATTRIBUTE = "data-promptclarifier-host";


export function createComposerMount(context, injectedStyles, documentRef = document) {
  if (!context?.composerRoot?.isConnected || !context?.mountTarget?.isConnected) {
    throw new Error("ChatGPT 输入框容器已发生变化。");
  }

  documentRef.querySelector(`[${HOST_ATTRIBUTE}]`)?.remove();
  const host = documentRef.createElement("div");
  host.setAttribute(HOST_ATTRIBUTE, "true");
  host.style.display = "block";
  host.style.width = "100%";
  host.style.minWidth = "0";
  host.style.position = "relative";
  host.style.zIndex = "20";
  host.style.alignSelf = "stretch";

  const shadowRoot = host.attachShadow({ mode: "open" });
  const style = documentRef.createElement("style");
  style.textContent = injectedStyles;
  const mountNode = documentRef.createElement("div");
  shadowRoot.append(style, mountNode);

  context.mountTarget.insertBefore(host, context.composerRoot);
  return { host, mountNode };
}
