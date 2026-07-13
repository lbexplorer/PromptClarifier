function ClarificationGroup({ title, items, emptyText }) {
  return (
    <div className="pc-clarification-group">
      <h3>{title}</h3>
      {items.length ? (
        <ul>{items.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul>
      ) : (
        <p className="pc-empty-line">{emptyText}</p>
      )}
    </div>
  );
}

export function ClarificationSummary({ clarification }) {
  const confirmed = clarification?.confirmed || [];
  const missing = clarification?.missing || [];
  return (
    <div className="pc-clarification">
      <ClarificationGroup title="已明确" items={confirmed} emptyText="暂无额外摘要" />
      <ClarificationGroup title="仍需补充" items={missing} emptyText="未发现必须补充的信息" />
    </div>
  );
}
