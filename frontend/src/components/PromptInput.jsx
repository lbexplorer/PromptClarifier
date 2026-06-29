import Icon from "./Icon.jsx";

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
        <span className="field-title">
          <span className="field-title-main">
            <Icon name="fileText" size={16} />
            原始需求
          </span>
          <small>输入待澄清的任务、目标或原始提示词</small>
        </span>
        <strong>{characterCount}/2000</strong>
      </span>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="请描述要达成的目标、背景上下文、关键约束和期望输出格式。例如：面向谁、要解决什么问题、必须遵守哪些限制、最终希望得到怎样的结果。"
      />
    </label>
  );
}
