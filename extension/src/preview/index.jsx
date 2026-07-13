import { createRoot } from "react-dom/client";

import injectedStyles from "../content/styles/injected.css?inline";
import { OptimizeButton } from "../content/components/OptimizeButton.jsx";
import { ProgressPanel } from "../content/components/ProgressPanel.jsx";
import { ResultPopover } from "../content/components/ResultPopover.jsx";
import { StatusToast } from "../content/components/StatusToast.jsx";
import "./preview.css";


const MOCK_RESULT = {
  optimized_prompt: "请将以下需求改写为更清晰、可执行且适合在 Codex 中使用的提示词。在保持原意不变的前提下，明确任务目标、执行要求、约束条件和期望输出。",
  client_elapsed_ms: 2840,
  clarification: {
    confirmed: ["使用场景为 Codex", "目标是提升清晰度与可执行性"],
    missing: ["期望的输出格式", "是否需要结构化分节"],
  },
};

function PreviewFrame({ title, status = "idle", compact = false, overlay = null, narrow = false }) {
  return (
    <section className="preview-card">
      <h2>{title}</h2>
      <div className="mock-chat">
        <div className="mock-message">这是用于检查扩展注入式 UI 的开发预览页面。</div>
        <div className={`mock-composer-stack${narrow ? " is-narrow" : ""}`}>
          <div className="pc-extension-stack">
            {overlay}
            <div className="pc-toolbar-row">
              <OptimizeButton status={status} compact={compact} onClick={() => {}} />
            </div>
          </div>
          <div className="mock-composer">
            <span>帮我把这个提示词优化得更清晰，适合在 Codex 中使用，要求保留原意</span>
            <span className="mock-actions" aria-hidden="true">高　♩　↑</span>
          </div>
        </div>
      </div>
    </section>
  );
}

function PreviewApp() {
  return (
    <main className="preview-shell">
      <header>
        <p>PromptClarifier Extension</p>
        <h1>注入式 UI 状态预览</h1>
      </header>
      <style>{injectedStyles}</style>
      <div className="preview-grid">
        <PreviewFrame title="1. Composer 上方右对齐" />
        <PreviewFrame title="2. 正在优化" status="optimizing" overlay={<ProgressPanel />} />
        <PreviewFrame
          title="3. 展示优化结果"
          status="result"
          overlay={<ResultPopover result={MOCK_RESULT} onReplace={() => {}} onCopy={() => {}} onClose={() => {}} />}
        />
        <PreviewFrame
          title="4. 已替换，可撤销"
          status="replaced"
          overlay={<StatusToast message="已替换为优化后的提示词" actionLabel="撤销" onAction={() => {}} />}
        />
        <PreviewFrame title="5. 窄 Composer 图标降级" compact narrow />
      </div>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<PreviewApp />);
