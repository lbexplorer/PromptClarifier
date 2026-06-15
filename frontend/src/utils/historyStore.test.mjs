import assert from "node:assert/strict";
import {
  createHistoryRecord,
  filterHistoryRecords,
  getNextVersion,
  groupHistoryRecords,
  updateHistoryRecord,
} from "./historyStore.js";

const firstResponse = {
  mode: "basic",
  model: "DeepSeek V4 Flash",
  task_type: "simple_task",
  optimized_prompt: "优化后的提示词",
  clarification: {
    confirmed: ["目标"],
    missing: ["长度"],
  },
  full_text: "完整结果",
};

const firstRecord = createHistoryRecord({
  rawPrompt: "帮我优化页面",
  requestedMode: "auto",
  response: firstResponse,
  existingRecords: [],
  now: "2026-06-15T02:00:00.000Z",
});

assert.equal(firstRecord.version, 1);
assert.equal(firstRecord.sourceId, firstRecord.id);
assert.equal(firstRecord.rawPrompt, "帮我优化页面");
assert.equal(firstRecord.requestedMode, "auto");
assert.equal(firstRecord.resolvedMode, "basic");
assert.equal(firstRecord.taskType, "simple_task");
assert.equal(firstRecord.model, "DeepSeek V4 Flash");
assert.equal(firstRecord.copied, false);
assert.equal(firstRecord.feedback, "none");

const secondRecord = createHistoryRecord({
  rawPrompt: firstRecord.rawPrompt,
  requestedMode: firstRecord.requestedMode,
  response: { ...firstResponse, optimized_prompt: "第二版优化提示词" },
  existingRecords: [firstRecord],
  sourceRecord: firstRecord,
  now: "2026-06-15T02:01:00.000Z",
});

assert.equal(secondRecord.sourceId, firstRecord.sourceId);
assert.equal(secondRecord.version, 2);
assert.equal(getNextVersion([firstRecord, secondRecord], firstRecord), 3);

const copiedRecord = updateHistoryRecord([firstRecord], firstRecord.id, { copied: true })[0];
assert.equal(copiedRecord.copied, true);
assert.equal(firstRecord.copied, false);

const filteredByModel = filterHistoryRecords([firstRecord, secondRecord], "flash");
assert.equal(filteredByModel.length, 2);

const filteredByPrompt = filterHistoryRecords([firstRecord, secondRecord], "第二版");
assert.equal(filteredByPrompt.length, 1);
assert.equal(filteredByPrompt[0].id, secondRecord.id);

const unrelatedRecord = createHistoryRecord({
  rawPrompt: "帮我优化接口说明",
  requestedMode: "basic",
  response: { ...firstResponse, optimized_prompt: "接口说明优化" },
  existingRecords: [firstRecord, secondRecord],
  now: "2026-06-15T02:02:00.000Z",
});

const groups = groupHistoryRecords([firstRecord, secondRecord, unrelatedRecord]);

assert.equal(groups.length, 2);
assert.equal(groups[0].rawPrompt, unrelatedRecord.rawPrompt);
assert.equal(groups[0].versions.length, 1);
assert.equal(groups[1].rawPrompt, firstRecord.rawPrompt);
assert.equal(groups[1].latestVersion, 2);
assert.deepEqual(
  groups[1].versions.map((record) => record.version),
  [2, 1],
);

const filteredGroups = groupHistoryRecords(filterHistoryRecords([firstRecord, secondRecord, unrelatedRecord], "第二版"));

assert.equal(filteredGroups.length, 1);
assert.equal(filteredGroups[0].versions.length, 1);
assert.equal(filteredGroups[0].versions[0].id, secondRecord.id);
