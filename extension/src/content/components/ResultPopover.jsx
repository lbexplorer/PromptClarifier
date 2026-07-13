import { ClarificationSummary } from "./ClarificationSummary.jsx";


export function formatElapsedTime(milliseconds) {
  const seconds = Math.max(0, Number(milliseconds) || 0) / 1000;
  if (seconds < 10) {
    return `${seconds.toFixed(1)} 秒`;
  }
  if (seconds < 60) {
    return `${Math.round(seconds)} 秒`;
  }
  const minutes = Math.floor(seconds / 60);
  const remainingSeconds = Math.round(seconds % 60);
  return `${minutes} 分 ${remainingSeconds} 秒`;
}

export function ResultPopover({ result, onReplace, onCopy, onClose }) {
  return (
    <section className="pc-panel pc-result-panel" role="dialog" aria-modal="false" aria-label="提示词优化结果">
      <header className="pc-result-header">
        <div className="pc-brand-title"><span aria-hidden="true">✦</span> PromptClarifier</div>
        <button type="button" className="pc-icon-button" onClick={onClose} aria-label="关闭结果">×</button>
      </header>
      <div className="pc-result-body">
        <div className="pc-result-title-row">
          <h2>优化后提示词</h2>
          <span className="pc-elapsed-time">总体耗时：{formatElapsedTime(result.client_elapsed_ms)}</span>
        </div>
        <div className="pc-prompt-preview">{result.optimized_prompt}</div>
        <ClarificationSummary clarification={result.clarification} />
      </div>
      <footer className="pc-result-actions">
        <button type="button" className="pc-primary-action" onClick={onReplace}>替换输入框</button>
        <button type="button" className="pc-secondary-action" onClick={onCopy}>复制</button>
        <button type="button" className="pc-secondary-action" onClick={onClose}>关闭</button>
      </footer>
    </section>
  );
}
