const STEPS = ["已读取输入内容", "正在请求优化服务", "正在准备优化结果"];


export function ProgressPanel({ backendStage = "connecting" }) {
  const serviceLabel = backendStage === "starting"
    ? "正在启动本地优化服务"
    : backendStage === "ready"
      ? "本地服务已就绪"
      : "正在连接优化服务";
  return (
    <section className="pc-panel pc-progress-panel" role="status" aria-live="polite">
      <p className="pc-progress-title">PromptClarifier 正在优化你的提示词...</p>
      <div className="pc-progress-steps">
        {STEPS.map((step, index) => (
          <div className={`pc-progress-step ${index === 0 ? "is-complete" : index === 1 ? "is-active" : ""}`} key={step}>
            <span className="pc-step-indicator" aria-hidden="true">{index === 0 ? "✓" : index + 1}</span>
            <span>{index === 1 ? serviceLabel : step}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
