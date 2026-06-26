import { useEffect, useState } from "react";
import { debugPromptMessages, evaluatePrompt, optimizePrompt } from "./api/optimize.js";
import DebugPanel from "./components/DebugPanel.jsx";
import FeatureNav from "./components/FeatureNav.jsx";
import HistoryPanel from "./components/HistoryPanel.jsx";
import ModeSelector from "./components/ModeSelector.jsx";
import PlaceholderPanel from "./components/PlaceholderPanel.jsx";
import PromptInput from "./components/PromptInput.jsx";
import ResultPanel from "./components/ResultPanel.jsx";
import {
  createHistoryRecord,
  loadHistoryRecords,
  recordToResult,
  saveHistoryRecords,
  updateHistoryRecord,
} from "./utils/historyStore.js";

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
  const [debugResult, setDebugResult] = useState(null);
  const [currentRecord, setCurrentRecord] = useState(null);
  const [sourceRecord, setSourceRecord] = useState(null);
  const [historyRecords, setHistoryRecords] = useState(() => loadHistoryRecords());
  const [activeView, setActiveView] = useState("workspace");
  const [historyQuery, setHistoryQuery] = useState("");
  const [error, setError] = useState("");
  const [copiedLabel, setCopiedLabel] = useState("");
  const [evaluatorMode, setEvaluatorMode] = useState("rule_embedding_judge");
  const [isLoading, setIsLoading] = useState(false);
  const [isDebugLoading, setIsDebugLoading] = useState(false);
  const [isEvaluationLoading, setIsEvaluationLoading] = useState(false);

  useEffect(() => {
    saveHistoryRecords(historyRecords);
  }, [historyRecords]);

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
  async function handleOptimize(options = {}) {
    setError("");
    setCopiedLabel("");

    if (!rawPrompt.trim()) {
      setError("请先输入原始需求。");
      return;
    }

    setIsLoading(true);
    try {
      const data = await optimizePrompt({ raw_prompt: rawPrompt, mode });
      const newRecord = createHistoryRecord({
        rawPrompt,
        requestedMode: mode,
        response: data,
        existingRecords: historyRecords,
        sourceRecord: options.sourceRecord || sourceRecord,
      });

      setResult(data);
      setCurrentRecord(newRecord);
      setSourceRecord(newRecord);
      setHistoryRecords((records) => [newRecord, ...records]);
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
    if (currentRecord) {
      const updatedRecords = updateHistoryRecord(historyRecords, currentRecord.id, { copied: true });
      setHistoryRecords(updatedRecords);
      setCurrentRecord({ ...currentRecord, copied: true });
    }
    window.setTimeout(() => setCopiedLabel(""), 1600);
  }

  async function handleAnalyzePrompt() {
    setError("");
    setCopiedLabel("");

    if (!result?.optimized_prompt) {
      setError("请先完成一次提示词优化。");
      return;
    }

    setIsEvaluationLoading(true);
    try {
      const evaluation = await evaluatePrompt({
        raw_prompt: rawPrompt,
        optimized_prompt: result.optimized_prompt,
        mode: result.mode || mode,
        task_type: result.task_type || currentRecord?.taskType || "simple_task",
        evaluator_mode: evaluatorMode,
      });
      const updatedResult = { ...result, evaluation };

      setResult(updatedResult);
      if (currentRecord) {
        const updatedRecords = updateHistoryRecord(historyRecords, currentRecord.id, { evaluation });
        setHistoryRecords(updatedRecords);
        const updatedRecord = { ...currentRecord, evaluation };
        setCurrentRecord(updatedRecord);
        if (sourceRecord?.id === currentRecord.id) {
          setSourceRecord(updatedRecord);
        }
      }
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsEvaluationLoading(false);
    }
  }

  async function handleDebugMessages() {
    setError("");
    setCopiedLabel("");

    if (!rawPrompt.trim()) {
      setError("请先输入原始需求。");
      return;
    }

    setIsDebugLoading(true);
    try {
      const data = await debugPromptMessages({ raw_prompt: rawPrompt, mode });
      setDebugResult(data);
      setActiveView("debug");
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setIsDebugLoading(false);
    }
  }

  function handleFeedback(feedback) {
    if (!currentRecord) {
      return;
    }

    const updatedRecords = updateHistoryRecord(historyRecords, currentRecord.id, { feedback });
    setHistoryRecords(updatedRecords);
    setCurrentRecord({ ...currentRecord, feedback });
  }

  function handleUseHistory(record) {
    setRawPrompt(record.rawPrompt);
    setMode(record.requestedMode || "auto");
    setResult(recordToResult(record));
    setCurrentRecord(record);
    setSourceRecord(record);
    setEvaluatorMode(record.evaluation?.evaluator_mode || "rule_embedding_judge");
    setCopiedLabel("");
    setError("");
    setActiveView("workspace");
  }

  function handleDeleteHistory(id) {
    setHistoryRecords((records) => records.filter((record) => record.id !== id));
    if (currentRecord?.id === id) {
      setCurrentRecord(null);
      setSourceRecord(null);
      setResult(null);
    }
  }

  function handleDeleteHistoryGroup(sourceId) {
    setHistoryRecords((records) => records.filter((record) => record.sourceId !== sourceId && record.rawPrompt !== sourceId));
    if (currentRecord?.sourceId === sourceId || currentRecord?.rawPrompt === sourceId) {
      setCurrentRecord(null);
      setSourceRecord(null);
      setResult(null);
    }
  }

  function handleClearHistory() {
    setHistoryRecords([]);
    setCurrentRecord(null);
    setSourceRecord(null);
    setResult(null);
  }

  function handleOpenFeature(view) {
    setActiveView(view);
    setError("");
  }

  function renderActiveView() {
    if (activeView === "history") {
      return (
        <HistoryPanel
          records={historyRecords}
          query={historyQuery}
          onQueryChange={setHistoryQuery}
          onBack={() => setActiveView("workspace")}
          onUse={handleUseHistory}
          onDelete={handleDeleteHistory}
          onDeleteGroup={handleDeleteHistoryGroup}
          onClear={handleClearHistory}
        />
      );
    }

    if (activeView === "debug") {
      return <DebugPanel debugResult={debugResult} onBack={() => setActiveView("workspace")} />;
    }

    if (activeView !== "workspace") {
      return <PlaceholderPanel view={activeView} onBack={() => setActiveView("workspace")} />;
    }

    return (
      <div className="workspace">
        <section className="input-panel">
          <PromptInput value={rawPrompt} onChange={setRawPrompt} />
          <div className="settings-panel" aria-label="优化设置">
            <div className="settings-heading">
              <span className="section-icon" aria-hidden="true">⌁</span>
              <h2>优化设置</h2>
            </div>
            <ModeSelector value={mode} onChange={setMode} />
          </div>
          <div className="controls">
            <button type="button" className="primary-button" onClick={() => handleOptimize()} disabled={isLoading}>
              <span aria-hidden="true">✦</span>
              {isLoading ? "优化中..." : "开始优化"}
            </button>
            <button
              type="button"
              className="secondary-button"
              onClick={handleDebugMessages}
              disabled={isDebugLoading || isLoading}
            >
              {isDebugLoading ? "分析中..." : "提示词构建调试"}
            </button>
          </div>
          {error && <div className="error-message">{error}</div>}
        </section>

        <ResultPanel
          result={result}
          copiedLabel={copiedLabel}
          onCopied={handleCopied}
          currentRecord={currentRecord}
          onReoptimize={() => handleOptimize({ sourceRecord: currentRecord })}
          onFeedback={handleFeedback}
          onAnalyze={handleAnalyzePrompt}
          evaluatorMode={evaluatorMode}
          onEvaluatorModeChange={setEvaluatorMode}
          isLoading={isLoading}
          isEvaluationLoading={isEvaluationLoading}
        />
      </div>
    );
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-mark" aria-hidden="true">P</div>
          <div className="brand-copy">
            <p className="eyebrow">PromptClarifier</p>
            <h1>AI 需求澄清与提示词优化助手</h1>
          </div>
        </div>
        <FeatureNav activeView={activeView} onOpenFeature={handleOpenFeature} />
      </header>

      {renderActiveView()}
    </main>
  );
}
