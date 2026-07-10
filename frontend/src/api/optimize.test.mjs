import assert from "node:assert/strict";
import { optimizePrompt } from "./optimize.js";

const originalFetch = globalThis.fetch;

try {
  let requestedUrl = "";
  let requestedBody = null;

  globalThis.fetch = async (url, options) => {
    requestedUrl = url;
    requestedBody = JSON.parse(options.body);
    return new Response(
      JSON.stringify({
        mode: "basic",
        model: "Mock",
        task_type: "simple_task",
        optimized_prompt: "优化结果",
        clarification: { confirmed: ["目标"], missing: ["风格"] },
        full_text: "完整结果",
        evaluation: null,
      }),
      {
        status: 200,
        headers: { "Content-Type": "application/json" },
      },
    );
  };

  const result = await optimizePrompt({ raw_prompt: "帮我优化", mode: "auto" });

  assert.equal(requestedUrl, "/api/optimize");
  assert.deepEqual(requestedBody, { raw_prompt: "帮我优化", mode: "auto" });
  assert.equal(result.optimized_prompt, "优化结果");
  assert.equal(result.mode, "basic");
} finally {
  globalThis.fetch = originalFetch;
}
