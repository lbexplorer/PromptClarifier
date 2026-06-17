/**
 * Controlled textarea for the user's original requirement or prompt.
 *
 * @param {object} props - Component props.
 * @param {string} props.value - Current textarea value.
 * @param {(value: string) => void} props.onChange - Callback fired with the
 * latest textarea value.
 * @returns {JSX.Element} Labeled prompt input field.
 */
export default function PromptInput({ value, onChange }) {
  const characterCount = value.length;

  return (
    <label className="field prompt-field">
      <span className="field-heading">
        <span>
          原始需求
          <small>输入待澄清的任务、目标或原始提示词</small>
        </span>
        <strong>{characterCount}/2000</strong>
      </span>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="输入需要优化的原始提示词或任务描述..."
      />
    </label>
  );
}
