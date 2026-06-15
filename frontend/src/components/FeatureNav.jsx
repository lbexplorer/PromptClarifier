const featureItems = [
  { id: "history", label: "历史记录", available: true },
  { id: "models", label: "模型管理", available: false },
  { id: "data", label: "数据管理", available: false },
  { id: "variables", label: "变量管理", available: false },
];

export default function FeatureNav({ activeView, onOpenFeature }) {
  return (
    <nav className="feature-nav" aria-label="功能模块">
      {featureItems.map((item) => (
        <button
          key={item.id}
          type="button"
          className={`feature-pill${activeView === item.id ? " is-active" : ""}`}
          onClick={() => onOpenFeature(item.id)}
        >
          <span>{item.label}</span>
          {!item.available && <small>占位</small>}
        </button>
      ))}
    </nav>
  );
}
