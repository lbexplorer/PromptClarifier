import { ChatGPTAdapter } from "./chatgpt.js";


export function getSiteAdapter(locationRef = window.location, documentRef = document) {
  if (locationRef.hostname === "chatgpt.com") {
    return new ChatGPTAdapter(documentRef);
  }
  return null;
}
