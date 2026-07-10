import assert from "node:assert/strict";
import { buildGuidanceDisplayModel, buildIterationFailureSummary, buildIterationTodoItems, getCandidateDisplayState } from "./iterationUi.js";

const runningItems = buildIterationTodoItems({
  progress: {
    status: "generating",
    activeStep: "candidates",
    logs: ["已提交用户引导", "正在生成多候选版本"],
    candidates: [
      { candidate_id: "candidate-1", strategy: "constraint_recovery", status: "generated" },
      { candidate_id: "candidate-2", strategy: "structure_actionability", status: "generation_failed", error: "输出格式无效" },
    ],
  },
  candidates: [],
});

assert.equal(runningItems.length, 5);
assert.equal(runningItems[0].status, "done");
assert.equal(runningItems[1].status, "done");
assert.equal(runningItems[2].status, "running");
assert.equal(runningItems[2].children[0].label, "constraint_recovery");
assert.equal(runningItems[2].children[0].status, "done");
assert.equal(runningItems[2].children[1].label, "structure_actionability");
assert.equal(runningItems[2].children[1].status, "failed");
assert.equal(runningItems[2].children[1].description, "生成失败：输出格式无效");
assert.equal(runningItems[3].status, "pending");
assert.equal(runningItems[4].status, "pending");

const completedItems = buildIterationTodoItems({
  progress: {
    status: "completed",
    activeStep: "selection",
    logs: ["已生成候选版本", "已完成质量评估", "已选择 candidate-2"],
  },
  candidates: [
    {
      candidate_id: "candidate-1",
      strategy: "constraint_recovery",
      quality_gate: { status: "rejected" },
    },
    {
      candidate_id: "candidate-2",
      strategy: "structure_actionability",
      selected: true,
      quality_gate: { status: "accepted" },
    },
  ],
});

assert.equal(completedItems[2].status, "done");
assert.equal(completedItems[3].status, "done");
assert.equal(completedItems[4].status, "done");
assert.equal(completedItems[4].description, "已选择 candidate-2");
assert.equal(completedItems[2].children[0].status, "failed");
assert.equal(completedItems[2].children[1].status, "selected");

const failedState = getCandidateDisplayState({
  candidate_id: "candidate-3",
  strategy: "concise_integrated",
  status: "generation_failed",
  error: "LLM message content is not valid JSON.",
});

assert.deepEqual(failedState, {
  label: "concise_integrated",
  status: "failed",
  failureType: "generation_error",
  description: "生成格式异常：模型返回内容不是有效 JSON，可直接重试。",
});

const rejectedState = getCandidateDisplayState({
  candidate_id: "candidate-4",
  strategy: "constraint_recovery",
  quality_gate: {
    status: "rejected",
    blocking_issues: ["语义风险升高: low->medium"],
  },
});

assert.deepEqual(rejectedState, {
  label: "constraint_recovery",
  status: "failed",
  failureType: "quality_rejected",
  description: "质量未通过：语义风险升高: low->medium",
});

const rejectedItems = buildIterationTodoItems({
  progress: {
    status: "rejected",
    activeStep: "selection",
    logs: ["本轮未找到更优版本"],
    candidates: [
      {
        strategy: "constraint_recovery",
        quality_gate: { status: "rejected", blocking_issues: ["语义风险升高: low->medium"] },
      },
      {
        strategy: "structure_actionability",
        status: "generation_failed",
        error: "LLM message content is not valid JSON.",
      },
    ],
  },
});

assert.equal(rejectedItems[4].title, "保留当前版本");
assert.match(rejectedItems[4].description, /调整优化方向后重试/);

const failureSummary = buildIterationFailureSummary({
  progress: {
    status: "rejected",
    candidates: [
      {
        strategy: "constraint_recovery",
        quality_gate: { status: "rejected", blocking_issues: ["语义风险升高: low->medium"] },
      },
      {
        strategy: "structure_actionability",
        status: "generation_failed",
        error: "LLM message content is not valid JSON.",
      },
    ],
  },
});

assert.equal(failureSummary.title, "已保留当前版本");
assert.equal(failureSummary.stats.generationErrors, 1);
assert.equal(failureSummary.stats.qualityRejected, 1);
assert.match(failureSummary.description, /格式异常/);

const guidanceModel = buildGuidanceDisplayModel({
  context_summary: "上一版评分 72 分，SelfCheck 遗漏 6 项，语义风险 low。",
  options: [
    {
      id: "preserve_details",
      label: "保留更多原始细节",
      description: "优先恢复路径、术语、原句、硬约束和 SelfCheck 遗漏项。",
      source: "SelfCheck",
      priority: "high",
      recommended: true,
    },
    {
      id: "actionability",
      label: "增强步骤和可执行性",
      description: "补充执行顺序、目标边界、输出格式和验收标准。",
      source: "分析结果",
      priority: "medium",
      recommended: false,
    },
  ],
});

assert.deepEqual(guidanceModel.summaryChips, [
  { label: "上一版评分", value: "72 分" },
  { label: "SelfCheck", value: "遗漏 6 项" },
  { label: "语义风险", value: "low" },
]);
assert.equal(guidanceModel.options[0].selectedByDefault, true);
assert.equal(guidanceModel.options[0].priorityLabel, "高优先级");
assert.equal(guidanceModel.options[1].priorityLabel, "中优先级");
