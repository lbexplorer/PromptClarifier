import { useState } from "react";
import { optimizePrompt } from "./api/optimize.js";
import ModeSelector from "./components/ModeSelector.jsx";
import PromptInput from "./components/PromptInput.jsx";
import ResultPanel from "./components/ResultPanel.jsx";

export default function App() {
  const [rawPrompt, setRawPrompt] = useState("");
  const [mode, setMode] = useState("auto");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [copiedLabel, setCopiedLabel] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  async function handleOptimize() {
    setError("");
    setCopiedLabel("");

    if (!rawPrompt.trim()) {
      setError("请先输入原始需求。");
      return;
    }

    setIsLoading(true);
    try {
      const data = await optimizePrompt({ raw_prompt: rawPrompt, mode });
      setResult(data);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsLoading(false);
    }
  }

  function handleCopied(label) {
    setCopiedLabel(label);
    window.setTimeout(() => setCopiedLabel(""), 1600);
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <p className="eyebrow">PromptClarifier</p>
        <h1>AI 需求澄清与提示词优化助手</h1>
      </header>

      <div className="workspace">
        <section className="input-panel">
          <PromptInput value={rawPrompt} onChange={setRawPrompt} />
          <div className="controls">
            <ModeSelector value={mode} onChange={setMode} />
            <button type="button" className="primary-button" onClick={handleOptimize} disabled={isLoading}>
              {isLoading ? "优化中..." : "优化提示词"}
            </button>
          </div>
          {error && <div className="error-message">{error}</div>}
        </section>

        <ResultPanel result={result} copiedLabel={copiedLabel} onCopied={handleCopied} />
      </div>
    </main>
  );
}
