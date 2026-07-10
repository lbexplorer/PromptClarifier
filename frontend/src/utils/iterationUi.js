const stepOrder = ["context", "guidance", "candidates", "evaluation", "selection"];

const defaultCandidateStrategies = ["constraint_recovery", "structure_actionability", "concise_integrated"];

const guidancePriorityLabels = {
  high: "高优先级",
  medium: "中优先级",
  low: "低优先级",
};

function getActiveIndex(activeStep) {
  const index = stepOrder.indexOf(activeStep);
  return index >= 0 ? index : 0;
}

function statusForStep(stepKey, progress) {
  if (!progress) {
    return "pending";
  }

  if (progress.status === "error") {
    return stepKey === progress.activeStep ? "failed" : stepOrder.indexOf(stepKey) < getActiveIndex(progress.activeStep) ? "done" : "pending";
  }

  if (progress.status === "rejected") {
    if (stepKey === "selection") {
      return "failed";
    }
    return stepOrder.indexOf(stepKey) < stepOrder.indexOf("selection") ? "done" : "pending";
  }

  if (progress.status === "completed") {
    return "done";
  }

  if (stepKey === progress.activeStep) {
    return "running";
  }

  return stepOrder.indexOf(stepKey) < getActiveIndex(progress.activeStep) ? "done" : "pending";
}

function getLatestLog(progress, fallback = "") {
  const logs = progress?.logs || [];
  return logs.length ? logs[logs.length - 1] : fallback;
}

function isJsonFormatError(error = "") {
  return /not valid json|invalid json|json/i.test(error);
}

function formatGenerationError(error) {
  if (isJsonFormatError(error)) {
    return "生成格式异常：模型返回内容不是有效 JSON，可直接重试。";
  }

  return error ? `生成失败：${error}` : "生成失败：候选版本未成功生成，可直接重试。";
}

export function getCandidateDisplayState(candidate) {
  const label = candidate?.strategy || candidate?.candidate_id || "candidate";
  const gateStatus = candidate?.quality_gate?.status;
  const rawStatus = candidate?.status || gateStatus || "waiting";

  if (candidate?.selected) {
    return { label, status: "selected", description: "已选为本轮最佳版本" };
  }

  if (rawStatus === "generation_failed") {
    return {
      label,
      status: "failed",
      failureType: "generation_error",
      description: formatGenerationError(candidate?.error),
    };
  }

  if (gateStatus === "rejected") {
    const reason = candidate?.quality_gate?.blocking_issues?.[0] || candidate?.quality_gate?.reasons?.[0] || "未通过质量门控";
    return {
      label,
      status: "failed",
      failureType: "quality_rejected",
      description: `质量未通过：${reason}`,
    };
  }

  if (gateStatus === "accepted_with_warning") {
    return { label, status: "done", description: "带警告接受" };
  }

  if (gateStatus === "accepted") {
    return { label, status: "done", description: "已通过质量门控" };
  }

  if (rawStatus === "generated") {
    return { label, status: "done", description: "生成成功" };
  }

  return { label, status: "pending", description: "等待生成" };
}

function getVisibleCandidates(progress, candidates) {
  const sourceCandidates = candidates?.length ? candidates : progress?.candidates || [];
  if (sourceCandidates.length) {
    return sourceCandidates.slice(0, 3).map(getCandidateDisplayState);
  }

  return defaultCandidateStrategies.map((strategy) => ({
    label: strategy,
    status: "pending",
    description: "等待生成",
  }));
}

