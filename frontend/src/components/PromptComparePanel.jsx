import { useState } from "react";
import Icon from "./Icon.jsx";

function countText(value) {
  return value?.length || 0;
}

export default function PromptComparePanel({ rawPrompt, optimizedPrompt, model }) {
  const [isRawCollapsed, setIsRawCollapsed] = useState(false);
  const [isOptimizedCollapsed, setIsOptimizedCollapsed] = useState(false);

  function toggleRawCollapsed() {
    setIsRawCollapsed((collapsed) => {
      if (!collapsed && isOptimizedCollapsed) {
        return collapsed;
      }
      return !collapsed;
    });
  }

  function toggleOptimizedCollapsed() {
    setIsOptimizedCollapsed((collapsed) => {
      if (!collapsed && isRawCollapsed) {
        return collapsed;
      }
      return !collapsed;
    });
  }

  return (
    <section className="prompt-compare-panel" aria-label="Prompt 对照面板">
      <div className="compare-panel-head">
        <div>
          <span className="compare-kicker">Prompt 对照</span>
          <h2>原始需求与优化结果</h2>
        </div>
        {model && <span className="compare-model-badge">{model}</span>}
      </div>

      <div className="compare-stack">
        <article className={`compare-block${isRawCollapsed ? " is-collapsed" : ""}`}>
          <div className="compare-block-head">
            <span>
              <Icon name="fileText" size={15} />
              原始需求
            </span>
            <div className="compare-block-actions">
              <small>{countText(rawPrompt)} 字</small>
              <button type="button" onClick={toggleRawCollapsed} disabled={!isRawCollapsed && isOptimizedCollapsed}>
                {isRawCollapsed ? "展开" : "收起"}
              </button>
            </div>
          </div>
          <pre hidden={isRawCollapsed}>{rawPrompt || "暂无原始需求。"}</pre>
        </article>

        <article className={`compare-block compare-block-optimized${isOptimizedCollapsed ? " is-collapsed" : ""}`}>
          <div className="compare-block-head">
            <span>
              <Icon name="sparkles" size={15} />
              优化后提示词
            </span>
            <div className="compare-block-actions">
              <small>{countText(optimizedPrompt)} 字</small>
              <button type="button" onClick={toggleOptimizedCollapsed} disabled={!isOptimizedCollapsed && isRawCollapsed}>
                {isOptimizedCollapsed ? "展开" : "收起"}
              </button>
            </div>
          </div>
          <pre hidden={isOptimizedCollapsed}>{optimizedPrompt || "暂无优化结果。"}</pre>
        </article>
      </div>
    </section>
  );
}
