export default function PromptInput({ value, onChange }) {
  return (
    <label className="field prompt-field">
      <span>原始需求</span>
      <textarea
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder="输入需要优化的原始提示词或任务描述..."
      />
    </label>
  );
}
