import { useEffect, useState } from "react";
import { optimizePrompt } from "./api/optimize.js";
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
  const [currentRecord, setCurrentRecord] = useState(null);
  const [sourceRecord, setSourceRecord] = useState(null);
  const [historyRecords, setHistoryRecords] = useState(() => loadHistoryRecords());
  const [activeView, setActiveView] = useState("workspace");
  const [historyQuery, setHistoryQuery] = useState("");
  const [error, setError] = useState("");
  const [copiedLabel, setCopiedLabel] = useState("");
  const [isLoading, setIsLoading] = useState(false);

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

    if (activeView !== "workspace") {
      return <PlaceholderPanel view={activeView} onBack={() => setActiveView("workspace")} />;
    }

    return (
      <div className="workspace">
        <section className="input-panel">
          <PromptInput value={rawPrompt} onChange={setRawPrompt} />
          <div className="controls">
            <ModeSelector value={mode} onChange={setMode} />
            <button type="button" className="primary-button" onClick={() => handleOptimize()} disabled={isLoading}>
              {isLoading ? "优化中..." : "优化提示词"}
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
          isLoading={isLoading}
        />
      </div>
    );
  }

  return (
    <main className="app-shell">
      <header className="app-header">
        <div>
          <p className="eyebrow">PromptClarifier</p>
          <h1>AI 需求澄清与提示词优化助手</h1>
        </div>
        <FeatureNav activeView={activeView} onOpenFeature={handleOpenFeature} />
      </header>

      {renderActiveView()}
    </main>
  );
}
