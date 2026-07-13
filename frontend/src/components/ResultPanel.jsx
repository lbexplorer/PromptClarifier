import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";
import { buildGuidanceDisplayModel, buildIterationFailureSummary, buildIterationTodoItems } from "../utils/iterationUi.js";

const resultTitleByMode = {
  basic: "基础优化结果",
  professional: "专业改写结果",
  planning: "步骤规划结果",
};

const evaluationLevelLabels = {
  excellent: "优秀",
  good: "良好",
  fair: "可用",
  weak: "待完善",
};

const semanticRiskLabels = {
  low: "低风险",
  medium: "中风险",
  high: "高风险",
};

const evaluatorModeLabels = {
  rule_only: "规则分析",
  embedding_only: "Embedding 语义分析",
  rule_embedding: "规则 + 语义",
  rule_embedding_judge: "综合 Judge",
};

const analysisDimensions = [
  { key: "clarity", label: "目标清晰度" },
  { key: "completeness", label: "指令完整度" },
  { key: "structure", label: "结构可执行性" },
  { key: "constraints", label: "约束控制" },
  { key: "actionability", label: "稳健性" },
];

const priorityLabels = {
  high: "高优先级",
  medium: "中优先级",
  low: "低优先级",
};

function getEvaluationScore(evaluation) {
  if (!evaluation) {
    return null;
  }

  if (typeof evaluation.final_score === "number") {
    return `${evaluation.final_score}`;
  }

  if (typeof evaluation.overall_score === "number") {
    return `${evaluation.overall_score}`;
  }

  return null;
}

function findMetric(evaluation, key) {
  return evaluation?.metrics?.find((metric) => metric.key === key) || null;
}

function getAnalysisSuggestions(evaluation) {
  const metricSuggestions = evaluation?.metrics?.flatMap((metric) => metric.suggestions || []) || [];
  const judgeSuggestions = evaluation?.judge_result?.suggestions || [];
  const notes = evaluation?.calibration_notes || [];

  return [...new Set([...judgeSuggestions, ...metricSuggestions, ...notes].filter(Boolean))].slice(0, 5);
}

function getScoreLevelLabel(level) {
  return evaluationLevelLabels[level] || "已分析";
}

function getDimensionRows(evaluation) {
  const metricMap = new Map((evaluation?.metrics || []).map((metric) => [metric.key, metric]));
  const fallbackScore = evaluation?.final_score ?? evaluation?.overall_score ?? 0;

  return analysisDimensions.map((dimension) => {
    const metric = metricMap.get(dimension.key);
    return {
      ...dimension,
      score: metric?.score ?? fallbackScore,
      evidence: metric?.evidence || [],
      suggestions: metric?.suggestions || [],
    };
  });
}

function getPriority(score) {
  if (score < 60) {
    return "high";
  }
  if (score < 75) {
    return "medium";
  }
  return "low";
}

function isUsefulSuggestion(text) {
  return Boolean(text && !text.includes("暂无明显") && !text.includes("暂无额外"));
}

function buildIssueItems(evaluation) {
  return getDimensionRows(evaluation)
    .map((dimension) => {
      const suggestion = dimension.suggestions.find(isUsefulSuggestion);
      const evidence = dimension.evidence[0] || "当前维度证据不足，需要补充可验证信息。";
      return {
        id: `issue-${dimension.key}`,
        title: `${dimension.label}不足`,
        description: suggestion || evidence,
        impact: dimension.score < 75 ? "可能降低模型理解稳定性和输出一致性。" : "当前维度可继续优化以提升结果质量。",
        priority: getPriority(dimension.score),
        focus: suggestion || `提升${dimension.label}`,
        score: dimension.score,
      };
    })
    .sort((left, right) => left.score - right.score)
    .slice(0, 3);
}

