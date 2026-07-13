import { resolve } from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";


export default defineConfig({
  plugins: [react()],
  publicDir: false,
  define: {
    "process.env.NODE_ENV": JSON.stringify("production"),
  },
  build: {
    outDir: "dist/assets",
    emptyOutDir: false,
    cssCodeSplit: false,
    minify: "esbuild",
    lib: {
      entry: resolve(import.meta.dirname, "src/content/index.jsx"),
      name: "PromptClarifierContent",
      formats: ["iife"],
      fileName: () => "content.js",
    },
  },
});
