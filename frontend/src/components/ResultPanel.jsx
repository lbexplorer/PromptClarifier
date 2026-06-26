import CopyButton from "./CopyButton.jsx";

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
  evaluatorMode,
  onEvaluatorModeChange,
  isLoading,
  isEvaluationLoading,
}) {
  const hasResult = Boolean(result);
  const resultTitle = hasResult ? resultTitleByMode[result.mode] || "优化结果" : "等待优化";
  const feedback = currentRecord?.feedback || "none";
  const evaluation = result?.evaluation || null;
  const semanticFindings = evaluation?.semantic_findings || null;
  const judgeResult = evaluation?.judge_result || null;
  const evaluationScore = getEvaluationScore(evaluation);
  const displayLevel = evaluation?.final_level || evaluation?.level;
  const evaluationLevel = evaluation ? evaluationLevelLabels[displayLevel] || displayLevel : "待评估";

  return (
    <section className="result-panel" aria-live="polite">
      <div className="result-header">
        <div className="result-tabs" role="tablist" aria-label="结果视图">
          <button type="button" className="result-tab is-active" role="tab" aria-selected="true">
            优化结果
          </button>
          <button type="button" className="result-tab" role="tab" aria-selected="false">
            质量反馈
          </button>
          <button type="button" className="result-tab" role="tab" aria-selected="false" disabled>
            测试效果
          </button>
        </div>
        <div className="result-score" aria-label="结果状态">
          <span>最终评分</span>
          <strong>{evaluationScore ? `${evaluationScore}分` : "未分析"}</strong>
        </div>
      </div>

      {copiedLabel && <div className="copy-note">{copiedLabel}成功</div>}

      <div className="result-body">
        <div className="result-toolbar">
          <div>
            <p className="eyebrow">当前输出</p>
            <h2>{resultTitle}</h2>
          </div>
          {hasResult && <div className="result-meta">模型：{result.model || "Mock"}</div>}
        </div>

        <div className="output-block output-card">
          <div className="output-title-row">
            <h3>
              <span aria-hidden="true">✦</span>
              优化后提示词
            </h3>
            <CopyButton
              label="复制"
              value={result?.optimized_prompt || ""}
              onCopied={onCopied}
              disabled={!hasResult}
            />
          </div>
          <pre>{result?.optimized_prompt || "输入需求并点击优化后，这里会展示可复制的优化结果。"}</pre>
        </div>

        <div className="output-block output-card">
          <h3>
            <span aria-hidden="true">☷</span>
            提示词优化结果分析
          </h3>
          {hasResult ? (
            <div className="clarification">
              <p>
                <strong>已明确：</strong>
                {result.clarification.confirmed.join("、")}
              </p>
              <p>
                <strong>仍需补充：</strong>
                {result.clarification.missing.join("、")}
              </p>
            </div>
          ) : (
            <p className="empty-text">这里会展示已明确的信息，以及继续完善提示词时值得补充的内容。</p>
          )}
        </div>

        <div className="output-block output-card evaluation-card">
          <div className="evaluation-summary">
            <div>
              <p className="eyebrow">质量评估</p>
              <h3>
                <span aria-hidden="true">◇</span>
                最终校准结果
              </h3>
            </div>
            <div className={`evaluation-badge level-${evaluation?.level || "pending"}`}>
              <strong>{evaluationScore || "--"}</strong>
              <span>{evaluationLevel}</span>
            </div>
            {hasResult && (
              <div className="evaluation-actions">
                <label className="evaluation-mode-select">
                  <span>评估方式</span>
                  <select
                    value={evaluatorMode}
                    onChange={(event) => onEvaluatorModeChange(event.target.value)}
                    disabled={isEvaluationLoading || isLoading}
                  >
                    {Object.entries(evaluatorModeLabels).map(([value, label]) => (
                      <option value={value} key={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="secondary-button evaluation-action"
                  onClick={onAnalyze}
                  disabled={isEvaluationLoading || isLoading}
                >
                  {isEvaluationLoading ? "分析中..." : evaluation ? "重新分析" : "分析提示词"}
                </button>
              </div>
            )}
          </div>

          {evaluation ? (
            <>
              <p className="evaluation-text">{evaluation.summary}</p>
              {evaluation.calibration_notes?.length > 0 && (
                <div className="calibration-notes">
                  {evaluation.calibration_notes.map((note) => (
                    <span key={note}>{note}</span>
                  ))}
                </div>
              )}
              {judgeResult && (
                <div className="judge-panel">
                  <div className="semantic-panel-head">
                    <div>
                      <p className="eyebrow">LLM Judge</p>
                      <h4>{judgeResult.verdict}</h4>
                    </div>
                    <span className="semantic-risk">来源：{judgeResult.judge_source}</span>
                  </div>
                  <p>{judgeResult.explanation}</p>
                  <div className="semantic-summary-grid">
                    <span>Judge 分：{judgeResult.judge_score}</span>
                    <span>置信度：{Math.round(judgeResult.confidence * 100)}%</span>
                  </div>
                  {judgeResult.suggestions?.length > 0 && (
                    <p>
                      <strong>建议：</strong>
                      {judgeResult.suggestions.join("；")}
                    </p>
                  )}
                </div>
              )}
              {evaluation.metrics.length > 0 && (
                <div className="evaluation-grid">
                  {evaluation.metrics.map((metric) => (
                    <article className="evaluation-metric" key={metric.key}>
                      <div className="evaluation-metric-head">
                        <strong>{metric.label}</strong>
                        <span>{metric.score}分</span>
                      </div>
                      <div className="evaluation-meter" aria-hidden="true">
                        <span style={{ width: `${metric.score}%` }} />
                      </div>
                      <p>
                        <strong>依据：</strong>
                        {metric.evidence.join("；")}
                      </p>
                      <p>
                        <strong>建议：</strong>
                        {metric.suggestions.join("；")}
                      </p>
                    </article>
                  ))}
                </div>
              )}
              {semanticFindings && (
                <div className="semantic-panel">
                  <div className="semantic-panel-head">
                    <div>
                      <p className="eyebrow">语义分析</p>
                      <h4>Embedding 语义评估</h4>
                    </div>
                    <span className={`semantic-risk risk-${semanticFindings.risk_level}`}>
                      {semanticRiskLabels[semanticFindings.risk_level] || semanticFindings.risk_level}
                    </span>
                  </div>
                  <div className="semantic-summary-grid">
                    <span>相似度：{Math.round(semanticFindings.similarity_score * 100)}%</span>
                    <span>意图保留：{semanticFindings.intent_preserved ? "是" : "否"}</span>
                    <span>预测任务：{semanticFindings.predicted_task_type}</span>
                  </div>
                  <p>
                    <strong>风险原因：</strong>
                    {semanticFindings.risk_reasons.join("；")}
                  </p>
                </div>
              )}
              <div className="evaluation-extensions" aria-label="后续评估器状态">
                <span>LLM Judge：{evaluation.extension_status?.llm_judge || "reserved"}</span>
                <span>Rule：{evaluation.extension_status?.rule_based || "reserved"}</span>
                <span>Embedding：{evaluation.extension_status?.embedding_semantic || "reserved"}</span>
                <span>模式：{evaluatorModeLabels[evaluation.evaluator_mode] || evaluation.evaluator_mode}</span>
              </div>
            </>
          ) : (
            <p className="empty-text">
              {hasResult
                ? "默认不进行质量分析。点击“分析提示词”后，这里会展示基于规则的质量评分、维度依据和改进建议。"
                : "完成优化后，可点击分析按钮查看基于规则的质量评分、维度依据和改进建议。"}
            </p>
          )}
        </div>
      </div>

      <div className="result-footer">
        <CopyButton
          label="复制完整结果"
          value={result?.full_text || ""}
          onCopied={onCopied}
          disabled={!hasResult}
        />
        {hasResult && (
          <>
            <button type="button" className="secondary-button" onClick={onReoptimize} disabled={isLoading}>
              <span aria-hidden="true">✦</span>
              再次优化
            </button>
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
          </>
        )}
      </div>
    </section>
  );
}
