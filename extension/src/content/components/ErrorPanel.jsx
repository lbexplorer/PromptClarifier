export function ErrorPanel({ message, onRetry, onClose }) {
  return (
    <section className="pc-panel pc-error-panel" role="alert">
      <div>
        <strong>优化未完成</strong>
        <p>{message}</p>
      </div>
      <div className="pc-error-actions">
        <button type="button" className="pc-primary-action" onClick={onRetry}>重试</button>
        <button type="button" className="pc-secondary-action" onClick={onClose}>关闭</button>
      </div>
    </section>
  );
}