function buildRecommendationItems(evaluation) {
  const metricRecommendations = getDimensionRows(evaluation)
    .flatMap((dimension) =>
      dimension.suggestions.filter(isUsefulSuggestion).map((suggestion, index) => ({
        id: `rec-${dimension.key}-${index}`,
        currentIssue: `${dimension.label}仍可加强`,
        recommendation: suggestion,
        expectedEffect: `提升${dimension.label}，让下一轮输出更稳定、更可执行。`,
      })),
    );

  const judgeRecommendations = (evaluation?.judge_result?.suggestions || [])
    .filter(isUsefulSuggestion)
    .map((suggestion, index) => ({
      id: `judge-rec-${index}`,
      currentIssue: "综合判断建议",
      recommendation: suggestion,
      expectedEffect: "降低综合风险，提高下一轮提示词质量。",
    }));

  const uniqueRecommendations = [];
  const seen = new Set();
  for (const item of [...metricRecommendations, ...judgeRecommendations]) {
    if (!seen.has(item.recommendation)) {
      seen.add(item.recommendation);
      uniqueRecommendations.push(item);
    }
  }

  if (uniqueRecommendations.length === 0) {
    return [
      {
        id: "rec-general-0",
        currentIssue: "下一轮优化方向",
        recommendation: "补充目标边界、输出格式和验收标准",
        expectedEffect: "让模型更稳定地理解任务并输出可复用结果。",
      },
    ];
  }

  return uniqueRecommendations.slice(0, 6);
}

