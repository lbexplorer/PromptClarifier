export function StatusToast({ message, actionLabel, onAction }) {
  return (
    <div className="pc-toast" role="status">
      <span className="pc-toast-check" aria-hidden="true">✓</span>
      <span>{message}</span>
      {actionLabel && (
        <button type="button" onClick={onAction}>{actionLabel}</button>
      )}
    </div>
  );
}
