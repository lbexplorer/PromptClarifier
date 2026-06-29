import { useMemo, useState } from "react";
import { filterHistoryRecords, groupHistoryRecords } from "../utils/historyStore.js";

const modeLabels = {
  auto: "自动",
  basic: "基础",
  professional: "专业",
  planning: "规划",
};

const feedbackLabels = {
  none: "未反馈",
  up: "有用",
  down: "不满意",
};

const evaluatorModeLabels = {
  rule_only: "规则分析",
  embedding_only: "Embedding 语义分析",
  rule_embedding: "规则 + 语义",
  rule_embedding_judge: "综合 Judge",
};

function formatTime(value) {
  if (!value) {
    return "";
  }

  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function getPreview(text, maxLength = 120) {
  const normalizedText = String(text || "").replace(/\s+/g, " ").trim();
  if (normalizedText.length <= maxLength) {
    return normalizedText;
  }

  return `${normalizedText.slice(0, maxLength)}...`;
}

export default function HistoryPanel({
  records,
  query,
  onQueryChange,
  onBack,
  onUse,
  onDelete,
  onDeleteGroup,
  onClear,
}) {
  const groups = useMemo(() => groupHistoryRecords(filterHistoryRecords(records, query)), [records, query]);
  const [collapsedGroups, setCollapsedGroups] = useState({});
  const [expandedVersions, setExpandedVersions] = useState({});

  function isCollapsed(group) {
    return collapsedGroups[group.id] ?? false;
  }

  function toggleGroup(groupId) {
    setCollapsedGroups((current) => ({ ...current, [groupId]: !current[groupId] }));
  }

  function isVersionExpanded(record) {
    return Boolean(expandedVersions[record.id]);
  }

  function toggleVersion(recordId) {
    setExpandedVersions((current) => ({ ...current, [recordId]: !current[recordId] }));
  }

  return (
    <section className="module-panel history-panel">
      <div className="history-header">
        <div>
          <p className="eyebrow">工作区模块</p>
          <h2>历史记录</h2>
        </div>
        <div className="history-tools">
          <label className="history-search">
            <span>搜索</span>
            <input
              type="search"
              value={query}
              onChange={(event) => onQueryChange(event.target.value)}
              placeholder="搜索历史记录..."
            />
          </label>
          <button type="button" className="ghost-button" onClick={onClear} disabled={records.length === 0}>
            清空
          </button>
          <button type="button" className="secondary-button" onClick={onBack}>
            返回工作区
          </button>
        </div>
      </div>

      {groups.length === 0 ? (
        <div className="history-empty">暂无历史记录。完成一次优化后，这里会保存对应版本。</div>
      ) : (
        <div className="history-list">
          {groups.map((group) => {
            const collapsed = isCollapsed(group);
            const latest = group.latestRecord;

            return (
              <article className="history-group-card" key={group.id}>
                <div className="history-group-top">
                  <div className="history-group-summary">
                    <div className="history-meta-line">
                      <span>创建于 {formatTime(group.createdAt)}</span>
                      <span>{modeLabels[latest.resolvedMode] || latest.resolvedMode}</span>
                      <span>用户</span>
                      <span>{group.versions.length} 个版本</span>
                      <span>最新 V{group.latestVersion}</span>
                    </div>
                    <p>{group.rawPrompt}</p>
                    <p className="history-latest-preview">最新优化：{getPreview(latest.optimizedPrompt)}</p>
                  </div>
                  <div className="history-actions">
                    <button
                      type="button"
                      className="secondary-button"
                      aria-expanded={!collapsed}
                      onClick={() => toggleGroup(group.id)}
                    >
                      {collapsed ? "展开版本" : "收起版本"}
                    </button>
                    <button type="button" className="secondary-button" onClick={() => onUse(latest)}>
                      使用最新
                    </button>
                    <button type="button" className="danger-button" onClick={() => onDeleteGroup(group.id)}>
                      删除整组
                    </button>
                  </div>
                </div>

                {!collapsed && (
                  <div className="history-version-list">
                    {group.versions.map((record) => (
                      <div className="history-version-row" key={record.id}>
                        <div className="history-version-main">
                          <button
                            type="button"
                            className="history-version-toggle"
                            aria-expanded={isVersionExpanded(record)}
                            onClick={() => toggleVersion(record.id)}
                          >
                            <strong>{isVersionExpanded(record) ? "▼" : "›"} V{record.version}</strong>
                            <span>{formatTime(record.createdAt)}</span>
                            <span>{record.model}</span>
                            <span>{modeLabels[record.resolvedMode] || record.resolvedMode}</span>
                          </button>
                          <p className="history-optimized-preview">
                            优化后：{getPreview(record.optimizedPrompt, isVersionExpanded(record) ? 800 : 180)}
                          </p>
                          <div className="history-tags">
                            <span>{record.copied ? "已复制" : "未复制"}</span>
                            <span>{feedbackLabels[record.feedback] || feedbackLabels.none}</span>
                            <span>任务：{record.taskType || "未识别"}</span>
                            <span>
                              {record.evaluation
                                ? `评分：${record.evaluation.final_score ?? record.evaluation.overall_score}`
                                : "未分析"}
                            </span>
                          </div>
                          {isVersionExpanded(record) && (
                            <div className="history-version-detail">
                              <div>
                                <strong>已明确</strong>
                                <p>{record.clarification?.confirmed?.join("、") || "暂无"}</p>
                              </div>
                              <div>
                                <strong>仍需补充</strong>
                                <p>{record.clarification?.missing?.join("、") || "暂无"}</p>
                              </div>
                              {record.evaluation && (
                                <div>
                                  <strong>分析结果</strong>
                                  <p>
                                    {evaluatorModeLabels[record.evaluation.evaluator_mode] || record.evaluation.evaluator_mode}，
                                    最终 {record.evaluation.final_score ?? record.evaluation.overall_score}分，
                                    {record.evaluation.summary}
                                  </p>
                                </div>
                              )}
                              {record.evaluation?.judge_result && (
                                <div>
                                  <strong>LLM Judge</strong>
                                  <p>
                                    {record.evaluation.judge_result.verdict}；来源：
                                    {record.evaluation.judge_result.judge_source}
                                  </p>
                                </div>
                              )}
                              {record.evaluation?.semantic_findings && (
                                <div>
                                  <strong>语义分析</strong>
                                  <p>
                                    相似度 {Math.round(record.evaluation.semantic_findings.similarity_score * 100)}%，
                                    意图{record.evaluation.semantic_findings.intent_preserved ? "已保留" : "可能偏移"}，
                                    预测任务：{record.evaluation.semantic_findings.predicted_task_type}，
                                    风险：{record.evaluation.semantic_findings.risk_level}
                                  </p>
                                </div>
                              )}
                            </div>
                          )}
                        </div>
                        <div className="history-actions">
                          <button type="button" className="secondary-button" onClick={() => onUse(record)}>
                            使用
                          </button>
                          <button type="button" className="danger-button" onClick={() => onDelete(record.id)}>
                            删除
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