function IterationProgressPanel({ progress, candidates = [] }) {
  if (!progress || progress.status === "guidance_required") {
    return null;
  }

  const todoItems = buildIterationTodoItems({ progress, candidates });
  const failureSummary = buildIterationFailureSummary({ progress, candidates });

  function renderStatusIcon(status) {
    if (status === "done" || status === "selected") {
      return "✓";
    }
    if (status === "running") {
      return "↻";
    }
    if (status === "failed") {
      return "!";
    }
    if (status === "skipped") {
      return "-";
    }
    return "○";
  }

  return (
    <section className="iteration-progress-panel" aria-label="迭代优化进度">
      <div className="iteration-panel-head">
        <div>
          <span>迭代优化</span>
          <h3>进度</h3>
        </div>
        <strong>{progress.status === "completed" ? "已完成" : progress.status === "rejected" ? "未通过" : "进行中"}</strong>
      </div>
      {failureSummary && (
        <div className="iteration-failure-summary" role="status">
          <div>
            <span>{failureSummary.title}</span>
            <p>{failureSummary.description}</p>
          </div>
          <dl>
            <div>
              <dt>生成异常</dt>
              <dd>{failureSummary.stats.generationErrors}</dd>
            </div>
            <div>
              <dt>质量未通过</dt>
              <dd>{failureSummary.stats.qualityRejected}</dd>
            </div>
          </dl>
          <ul>
            {failureSummary.suggestions.map((suggestion) => (
              <li key={suggestion}>{suggestion}</li>
            ))}
          </ul>
        </div>
      )}
      <ol className="iteration-todo-list">
        {todoItems.map((item) => (
          <li className={`iteration-todo-item is-${item.status}`} key={item.key}>
            <span className="iteration-todo-icon" aria-hidden="true">
              {renderStatusIcon(item.status)}
            </span>
            <div className="iteration-todo-body">
              <strong>{item.title}</strong>
              <small>{item.description}</small>
              {item.children?.length > 0 && (
                <ul className="iteration-todo-child-list">
                  {item.children.map((child) => (
                    <li className={`iteration-todo-child is-${child.status} ${child.failureType ? `is-${child.failureType}` : ""}`} key={child.label}>
                      <span aria-hidden="true">{renderStatusIcon(child.status)}</span>
                      <strong>{child.label}</strong>
                      <small>{child.description}</small>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </li>
        ))}
      </ol>
      <ul className="iteration-log-list">
        {(progress.logs || []).map((log) => (
          <li key={log}>{log}</li>
        ))}
      </ul>
    </section>
  );
}

function IterationGuidanceDrawer({ guidance, onSubmit, onCancel, disabled }) {
  const [selectedIds, setSelectedIds] = useState([]);
  const [customFeedback, setCustomFeedback] = useState("");
  const guidanceView = buildGuidanceDisplayModel(guidance);

  useEffect(() => {
    setSelectedIds(buildGuidanceDisplayModel(guidance).options.filter((option) => option.selectedByDefault).map((option) => option.id));
    setCustomFeedback("");
  }, [guidance]);

  if (!guidance?.required) {
    return null;
  }

  function toggleOption(optionId) {
    setSelectedIds((currentIds) =>
      currentIds.includes(optionId) ? currentIds.filter((id) => id !== optionId) : [...currentIds, optionId],
    );
  }

  function submit(skipped = false) {
    onSubmit({
      selected_options: skipped ? [] : selectedIds,
      custom_feedback: skipped ? "" : customFeedback.trim(),
      skipped,
    });
  }

  return (
    <div className="iteration-guidance-overlay" role="presentation" onClick={onCancel}>
      <aside
        className="iteration-guidance-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="迭代优化建议"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="guidance-drawer-head">
          <div>
            <span>Human-in-the-loop</span>
            <h3>迭代优化建议</h3>
          </div>
          <button type="button" className="drawer-close-button" onClick={onCancel} aria-label="关闭迭代优化建议">
            ×
          </button>
        </div>
        {guidanceView.summaryChips.length > 0 && (
          <div className="guidance-drawer-summary">
            <div>
              <strong>系统检测到当前提示词仍有主要问题</strong>
              {guidanceView.contextSummary && <p>{guidanceView.contextSummary}</p>}
            </div>
            <div className="guidance-summary-chips" aria-label="迭代诊断摘要">
              {guidanceView.summaryChips.map((chip) => (
                <span key={`${chip.label}-${chip.value}`} className="guidance-summary-chip">
                  <small>{chip.label}</small>
                  <b>{chip.value}</b>
                </span>
              ))}
            </div>
          </div>
        )}
        <div className="guidance-drawer-section">
          <div className="guidance-section-title">
            <span>选择下一轮优化方向</span>
            <small>可多选，系统会把选择项带入下一轮改写</small>
          </div>
          <div className="guidance-option-list">
            {guidanceView.options.map((option) => (
              <button
                type="button"
                className={`guidance-option${selectedIds.includes(option.id) ? " is-selected" : ""}`}
                key={option.id}
                onClick={() => toggleOption(option.id)}
              >
                <span className="guidance-option-check" aria-hidden="true">
                  {selectedIds.includes(option.id) ? "✓" : ""}
                </span>
                <span className="guidance-option-main">
                  <strong>
                    {option.recommended ? <em>推荐</em> : <em className="is-optional">可选</em>}
                    {option.label}
                  </strong>
                  <small>{option.description}</small>
                </span>
                <span className="guidance-option-meta">
                  <mark>{option.source}</mark>
                  <i>{option.priorityLabel}</i>
                </span>
              </button>
            ))}
          </div>
        </div>
        <label className="guidance-feedback-field">
          <span>补充说明（可选）</span>
          <textarea
            value={customFeedback}
            onChange={(event) => setCustomFeedback(event.target.value.slice(0, 300))}
            placeholder="例如：更强调输出格式、减少扩写、优先保留原始路径..."
          />
        </label>
        <div className="guidance-actions">
          <button type="button" className="ghost-button" onClick={onCancel} disabled={disabled}>
            取消
          </button>
          <button type="button" className="secondary-button" onClick={() => submit(true)} disabled={disabled}>
            使用系统建议
          </button>
          <button type="button" className="primary-button" onClick={() => submit(false)} disabled={disabled}>
            <Icon name="sparkles" size={15} />
            开始迭代优化
          </button>
        </div>
      </aside>
    </div>
  );
}

/**
 * Render optimization output and copy actions.
 *
 * @param {object} props - Component props.
 * @param {object|null} props.result - OptimizeResponse from the backend, or
 * null before the first successful request.
 * @param {string} props.copiedLabel - Last copied button label for feedback.
 * @param {(label: string) => void} props.onCopied - Callback passed to copy
 * buttons.
 * @param {object|null} props.currentRecord - Current history record, when one
 * has been saved or restored.
 * @param {() => void} props.onReoptimize - Callback for generating a new
 * version from the current prompt.
 * @param {(feedback: string) => void} props.onFeedback - Callback for saving
 * quality feedback.
 * @param {() => void} props.onAnalyze - Callback for running prompt analysis.
 * @param {string} props.evaluatorMode - Selected evaluator pipeline.
 * @param {(mode: string) => void} props.onEvaluatorModeChange - Updates the evaluator mode.
 * @param {(tab: string) => void} [props.onActiveTabChange] - Notifies parent
 * when the visible result workspace tab changes.
 * @returns {JSX.Element} Result panel with optimized prompt, clarification, and
 * copy controls.
 *
 * @remarks
 * The panel treats `result` as read-only display data. Copy buttons are disabled
 * until a valid backend response exists.
 */
export default function ResultPanel({
  result,
  copiedLabel,
  onCopied,
  currentRecord,
  onReoptimize,
  onFeedback,
  onAnalyze,
  onIterate,
  iterationGuidance,
  iterationProgress,
  onSubmitIterationGuidance,
  onCancelIterationGuidance,
  evaluatorMode,
  onEvaluatorModeChange,
  onActiveTabChange,
  isLoading,
  isIterationLoading,
  isEvaluationLoading,
}) {
  const [activeTab, setActiveTab] = useState("result");
  const [isAnalysisMenuOpen, setIsAnalysisMenuOpen] = useState(false);
  const [isCopyMenuOpen, setIsCopyMenuOpen] = useState(false);
  const [isRecommendationDialogOpen, setIsRecommendationDialogOpen] = useState(false);
  const [isAnalysisDetailOpen, setIsAnalysisDetailOpen] = useState(false);
  const [selectedFocusIds, setSelectedFocusIds] = useState([]);
  const [customFocus, setCustomFocus] = useState("");
  const hasResult = Boolean(result);
  const resultTitle = hasResult ? resultTitleByMode[result.mode] || "优化结果" : "未生成";
  const feedback = currentRecord?.feedback || "none";
  const evaluation = result?.evaluation || null;
  const evaluationScore = getEvaluationScore(evaluation);
  const completionMetric = findMetric(evaluation, "completeness");
  const structureMetric = findMetric(evaluation, "structure");
  const missingItems = (result?.clarification?.missing || []).slice(0, 5);
  const suggestions = getAnalysisSuggestions(evaluation);
  const dimensionRows = getDimensionRows(evaluation);
  const issueItems = buildIssueItems(evaluation);
  const recommendationItems = buildRecommendationItems(evaluation);
  const primaryRecommendationItems = recommendationItems.slice(0, 3);
  const nextFocusOptions = [
    ...issueItems.map((item) => ({ id: item.id, label: item.focus })),
    ...recommendationItems.map((item) => ({ id: item.id, label: item.recommendation })),
  ]
    .filter((item, index, items) => items.findIndex((candidate) => candidate.label === item.label) === index)
    .slice(0, 6);
  const selectedFocusItems = nextFocusOptions
    .filter((item) => selectedFocusIds.includes(item.id))
    .map((item) => item.label);

  useEffect(() => {
    if (!evaluation && activeTab === "analysis") {
      setActiveTab("result");
    }
  }, [activeTab, evaluation]);

  useEffect(() => {
    onActiveTabChange?.(activeTab);
  }, [activeTab, onActiveTabChange]);

  useEffect(() => {
    if (evaluation) {
      setActiveTab("analysis");
    }
  }, [evaluation]);

  useEffect(() => {
    if (evaluation) {
      setSelectedFocusIds(buildRecommendationItems(evaluation).slice(0, 3).map((item) => item.id));
      setCustomFocus("");
    }
  }, [evaluation]);

  async function handleGenerateAnalysis() {
    setIsAnalysisMenuOpen(false);
    await onAnalyze();
  }

  async function handleAnalyzeWithMode(mode) {
    onEvaluatorModeChange(mode);
    setIsAnalysisMenuOpen(false);
    await onAnalyze(mode);
  }

  async function handleCopy(value, label) {
    await navigator.clipboard.writeText(value);
    setIsCopyMenuOpen(false);
    onCopied(label);
  }

  function toggleFocus(id) {
    setSelectedFocusIds((currentIds) =>
      currentIds.includes(id) ? currentIds.filter((currentId) => currentId !== id) : [...currentIds, id],
    );
  }

  function addFocus(id) {
    setSelectedFocusIds((currentIds) => (currentIds.includes(id) ? currentIds : [...currentIds, id]));
  }

  function handleAnalysisReoptimize() {
    onIterate?.({
      focusItems: selectedFocusItems,
      customFocus,
    });
  }

  function handleQuickOptimize() {
    onReoptimize({ workflow: "fast" });
  }

  function handleIterativeOptimize() {
    onIterate?.({});
  }

  function renderOptimizationRoutePanel({ useAnalysisContext = false } = {}) {
    return (
      <section className="optimization-route-panel" aria-label="优化链路选择">
        <div className="optimization-route-copy">
          <span>优化链路</span>
          <strong>{useAnalysisContext ? "可基于本次分析进入迭代优化" : "选择下一步优化方式"}</strong>
        </div>
        <div className="optimization-route-actions">
          <button type="button" className="secondary-button route-button" onClick={handleQuickOptimize} disabled={isLoading}>
            <Icon name="play" size={15} />
            快速优化
          </button>
          <button
            type="button"
            className="primary-button route-button"
            onClick={useAnalysisContext ? handleAnalysisReoptimize : handleIterativeOptimize}
            disabled={isLoading || isIterationLoading}
          >
            <Icon name="sparkles" size={15} />
            {isIterationLoading ? "迭代中..." : "进入迭代优化"}
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="result-panel" aria-live="polite">
      <div className="result-statusbar">
        <div className="result-status-pill">
          <span className={`status-dot${isLoading ? " is-running" : ""}`} aria-hidden="true" />
          {isLoading ? "进行中" : hasResult ? "优化完成" : "未开始"}
        </div>
        <div className="result-status-meta">
          <span>最终评分：</span>
          <strong>{evaluationScore ? `${evaluationScore}分` : "未分析"}</strong>
        </div>
        <div className="analysis-dropdown">
          <button
            type="button"
            className="analysis-generate-button"
            onClick={() => setIsAnalysisMenuOpen((open) => !open)}
            disabled={!hasResult || isEvaluationLoading || isLoading}
            aria-haspopup="menu"
            aria-expanded={isAnalysisMenuOpen}
          >
            {isEvaluationLoading ? "生成中..." : evaluation ? "重新生成分析" : "生成分析（可选）"}
            <span aria-hidden="true">⌄</span>
          </button>
          {isAnalysisMenuOpen && hasResult && !isEvaluationLoading && !isLoading && (
            <div className="analysis-menu" role="menu" aria-label="选择分析方式">
              {Object.entries(evaluatorModeLabels).map(([value, label]) => (
                <button
                  type="button"
                  role="menuitem"
                  className={`analysis-menu-item${evaluatorMode === value ? " is-selected" : ""}`}
                  key={value}
                  onClick={() => handleAnalyzeWithMode(value)}
                >
                  <span>{label}</span>
                  {evaluatorMode === value && <strong aria-hidden="true">✓</strong>}
                </button>
              ))}
              <button type="button" className="analysis-menu-run" onClick={handleGenerateAnalysis}>
                使用当前方式：{evaluatorModeLabels[evaluatorMode] || evaluatorMode}
              </button>
            </div>
          )}
        </div>
      </div>

      {copiedLabel && <div className="copy-note">{copiedLabel}成功</div>}

      <div className="result-tabs" role="tablist" aria-label="结果工作台">
        <button
          type="button"
          className={`result-tab${activeTab === "result" ? " is-active" : ""}`}
          role="tab"
          aria-selected={activeTab === "result"}
          onClick={() => setActiveTab("result")}
        >
          优化结果
        </button>
        <button
          type="button"
          className={`result-tab${activeTab === "analysis" ? " is-active" : ""}`}
          role="tab"
          aria-selected={activeTab === "analysis"}
          aria-disabled={!evaluation}
          disabled={!evaluation}
          onClick={() => setActiveTab("analysis")}
        >
          分析{evaluation ? "" : "（待生成）"}
        </button>
        <button type="button" className="result-tab" role="tab" aria-selected="false" disabled>
          测试效果
        </button>
      </div>

      <div className="result-body">
        {activeTab === "result" && (
          <div className="result-workspace-view">
            <section className="prompt-output-pane" aria-label="优化结果">
              <div className="prompt-output-head">
                <div>
                  {hasResult && (
                    <p className="result-context-line">
                      {resultTitle}
                      {result?.model ? <span> · {result.model}</span> : null}
                    </p>
                  )}
                  <h2>优化结果</h2>
                </div>
                <div className="copy-dropdown">
                  <button
                    type="button"
                    className="secondary-button copy-menu-button"
                    onClick={() => setIsCopyMenuOpen((open) => !open)}
                    disabled={!hasResult}
                    aria-haspopup="menu"
                    aria-expanded={isCopyMenuOpen}
                  >
                    <span aria-hidden="true">□</span>
                    复制
                    <span aria-hidden="true">⌄</span>
                  </button>
                  {isCopyMenuOpen && hasResult && (
                    <div className="copy-menu" role="menu" aria-label="复制选项">
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => handleCopy(result.optimized_prompt || "", "优化后提示词")}
                      >
                        仅复制优化后提示词
                      </button>
                      <button
                        type="button"
                        role="menuitem"
                        onClick={() => handleCopy(result.full_text || result.optimized_prompt || "", "完整结果")}
                      >
                        复制完整结果
                      </button>
                    </div>
                  )}
                </div>
              </div>

              {hasResult ? (
                <pre className="optimized-prompt-text">{result.optimized_prompt}</pre>
              ) : (
                <div className="prompt-empty-state">
                  <strong>尚未生成优化结果</strong>
                  <span>输入原始需求并点击开始优化后，结果会显示在这里。</span>
                </div>
              )}
            </section>

            <section className="clarification-strip" aria-label="需求澄清">
              <div className="clarification-head">
                <h3>需求澄清</h3>
              </div>
              {hasResult ? (
                <ul className="clarification-list">
                  <li className="clarification-item">
                    <strong>已明确</strong>
                    <span>{result.clarification.confirmed.join("、") || "暂无"}</span>
                  </li>
                  <li className="clarification-item">
                    <strong>仍需补充</strong>
                    <span>{result.clarification.missing.join("、") || "暂无"}</span>
                  </li>
                </ul>
              ) : (
                <p>优化完成后，这里会展示已明确和仍需补充的信息。</p>
              )}
            </section>

            {hasResult && renderOptimizationRoutePanel()}
            <IterationProgressPanel progress={iterationProgress} candidates={result?.candidates || iterationProgress?.candidates || []} />
          </div>
        )}

        {activeTab === "analysis" && evaluation && (
          <div className="analysis-report-view">
            <section className="analysis-summary-hero" aria-label="分析总览">
              <div className="analysis-score-hero">
                <span>综合评分</span>
                <div className="analysis-score-value">
                  <strong>{evaluationScore || "--"}</strong>
                  <small>/100</small>
                </div>
                <div className="analysis-score-track" aria-hidden="true">
                  <span style={{ width: `${Number(evaluationScore) || 0}%` }} />
                </div>
                <div className="analysis-score-status">
                  <span className={`analysis-level-badge level-${evaluation.final_level || evaluation.level}`}>
                    {getScoreLevelLabel(evaluation.final_level || evaluation.level)}
                  </span>
                </div>
              </div>
              <div className="analysis-summary-copy">
                <span className="analysis-mode-badge">{evaluatorModeLabels[evaluation.evaluator_mode] || evaluation.evaluator_mode}</span>
                <h2>{evaluation.judge_result?.verdict || evaluation.summary}</h2>
                <p>{evaluation.judge_result?.explanation || evaluation.summary}</p>
              </div>
              <button type="button" className="analysis-detail-button" onClick={() => setIsAnalysisDetailOpen(true)}>
                查看完整分析
              </button>
            </section>

            <div className="analysis-diagnostic-grid">
              <section className="analysis-section analysis-score-section" aria-label="维度评分">
                <div className="analysis-section-head">
                  <h3>维度评分</h3>
                  <span>条形图展示各维度强弱</span>
                </div>
                <div className="dimension-score-list">
                  {dimensionRows.map((dimension) => (
                    <div className="dimension-score-row" key={dimension.key}>
                      <div className="dimension-score-meta">
                        <span className="dimension-label">{dimension.label}</span>
                        <strong>{dimension.score}</strong>
                      </div>
                      <div className="dimension-meter" aria-label={`${dimension.label} ${dimension.score}分`}>
                        <span style={{ width: `${dimension.score}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="analysis-section" aria-label="关键问题 Top 3">
                <div className="analysis-section-head">
                  <h3>关键问题 TOP 3</h3>
                  <span>优先修复这些问题</span>
                </div>
                <div className="issue-list">
                  {issueItems.map((issue, index) => (
                    <article className="issue-item" key={issue.id}>
                      <span className="issue-rank">{index + 1}</span>
                      <div className="issue-body">
                        <h4>{issue.title}</h4>
                        <p>{issue.description}</p>
                        <small>影响：{issue.impact}</small>
                      </div>
                      <span className={`priority-badge priority-${issue.priority}`}>{priorityLabels[issue.priority]}</span>
                      <button type="button" className="secondary-button compact-button" onClick={() => addFocus(issue.id)}>
                        加入优化
                      </button>
                    </article>
                  ))}
                </div>
              </section>
            </div>

            <section className="analysis-section" aria-label="改进建议">
              <div className="analysis-section-head">
                <h3>核心改进建议</h3>
                <button type="button" className="text-link-button" onClick={() => setIsRecommendationDialogOpen(true)}>
                  查看全部建议
                </button>
              </div>
              <div className="recommendation-compact-list">
                {primaryRecommendationItems.map((item) => (
                  <article className="recommendation-compact-item" key={item.id}>
                    <div>
                      <strong>{item.currentIssue}</strong>
                      <span>{item.recommendation}</span>
                    </div>
                    <button type="button" className="secondary-button compact-button" onClick={() => addFocus(item.id)}>
                      加入优化
                    </button>
                  </article>
                ))}
              </div>
            </section>

            <section className="analysis-section next-focus-panel" aria-label="下一轮优化关注点">
              <div className="analysis-section-head">
                <h3>下一轮优化关注点</h3>
                <span>勾选后会带入下一次提示词优化</span>
              </div>
              <div className="focus-chip-list">
                {nextFocusOptions.map((item) => (
                  <label className={`focus-chip${selectedFocusIds.includes(item.id) ? " is-selected" : ""}`} key={item.id}>
                    <input
                      type="checkbox"
                      checked={selectedFocusIds.includes(item.id)}
                      onChange={() => toggleFocus(item.id)}
                    />
                    <span>{item.label}</span>
                  </label>
                ))}
              </div>
              <div className="custom-focus-row">
                <input
                  type="text"
                  value={customFocus}
                  onChange={(event) => setCustomFocus(event.target.value.slice(0, 200))}
                  placeholder="输入你希望特别关注的其他方面（选填）..."
                />
                <span>{customFocus.length} / 200</span>
              </div>
              <div className="next-focus-actions">
                <button type="button" className="secondary-button" onClick={handleGenerateAnalysis} disabled={isEvaluationLoading || isLoading}>
                  重新评估
                </button>
              </div>
            </section>

            {renderOptimizationRoutePanel({ useAnalysisContext: true })}
            <IterationProgressPanel progress={iterationProgress} candidates={result?.candidates || iterationProgress?.candidates || []} />

            {isRecommendationDialogOpen && (
              <div className="analysis-modal-backdrop" role="presentation" onClick={() => setIsRecommendationDialogOpen(false)}>
                <section
                  className="analysis-modal"
                  role="dialog"
                  aria-modal="true"
                  aria-label="全部改进建议"
                  onClick={(event) => event.stopPropagation()}
                >
                  <div className="analysis-modal-head">
                    <div>
                      <span>可直接加入下一轮优化</span>
                      <h3>全部改进建议</h3>
                    </div>
                    <button type="button" className="ghost-button compact-button" onClick={() => setIsRecommendationDialogOpen(false)}>
                      关闭
                    </button>
                  </div>
                  <div className="recommendation-table">
                    <div className="recommendation-row recommendation-head">
                      <span>当前问题</span>
                      <span>建议改法</span>
                      <span>预期效果</span>
                      <span>操作</span>
                    </div>
                    {recommendationItems.map((item) => (
                      <div className="recommendation-row" key={item.id}>
                        <span>{item.currentIssue}</span>
                        <span>{item.recommendation}</span>
                        <span>{item.expectedEffect}</span>
                        <button type="button" className="secondary-button compact-button" onClick={() => addFocus(item.id)}>
                          加入下一轮优化
                        </button>
                      </div>
                    ))}
                  </div>
                </section>
              </div>
            )}

            {isAnalysisDetailOpen && (
              <div className="analysis-modal-backdrop" role="presentation" onClick={() => setIsAnalysisDetailOpen(false)}>
                <section
                  className="analysis-modal analysis-detail-modal"
                  role="dialog"
                  aria-modal="true"
                  aria-label="完整分析"
                  onClick={(event) => event.stopPropagation()}
                >
                  <div className="analysis-modal-head">
                    <div>
                      <span>{evaluatorModeLabels[evaluation.evaluator_mode] || evaluation.evaluator_mode}</span>
                      <h3>完整分析</h3>
                    </div>
                    <button type="button" className="ghost-button compact-button" onClick={() => setIsAnalysisDetailOpen(false)}>
                      关闭
                    </button>
                  </div>
                  <div className="analysis-detail-content">
                    <h4>{evaluation.judge_result?.verdict || evaluation.summary}</h4>
                    <p>{evaluation.judge_result?.explanation || evaluation.summary || "暂无完整分析内容。"}</p>
                  </div>
                </section>
              </div>
            )}
          </div>
        )}

        {activeTab !== "result" && !evaluation && (
          <div className="analysis-locked">
            <h3>分析尚未生成</h3>
            <p>点击顶部“生成分析（可选）”后，将解锁分析 Tab。</p>
          </div>
        )}

        {activeTab !== "result" && activeTab !== "analysis" && (
          <div className="analysis-locked">
            <h3>测试效果</h3>
            <p>该区域为后续测试流程预留。</p>
          </div>
        )}
      </div>

      <IterationGuidanceDrawer
        guidance={iterationGuidance}
        onSubmit={onSubmitIterationGuidance}
        onCancel={onCancelIterationGuidance}
        disabled={isIterationLoading}
      />

      {hasResult && (
        <div className="result-footer">
          <div className="feedback-actions" aria-label="反馈状态">
            <span className="feedback-label">
              用户反馈：{feedback === "up" ? "有用" : feedback === "down" ? "不满意" : "未反馈"}
            </span>
            <button
              type="button"
              className={`feedback-button${feedback === "up" ? " is-active" : ""}`}
              onClick={() => onFeedback(feedback === "up" ? "none" : "up")}
            >
              有用
            </button>
            <button
              type="button"
              className={`feedback-button${feedback === "down" ? " is-active" : ""}`}
              onClick={() => onFeedback(feedback === "down" ? "none" : "down")}
            >
              不满意
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
