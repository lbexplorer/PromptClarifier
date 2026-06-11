import { useState } from "react";
import { optimizePrompt } from "./api/optimize.js";
import ModeSelector from "./components/ModeSelector.jsx";
import PromptInput from "./components/PromptInput.jsx";
import ResultPanel from "./components/ResultPanel.jsx";

/**
 * Root application component for the local PromptClarifier UI.
 *
 * @returns {JSX.Element} Two-column workspace containing prompt input, mode
 * selection, submission state, error display, results, and copy controls.
 *
 * @remarks
 * The component owns page-level state only. API transport, mode selection, and
 * result rendering stay in separate modules so they can evolve independently.
 */
export default function App() {
  const [rawPrompt, setRawPrompt] = useState("");
  const [mode, setMode] = useState("auto");
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [copiedLabel, setCopiedLabel] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  /**
   * Validate input and call the optimize API.
   *
   * @returns {Promise<void>} Updates local state with either the response data
   * or a user-facing error message.
   *
   * @remarks
   * Empty input is rejected locally to avoid unnecessary backend calls. The
   * selected mode is sent unchanged so the backend remains the source of truth
   * for mode normalization and template selection.
   */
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

  /**
   * Show temporary feedback after a copy action.
   *
   * @param {string} label - Label of the copy button that completed.
   * @returns {void}
   */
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
