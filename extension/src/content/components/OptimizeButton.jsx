export function OptimizeButton({ status, compact = false, onClick }) {
  const isBusy = status === "reading" || status === "optimizing" || status === "replacing";
  const label = isBusy ? "优化中..." : "优化提示词";
  return (
    <button
      type="button"
      className={`pc-optimize-button${isBusy ? " is-busy" : ""}${compact ? " is-compact" : ""}`}
      onClick={onClick}
      disabled={isBusy}
      aria-label={isBusy ? "PromptClarifier 正在优化提示词" : "使用 PromptClarifier 优化提示词"}
      title="使用 PromptClarifier 优化提示词"
    >
      <span className="pc-sparkle" aria-hidden="true">✦</span>
      <span className="pc-button-label">{label}</span>
    </button>
  );
}
