import CopyButton from "./CopyButton.jsx";

/**
 * Render optimization output and copy actions.
 *
 * @param {object} props - Component props.
 * @param {object|null} props.result - OptimizeResponse from the backend, or
 * null before the first successful request.
 * @param {string} props.copiedLabel - Last copied button label for feedback.
 * @param {(label: string) => void} props.onCopied - Callback passed to copy
 * buttons.
 * @returns {JSX.Element} Result panel with optimized prompt, clarification, and
 * copy controls.
 *
 * @remarks
 * The panel treats `result` as read-only display data. Copy buttons are disabled
 * until a valid backend response exists.
 */
export default function ResultPanel({ result, copiedLabel, onCopied }) {
  const hasResult = Boolean(result);

  return (
    <section className="result-panel" aria-live="polite">
      <div className="result-toolbar">
        <div>
          <p className="eyebrow">优化结果</p>
          <h2>{hasResult ? result.task_type : "等待输入"}</h2>
        </div>
        <div className="copy-actions">
          <CopyButton
            label="复制完整结果"
            value={result?.full_text || ""}
            onCopied={onCopied}
            disabled={!hasResult}
          />
          <CopyButton
            label="仅复制优化后提示词"
            value={result?.optimized_prompt || ""}
            onCopied={onCopied}
            disabled={!hasResult}
          />
        </div>
      </div>

      {copiedLabel && <div className="copy-note">{copiedLabel}成功</div>}

      <div className="output-block">
        <h3>优化后提示词</h3>
        <pre>{result?.optimized_prompt || "提交原始需求后，这里会显示 Mock 优化结果。"}</pre>
      </div>

      <div className="output-block">
        <h3>需求澄清</h3>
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
          <p className="empty-text">这里会展示已明确内容和仍需补充内容。</p>
        )}
      </div>
    </section>
  );
}
