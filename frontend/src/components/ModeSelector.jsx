const modes = [
  { value: "auto", label: "自动判断" },
  { value: "concise", label: "简洁改写" },
  { value: "structured", label: "结构化说明" },
];

export default function ModeSelector({ value, onChange }) {
  return (
    <label className="field">
      <span>优化模式</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {modes.map((mode) => (
          <option key={mode.value} value={mode.value}>
            {mode.label}
          </option>
        ))}
      </select>
    </label>
  );
}
