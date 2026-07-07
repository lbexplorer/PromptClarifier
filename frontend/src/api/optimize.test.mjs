import assert from "node:assert/strict";
import { optimizePromptStream } from "./optimize.js";

const originalFetch = globalThis.fetch;

try {
  const chunks = [
    { type: "meta", mode: "basic", model: "Mock", task_type: "simple_task" },
    { type: "token", text: "优化" },
    { type: "token", text: "结果" },
    {
      type: "done",
      response: {
        mode: "basic",
        model: "Mock",
        task_type: "simple_task",
        optimized_prompt: "优化结果",
        clarification: { confirmed: ["目标"], missing: ["风格"] },
        full_text: "完整结果",
        evaluation: null,
      },
    },
  ];

  globalThis.fetch = async () =>
    new Response(chunks.map((chunk) => `${JSON.stringify(chunk)}\n`).join(""), {
      status: 200,
      headers: { "Content-Type": "application/x-ndjson" },
    });

  const tokens = [];
  const result = await optimizePromptStream(
    { raw_prompt: "帮我优化", mode: "auto" },
    {
      onToken: (token) => tokens.push(token),
    },
  );

  assert.deepEqual(tokens, ["优化", "结果"]);
  assert.equal(result.optimized_prompt, "优化结果");
  assert.equal(result.mode, "basic");
} finally {
  globalThis.fetch = originalFetch;
}
