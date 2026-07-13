import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";


const distRoot = resolve(import.meta.dirname, "..", "dist");
const manifestPath = resolve(distRoot, "manifest.json");
if (!existsSync(manifestPath)) {
  throw new Error("dist/manifest.json is missing");
}

const manifest = JSON.parse(readFileSync(manifestPath, "utf8"));
const requiredFiles = [
  manifest.background?.service_worker,
  manifest.options_ui?.page,
  ...(manifest.content_scripts || []).flatMap((entry) => entry.js || []),
].filter(Boolean);

for (const file of requiredFiles) {
  if (!existsSync(resolve(distRoot, file))) {
    throw new Error(`Manifest resource is missing: ${file}`);
  }
}

const permissions = new Set(manifest.permissions || []);
const forbiddenPermissions = ["tabs", "scripting", "cookies", "webRequest"];
for (const permission of forbiddenPermissions) {
  if (permissions.has(permission)) {
    throw new Error(`Forbidden permission found: ${permission}`);
  }
}
if (!permissions.has("nativeMessaging")) {
  throw new Error("Windows local enhancement requires nativeMessaging permission");
}

if ((manifest.host_permissions || []).some((pattern) => pattern.includes("https://*"))) {
  throw new Error("Broad HTTPS access must remain optional");
}
if (!(manifest.optional_host_permissions || []).includes("https://*/*")) {
  throw new Error("Optional HTTPS host permission is missing");
}

for (const page of ["options.html", "preview.html"]) {
  const html = readFileSync(resolve(distRoot, page), "utf8");
  if (/<script[^>]+src=["']https?:\/\//i.test(html)) {
    throw new Error(`Remote script found in ${page}`);
  }
}

console.log(`Verified ${requiredFiles.length} manifest resources and minimum permissions.`);
