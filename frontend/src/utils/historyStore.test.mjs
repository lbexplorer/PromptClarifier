import assert from "node:assert/strict";
import {
  createHistoryRecord,
  filterHistoryRecords,
  getNextVersion,
  groupHistoryRecords,
  mergeHistoryRecords,
  recordToResult,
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
  evaluation: {
    evaluator_mode: "rule_embedding_judge",
    overall_score: 82,
    level: "good",
    summary: "提示词整体可用，输出要求较明确。",
    evaluators: ["rule_based"],
    metrics: [
      {
        key: "clarity",
        label: "清晰度",
        score: 85,
        level: "good",
        evidence: ["包含明确任务动作"],
        suggestions: ["可进一步补充适用场景"],
      },
    ],
    extension_status: {
      llm_judge: "reserved",
      embedding_semantic: "active_local",
    },
    semantic_findings: {
      similarity_score: 0.82,
      intent_preserved: true,
      predicted_task_type: "engineering_task",
      risk_level: "low",
      risk_reasons: ["核心语义信号已保留"],
      judge_context: {
        raw_signals: ["开发", "页面"],
        optimized_signals: ["优化", "页面"],
        lost_signals: [],
        added_signals: ["输出要求"],
      },
    },
    judge_result: {
      judge_source: "fallback",
      judge_score: 80,
      confidence: 0.55,
      verdict: "整体质量较好",
      explanation: "基于规则和语义证据生成综合判断。",
      suggestions: ["补充验收标准"],
      risk_flags: [],
    },
    final_score: 78,
    final_level: "good",
    calibration_notes: ["语义风险为 medium，最终分数已做上限校准"],
  },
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
assert.equal(firstRecord.evaluation.overall_score, 82);
assert.equal(firstRecord.evaluation.final_score, 78);
assert.equal(firstRecord.evaluation.evaluator_mode, "rule_embedding_judge");
assert.equal(firstRecord.evaluation.semantic_findings.predicted_task_type, "engineering_task");
assert.equal(firstRecord.copied, false);
assert.equal(firstRecord.feedback, "none");

const restoredResult = recordToResult(firstRecord);
assert.equal(restoredResult.evaluation.overall_score, 82);
assert.equal(restoredResult.evaluation.semantic_findings.risk_level, "low");
assert.equal(restoredResult.evaluation.judge_result.judge_source, "fallback");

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

const filteredByEvaluation = filterHistoryRecords([firstRecord, secondRecord], "适用场景");
assert.equal(filteredByEvaluation.length, 2);

const filteredBySemanticFinding = filterHistoryRecords([firstRecord, secondRecord], "engineering_task");
assert.equal(filteredBySemanticFinding.length, 2);

const filteredByJudge = filterHistoryRecords([firstRecord, secondRecord], "综合判断");
assert.equal(filteredByJudge.length, 2);

const filteredByEvaluatorMode = filterHistoryRecords([firstRecord, secondRecord], "rule_embedding_judge");
assert.equal(filteredByEvaluatorMode.length, 2);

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

const mergedRecords = mergeHistoryRecords([firstRecord], [secondRecord, unrelatedRecord]);

assert.equal(mergedRecords.length, 3);
assert.deepEqual(
  mergedRecords.map((record) => record.id),
  [unrelatedRecord.id, secondRecord.id, firstRecord.id],
);

const locallyUpdatedRecord = { ...firstRecord, copied: true };
const mergedWithLocalPreference = mergeHistoryRecords([locallyUpdatedRecord], [firstRecord]);

assert.equal(mergedWithLocalPreference.length, 1);
assert.equal(mergedWithLocalPreference[0].copied, true);
