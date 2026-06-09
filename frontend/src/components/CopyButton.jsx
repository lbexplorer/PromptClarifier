export default function CopyButton({ label, value, onCopied, disabled }) {
  async function handleCopy() {
    await navigator.clipboard.writeText(value);
    onCopied(label);
  }

  return (
    <button type="button" className="secondary-button" onClick={handleCopy} disabled={disabled}>
      {label}
    </button>
  );
}
