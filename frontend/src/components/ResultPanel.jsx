import CopyButton from "./CopyButton.jsx";

const resultTitleByMode = {
  basic: "基础优化结果",
  professional: "专业改写结果",
  planning: "步骤规划结果",
};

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
 * @returns {JSX.Element} Result panel with optimized prompt, clarification, and
 * copy controls.
 *
 * @remarks
 * The panel treats `result` as read-only display data. Copy buttons are disabled
 * until a valid backend response exists.
 */
export default function ResultPanel({ result, copiedLabel, onCopied, currentRecord, onReoptimize, onFeedback, isLoading }) {
  const hasResult = Boolean(result);
  const resultTitle = hasResult ? resultTitleByMode[result.mode] || "优化结果" : "等待优化";
  const feedback = currentRecord?.feedback || "none";

  return (
    <section className="result-panel" aria-live="polite">
      <div className="result-header">
        <div className="result-tabs" role="tablist" aria-label="结果视图">
          <button type="button" className="result-tab is-active" role="tab" aria-selected="true">
            优化结果
          </button>
          <button type="button" className="result-tab" role="tab" aria-selected="false" disabled>
            质量反馈
          </button>
          <button type="button" className="result-tab" role="tab" aria-selected="false" disabled>
            测试效果
          </button>
        </div>
        <div className="result-score" aria-label="结果状态">
          <span>质量反馈</span>
          <strong>{feedback === "up" ? "有用" : feedback === "down" ? "待改进" : "未评价"}</strong>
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
