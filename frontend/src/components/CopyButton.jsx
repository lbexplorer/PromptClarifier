/**
 * Button that writes a prepared result string to the browser clipboard.
 *
 * @param {object} props - Component props.
 * @param {string} props.label - Button label and feedback label.
 * @param {string} props.value - Text copied to the clipboard.
 * @param {(label: string) => void} props.onCopied - Callback fired after a
 * successful clipboard write.
 * @param {boolean} props.disabled - Whether copying should be disabled.
 * @returns {JSX.Element} Copy button used in the result panel.
 *
 * @remarks
 * Clipboard access requires a browser context that permits
 * `navigator.clipboard.writeText`.
 */
export default function CopyButton({ label, value, onCopied, disabled }) {
  /**
   * Copy the provided value and notify the parent panel.
   *
   * @returns {Promise<void>} Resolves after the clipboard write completes.
   */
  async function handleCopy() {
    await navigator.clipboard.writeText(value);
    onCopied(label);
  }

  return (
    <button type="button" className="secondary-button" onClick={handleCopy} disabled={disabled}>
      <span aria-hidden="true">□</span>
      {label}
    </button>
  );
}
