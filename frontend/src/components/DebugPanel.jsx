import { useState } from "react";

function formatJson(value) {
  return JSON.stringify(value, null, 2);
}

function renderEmpty(text) {
  return <div className="debug-empty">{text}</div>;
}

function renderInlineMarkdown(text) {
  const parts = String(text).split(/(\*\*[^*]+\*\*)/g);

  return parts.map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={`${part}-${index}`}>{part.slice(2, -2)}</strong>;
    }

    return <span key={`${part}-${index}`}>{part}</span>;
  });
}

function renderStructuredContent(content) {
  const lines = String(content || "").split("\n");
  const elements = [];
  let codeBuffer = [];
  let inCodeBlock = false;

  function flushCodeBlock(index) {
    if (!codeBuffer.length) {
      return;
    }

    elements.push(
      <pre className="debug-render-code" key={`code-${index}`}>
        {codeBuffer.join("\n")}
      </pre>,
    );
    codeBuffer = [];
  }

  lines.forEach((line, index) => {
    const trimmedLine = line.trim();

    if (trimmedLine.startsWith("```")) {
      if (inCodeBlock) {
        flushCodeBlock(index);
      }
      inCodeBlock = !inCodeBlock;
      return;
    }

    if (inCodeBlock) {
      codeBuffer.push(line);
      return;
    }

    if (!trimmedLine) {
      elements.push(<div className="debug-render-spacer" key={`blank-${index}`} />);
      return;
    }

    const headingMatch = trimmedLine.match(/^(#{1,6})\s+(.+)$/);
    if (headingMatch) {
      const level = Math.min(headingMatch[1].length + 3, 6);
      const HeadingTag = `h${level}`;
      elements.push(
        <HeadingTag className="debug-render-heading" key={`heading-${index}`}>
          {renderInlineMarkdown(headingMatch[2])}
        </HeadingTag>,
      );
      return;
    }

    const orderedMatch = trimmedLine.match(/^(\d+)\.\s+(.+)$/);
    if (orderedMatch) {
      elements.push(
        <div className="debug-render-list-row" key={`ordered-${index}`}>
          <span>{orderedMatch[1]}.</span>
          <p>{renderInlineMarkdown(orderedMatch[2])}</p>
        </div>,
      );
      return;
    }

    const unorderedMatch = trimmedLine.match(/^[-*]\s+(.+)$/);
    if (unorderedMatch) {
      elements.push(
        <div className="debug-render-list-row" key={`unordered-${index}`}>
          <span>-</span>
          <p>{renderInlineMarkdown(unorderedMatch[1])}</p>
        </div>,
      );
      return;
    }

    elements.push(
      <p className="debug-render-paragraph" key={`paragraph-${index}`}>
        {renderInlineMarkdown(trimmedLine)}
      </p>,
    );
  });

  flushCodeBlock(lines.length);
  return elements;
}

function MessageRenderSection({ message, index }) {
  return (
    <section className="debug-message-content-section">
      <div className="debug-message-meta">
        <strong>Message {index + 1}</strong>
        <span>role：{message.role}</span>
        <span>chars：{String(message.content || "").length}</span>
      </div>
      <div className="debug-rendered-section-content">{renderStructuredContent(message.content)}</div>
    </section>
  );
}

export default function DebugPanel({ debugResult, onBack }) {
  const [messageView, setMessageView] = useState("raw");
  const messages = debugResult?.messages || [];

  return (
    <section className="module-panel debug-panel">
      <div className="module-header">
        <div>
          <p className="eyebrow">调试模块</p>
          <h2>提示词构建调试</h2>
        </div>
        <button type="button" className="secondary-button" onClick={onBack}>
          返回工作区
        </button>
      </div>

      {!debugResult ? (
        renderEmpty("输入原始需求并点击提示词构建调试后，这里会展示完整构建过程。")
      ) : (
        <div className="debug-content">
          <div className="debug-summary">
            <span>requested_mode：{debugResult.requested_mode}</span>
            <span>resolved_mode：{debugResult.resolved_mode}</span>
            <span>task_type：{debugResult.task_type}</span>
            <span>model：{debugResult.model}</span>
          </div>

          <section className="debug-block">
            <h3>模板选择</h3>
            <pre>{formatJson(debugResult.selected_templates)}</pre>
          </section>

          <section className="debug-block">
            <h3>Warnings</h3>
            {debugResult.warnings?.length ? (
              <ul className="debug-warning-list">
                {debugResult.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : (
              renderEmpty("暂无 warning。")
            )}
          </section>

          <section className="debug-block">
            <h3>Sections</h3>
            <div className="debug-section-list">
              {debugResult.sections.map((section) => (
                <article className="debug-section-card" key={`${section.role}-${section.name}-${section.source}`}>
                  <div className="debug-section-meta">
                    <strong>{section.name}</strong>
                    <span>role：{section.role}</span>
                    <span>source：{section.source}</span>
                    <span>chars：{section.chars}</span>
                  </div>
                  <p>{section.preview}</p>
                  <details>
                    <summary>查看完整内容</summary>
                    <pre>{section.content}</pre>
                  </details>
                </article>
              ))}
            </div>
          </section>

          <section className="debug-block">
            <div className="debug-block-heading">
              <h3>Final Messages</h3>
              <div className="debug-view-tabs" role="group" aria-label="Final Messages 展示方式">
                {[
                  ["render", "渲染"],
                  ["raw", "原文"],
                  ["compare", "对比"],
                ].map(([value, label]) => (
                  <button
                    type="button"
                    key={value}
                    className={messageView === value ? "is-active" : ""}
                    onClick={() => setMessageView(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>

            {messageView === "render" && (
              <article className="debug-message-card">
                <div className="debug-rendered-message">
                  {messages.map((message, index) => (
                    <MessageRenderSection message={message} index={index} key={`${message.role}-${index}`} />
                  ))}
                </div>
              </article>
            )}

            {messageView === "raw" && <pre>{formatJson(messages)}</pre>}

            {messageView === "compare" && (
              <article className="debug-compare-card">
                <div className="debug-message-card">
                  <div className="debug-rendered-message">
                    {messages.map((message, index) => (
                      <MessageRenderSection message={message} index={index} key={`${message.role}-${index}`} />
                    ))}
                  </div>
                </div>
                <pre>{formatJson(messages)}</pre>
              </article>
            )}
          </section>
        </div>
      )}
    </section>
  );
}