export function buildIterationFailureSummary({ progress, candidates = [] }) {
  if (!progress || progress.status !== "rejected") {
    return null;
  }

  const visibleCandidates = getVisibleCandidates(progress, candidates);
  const generationErrors = visibleCandidates.filter((candidate) => candidate.failureType === "generation_error").length;
  const qualityRejected = visibleCandidates.filter((candidate) => candidate.failureType === "quality_rejected").length;
  const totalFailures = generationErrors + qualityRejected;
  const hasMixedFailures = generationErrors > 0 && qualityRejected > 0;
  const allGenerationErrors = generationErrors > 0 && generationErrors === totalFailures;

  let description = "候选版本未明显优于当前版本，系统已保留上一版结果。";
  if (hasMixedFailures) {
    description = "部分候选生成格式异常，部分候选未通过质量门控，系统已保留上一版结果。";
  } else if (allGenerationErrors) {
    description = "候选版本生成阶段出现格式异常，未产生可用于替换当前版本的结果。";
  } else if (qualityRejected > 0) {
    description = "候选版本在语义风险、约束保留或质量门控上未超过当前版本，系统已保留上一版结果。";
  }

  return {
    title: "已保留当前版本",
    description,
    stats: {
      generationErrors,
      qualityRejected,
    },
    suggestions: [
      generationErrors > 0 ? "如出现 JSON 格式异常，优先直接重试一次，通常属于模型返回格式波动。" : null,
      qualityRejected > 0 ? "如候选质量未通过，建议减少一次性修改点，明确保留原始意图和硬约束。" : null,
      "也可以继续使用当前版本，不会被失败候选覆盖。",
    ].filter(Boolean),
  };
}

export function buildIterationTodoItems({ progress, candidates = [] }) {
  if (!progress) {
    return [];
  }

  const visibleCandidates = getVisibleCandidates(progress, candidates);
  const selectedCandidate = candidates.find((candidate) => candidate?.selected) || progress.candidates?.find?.((candidate) => candidate?.selected);
  const selectedLabel = selectedCandidate?.candidate_id || selectedCandidate?.strategy;
  const failureSummary = buildIterationFailureSummary({ progress, candidates });

  return [
    {
      key: "context",
      title: "构建迭代上下文",
      status: statusForStep("context", progress),
      description: "复用原始需求、上一版提示词和已有分析结果",
    },
    {
      key: "guidance",
      title: "确认优化方向",
      status: statusForStep("guidance", progress),
      description:
        progress.status === "guidance_required"
          ? "等待确认下一轮优化方向"
          : progress.activeStep === "candidates" || progress.activeStep === "evaluation" || progress.activeStep === "selection"
            ? "已进入候选生成流程"
            : "检查是否需要用户补充决策",
    },
    {
      key: "candidates",
      title: "生成候选版本",
      status: statusForStep("candidates", progress),
      description: getLatestLog(progress, "生成 constraint_recovery / structure_actionability / concise_integrated"),
      children: visibleCandidates,
    },
    {
      key: "evaluation",
      title: "质量评估",
      status: statusForStep("evaluation", progress),
      description: progress.activeStep === "selection" || progress.status === "completed" || progress.status === "rejected" ? "已完成候选评估和质量门控" : "等待候选生成完成",
    },
    {
      key: "selection",
      title: progress.status === "rejected" ? "保留当前版本" : "选择最佳版本",
      status: statusForStep("selection", progress),
      description:
        progress.status === "rejected"
          ? `${failureSummary?.description || "本轮未找到更优版本"} 可调整优化方向后重试。`
          : selectedLabel
            ? `已选择 ${selectedLabel}`
            : getLatestLog(progress, "等待质量门控结果"),
    },
  ];
}

export function buildGuidanceDisplayModel(guidance) {
  const contextSummary = guidance?.context_summary || "";
  const summaryChips = [];
  const scoreMatch = contextSummary.match(/上一版评分\s*([0-9]+)\s*分/);
  const selfCheckMatch = contextSummary.match(/SelfCheck\s*遗漏\s*([0-9]+)\s*项/i);
  const semanticRiskMatch = contextSummary.match(/语义风险\s*([a-zA-Z\u4e00-\u9fa5]+)/);

  if (scoreMatch) {
    summaryChips.push({ label: "上一版评分", value: `${scoreMatch[1]} 分` });
  }
  if (selfCheckMatch) {
    summaryChips.push({ label: "SelfCheck", value: `遗漏 ${selfCheckMatch[1]} 项` });
  }
  if (semanticRiskMatch) {
    summaryChips.push({ label: "语义风险", value: semanticRiskMatch[1] });
  }
  if (!summaryChips.length && contextSummary) {
    summaryChips.push({ label: "检测摘要", value: contextSummary });
  }

  return {
    contextSummary,
    summaryChips,
    options: (guidance?.options || []).map((option) => ({
      ...option,
      priorityLabel: guidancePriorityLabels[option.priority] || "普通优先级",
      selectedByDefault: Boolean(option.recommended),
    })),
  };
}
