const placeholderCopy = {
  models: {
    title: "模型管理",
    description: "后续可在这里管理默认模型、专业模型路由和模型显示名称。",
  },
  data: {
    title: "数据管理",
    description: "后续可在这里导入、导出或清理本地数据。",
  },
  variables: {
    title: "变量管理",
    description: "后续可在这里维护常用变量、占位符和复用片段。",
  },
};

export default function PlaceholderPanel({ view, onBack }) {
  const copy = placeholderCopy[view] || {
    title: "功能模块",
    description: "该模块已预留入口，后续会继续完善。",
  };

  return (
    <section className="module-panel placeholder-panel">
      <div className="module-header">
        <div>
          <p className="eyebrow">预留模块</p>
          <h2>{copy.title}</h2>
        </div>
        <button type="button" className="secondary-button" onClick={onBack}>
          返回工作区
        </button>
      </div>
      <p>{copy.description}</p>
    </section>
  );
}
