import { useEffect, useRef, useState } from "react";
import { fetchHistoryRecords, persistHistoryRecords } from "./api/history.js";
import { debugPromptMessages, evaluatePrompt, iteratePrompt, optimizePrompt, optimizePromptStream } from "./api/optimize.js";
import DebugPanel from "./components/DebugPanel.jsx";
import FeatureNav from "./components/FeatureNav.jsx";
import HistoryPanel from "./components/HistoryPanel.jsx";
import Icon from "./components/Icon.jsx";
import ModeSelector from "./components/ModeSelector.jsx";
import PlaceholderPanel from "./components/PlaceholderPanel.jsx";
import PromptComparePanel from "./components/PromptComparePanel.jsx";
import PromptInput from "./components/PromptInput.jsx";
import ResultPanel from "./components/ResultPanel.jsx";
import {
  createHistoryRecord,
  loadHistoryRecords,
  mergeHistoryRecords,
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
  const workspaceRef = useRef(null);
  const [rawPrompt, setRawPrompt] = useState("");
  const [mode, setMode] = useState("auto");
  const [result, setResult] = useState(null);
  const [debugResult, setDebugResult] = useState(null);
  const [currentRecord, setCurrentRecord] = useState(null);
  const [sourceRecord, setSourceRecord] = useState(null);
  const [historyRecords, setHistoryRecords] = useState(() => loadHistoryRecords());
  const historyRecordsRef = useRef(historyRecords);
  const [activeView, setActiveView] = useState("workspace");
  const [historyQuery, setHistoryQuery] = useState("");
  const [error, setError] = useState("");
  const [copiedLabel, setCopiedLabel] = useState("");
  const [evaluatorMode, setEvaluatorMode] = useState("rule_embedding_judge");
  const [resultActiveTab, setResultActiveTab] = useState("result");
  const [isLoading, setIsLoading] = useState(false);
  const [isDebugLoading, setIsDebugLoading] = useState(false);
  const [isEvaluationLoading, setIsEvaluationLoading] = useState(false);
  const [isIterationLoading, setIsIterationLoading] = useState(false);
  const [iterationGuidance, setIterationGuidance] = useState(null);
  const [iterationProgress, setIterationProgress] = useState(null);
  const [pendingIterationRequest, setPendingIterationRequest] = useState(null);
  const [isHistoryHydrated, setIsHistoryHydrated] = useState(false);
  const [leftPanePercent, setLeftPanePercent] = useState(42);

  useEffect(() => {
    historyRecordsRef.current = historyRecords;
  }, [historyRecords]);

  useEffect(() => {
    let isCancelled = false;

    async function hydrateHistory() {
      try {
        const persistedRecords = await fetchHistoryRecords();
        if (isCancelled) {
          return;
        }

        const mergedRecords = mergeHistoryRecords(historyRecordsRef.current, persistedRecords);
        setHistoryRecords(mergedRecords);
        saveHistoryRecords(mergedRecords);
      } catch (historyError) {
        console.warn("历史记录持久化读取失败，已使用浏览器缓存。", historyError);
      } finally {
        if (!isCancelled) {
          setIsHistoryHydrated(true);
        }
      }
    }

    hydrateHistory();

    return () => {
      isCancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!isHistoryHydrated) {
      return;
    }

    saveHistoryRecords(historyRecords);
    persistHistoryRecords(historyRecords).catch((historyError) => {
      console.warn("历史记录持久化保存失败，已保留浏览器缓存。", historyError);
    });
  }, [historyRecords, isHistoryHydrated]);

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

    const focusItems = Array.isArray(options.focusItems) ? options.focusItems.filter(Boolean) : [];
    const customFocus = options.customFocus?.trim();
    const focusLines = [...focusItems, customFocus].filter(Boolean);
    const promptForRequest = focusLines.length
      ? `${rawPrompt.trim()}\n\n下一轮优化关注点：\n${focusLines.map((item) => `- ${item}`).join("\n")}`
      : rawPrompt;

    if (!promptForRequest.trim()) {
      setError("请先输入原始需求。");
      return;
    }

    setIsLoading(true);
    try {
      const payload = { raw_prompt: promptForRequest, mode };
      let streamedPrompt = "";
      let streamMeta = {
        mode,
        model: "生成中",
        task_type: "simple_task",
      };
      let streamStarted = false;

      const data = await optimizePromptStream(payload, {
        onMeta: (meta) => {
          streamStarted = true;
          streamMeta = meta;
          setResult(buildStreamingOptimizeResult(streamMeta, streamedPrompt));
          setResultActiveTab("result");
        },
        onToken: (token) => {
          streamStarted = true;
          streamedPrompt += token;
          setResult(buildStreamingOptimizeResult(streamMeta, streamedPrompt));
          setResultActiveTab("result");
        },
      }).catch((streamError) => {
        console.warn("流式优化失败，已回退到完整响应接口。", streamError);
        if (streamStarted) {
          setResult(null);
        }
        return optimizePrompt(payload);
      });
      const newRecord = createHistoryRecord({
        rawPrompt: promptForRequest,
        requestedMode: mode,
        response: data,
        existingRecords: historyRecords,
        sourceRecord: options.sourceRecord || sourceRecord,
      });

      if (promptForRequest !== rawPrompt) {
        setRawPrompt(promptForRequest);
      }
      setResult(data);
      setIterationGuidance(null);
      setIterationProgress(null);
      setPendingIterationRequest(null);
      setResultActiveTab("result");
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

  async function handleAnalyzePrompt(nextEvaluatorMode = evaluatorMode) {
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
        evaluator_mode: nextEvaluatorMode,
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

  function buildIterationRequest(options = {}, guidanceAnswer = null) {
    const focusItems = Array.isArray(options.focusItems) ? options.focusItems.filter(Boolean) : [];
    const customFocus = options.customFocus?.trim();
    const feedbackLines = [...focusItems, customFocus].filter(Boolean);

    return {
      raw_prompt: rawPrompt,
      previous_optimized_prompt: result?.optimized_prompt || "",
      mode: result?.mode || mode,
      task_type: result?.task_type || currentRecord?.taskType || "simple_task",
      version: Number(currentRecord?.version || result?.version || 1),
      user_feedback: feedbackLines.length ? feedbackLines.map((item) => `- ${item}`).join("\n") : "",
      evaluator_mode: evaluatorMode,
      evaluation: result?.evaluation || currentRecord?.evaluation || null,
      previous_quality_gate: result?.quality_gate || currentRecord?.iteration?.qualityGate || null,
      candidate_count: 3,
      guidance_answer: guidanceAnswer,
    };
  }

  function setIterationStep(status, activeStep, logs, candidates = []) {
    setIterationProgress({
      status,
      activeStep,
      logs,
      candidates,
    });
  }

  function applyIterationResponse(data) {
    const updatedResult = { ...data };
    setResult(updatedResult);
    setResultActiveTab("result");
    setIterationGuidance(null);
    setPendingIterationRequest(null);

    const isAccepted = data.quality_gate?.status === "accepted" || data.quality_gate?.status === "accepted_with_warning";
    const previousVersion = Number(currentRecord?.version || data.previous_version || 1);
    const nextVersion = Number(data.version || data.active_version || previousVersion);

    if (isAccepted && nextVersion > previousVersion) {
      const newRecord = createHistoryRecord({
        rawPrompt,
        requestedMode: mode,
        response: data,
        existingRecords: historyRecords,
        sourceRecord: currentRecord || sourceRecord,
      });
      setCurrentRecord(newRecord);
      setSourceRecord(newRecord);
      setHistoryRecords((records) => [newRecord, ...records]);
      return;
    }

    if (currentRecord) {
      const lastIterationRejected = {
        at: new Date().toISOString(),
        reasons: data.quality_gate?.blocking_issues || data.quality_gate?.reasons || [],
        candidateCount: data.candidates?.length || 0,
      };
      const updatedRecords = updateHistoryRecord(historyRecords, currentRecord.id, {
        lastIterationRejected,
        iteration: data.quality_gate ? {
          status: data.status,
          qualityGate: data.quality_gate,
          candidates: data.candidates || [],
          selectedCandidateId: data.selected_candidate_id || null,
        } : currentRecord.iteration,
      });
      setHistoryRecords(updatedRecords);
      setCurrentRecord({ ...currentRecord, lastIterationRejected });
    }
  }

  async function handleIterate(options = {}) {
    setError("");
    setCopiedLabel("");

    if (!result?.optimized_prompt) {
      setError("请先完成一次提示词优化。");
      return;
    }

    const requestPayload = buildIterationRequest(options);
    if (!requestPayload.raw_prompt.trim()) {
      setError("请先输入原始需求。");
      return;
    }

    setIsIterationLoading(true);
    setIterationGuidance(null);
    setPendingIterationRequest(null);
    setIterationStep("preparing", "context", ["构建迭代上下文", "复用已有分析结果和上一版提示词"]);

    try {
      const data = await iteratePrompt(requestPayload);
      if (data.status === "guidance_required") {
        setIterationGuidance(data.guidance);
        setPendingIterationRequest(requestPayload);
        setIterationStep("guidance_required", "guidance", ["已完成上下文检查", "需要用户确认下一轮优化方向"]);
        return;
      }

      setIterationStep(
        data.quality_gate?.status === "rejected" ? "rejected" : "completed",
        "selection",
        ["已生成候选版本", "已完成质量评估", data.selected_candidate_id ? `已选择 ${data.selected_candidate_id}` : "本轮未找到更优版本"],
        data.candidates || [],
      );
      applyIterationResponse(data);
    } catch (requestError) {
      setError(requestError.message);
      setIterationStep("error", "selection", ["迭代优化失败"]);
    } finally {
      setIsIterationLoading(false);
    }
  }

  async function handleSubmitIterationGuidance(answer) {
    if (!pendingIterationRequest) {
      setError("当前没有待继续的迭代请求。");
      return;
    }

    setError("");
    setCopiedLabel("");
    setIsIterationLoading(true);
    setIterationStep("generating", "candidates", ["已提交用户引导", "正在生成多候选版本"]);

    try {
      const data = await iteratePrompt({ ...pendingIterationRequest, guidance_answer: answer });
      setIterationStep(
        data.quality_gate?.status === "rejected" ? "rejected" : "completed",
        "selection",
        ["已生成候选版本", "已完成质量评估", data.selected_candidate_id ? `已选择 ${data.selected_candidate_id}` : "本轮未找到更优版本"],
        data.candidates || [],
      );
      applyIterationResponse(data);
    } catch (requestError) {
      setError(requestError.message);
      setIterationStep("error", "selection", ["迭代优化失败"]);
    } finally {
      setIsIterationLoading(false);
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
    setResultActiveTab(record.evaluation ? "analysis" : "result");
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

  function updateWorkspaceSplit(clientX) {
    const workspace = workspaceRef.current;
    if (!workspace) {
      return;
    }

    const rect = workspace.getBoundingClientRect();
    const minLeft = 360;
    const minRight = 520;
    const minPercent = Math.min(48, (minLeft / rect.width) * 100);
    const maxPercent = Math.max(minPercent, 100 - (minRight / rect.width) * 100);
    const nextPercent = ((clientX - rect.left) / rect.width) * 100;

    setLeftPanePercent(Math.min(maxPercent, Math.max(minPercent, nextPercent)));
  }

  function handleSplitterPointerDown(event) {
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    updateWorkspaceSplit(event.clientX);

    function handlePointerMove(moveEvent) {
      updateWorkspaceSplit(moveEvent.clientX);
    }

    function handlePointerUp() {
      window.removeEventListener("pointermove", handlePointerMove);
      window.removeEventListener("pointerup", handlePointerUp);
      document.body.classList.remove("is-resizing-workspace");
    }

    document.body.classList.add("is-resizing-workspace");
    window.addEventListener("pointermove", handlePointerMove);
    window.addEventListener("pointerup", handlePointerUp, { once: true });
  }

  function handleSplitterKeyDown(event) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
      return;
    }

    event.preventDefault();
    setLeftPanePercent((currentPercent) => {
      const delta = event.key === "ArrowLeft" ? -2 : 2;
      return Math.min(58, Math.max(32, currentPercent + delta));
    });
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

    const isAnalysisCompareMode = resultActiveTab === "analysis" && result?.optimized_prompt;

    return (
      <div
        className={`workspace${isAnalysisCompareMode ? " is-analysis-compare-mode" : ""}`}
        ref={workspaceRef}
        style={{ "--left-pane-percent": `${leftPanePercent}%` }}
      >
        {isAnalysisCompareMode ? (
          <PromptComparePanel rawPrompt={rawPrompt} optimizedPrompt={result.optimized_prompt} model={result.model} />
        ) : (
          <section className="input-panel">
            <PromptInput value={rawPrompt} onChange={setRawPrompt} />
            <div className="settings-panel" aria-label="工作流控制条">
              <div className="control-row">
                <span className="control-label">
                  <Icon name="cpu" size={15} />
                  模型
                </span>
                <select className="model-select" value={result?.model || "DeepSeek V4 Flash"} onChange={() => {}}>
                  <option value={result?.model || "DeepSeek V4 Flash"}>{result?.model || "DeepSeek V4 Flash"}</option>
                </select>
              </div>
              <div className="control-row">
                <span className="control-label" id="mode-selector-label">
                  <Icon name="sliders" size={15} />
                  优化策略
                </span>
                <ModeSelector value={mode} onChange={setMode} />
              </div>
            </div>
            <div className="controls">
              <button type="button" className="primary-button" onClick={() => handleOptimize()} disabled={isLoading}>
                <Icon name="sparkles" size={17} />
                {isLoading ? "优化中..." : "开始优化"}
              </button>
              <button
                type="button"
                className="secondary-button"
                onClick={handleDebugMessages}
                disabled={isDebugLoading || isLoading}
              >
                <Icon name={isDebugLoading ? "play" : "terminal"} size={17} />
                {isDebugLoading ? "分析中..." : "提示词构建调试"}
              </button>
            </div>
            {error && <div className="error-message">{error}</div>}
          </section>
        )}

        <div
          className="workspace-splitter"
          role="separator"
          aria-label="调整输入区和结果区宽度"
          aria-orientation="vertical"
          aria-valuemin={32}
          aria-valuemax={58}
          aria-valuenow={Math.round(leftPanePercent)}
          tabIndex={0}
          onPointerDown={handleSplitterPointerDown}
          onKeyDown={handleSplitterKeyDown}
        />

        <ResultPanel
          result={result}
          copiedLabel={copiedLabel}
          onCopied={handleCopied}
          currentRecord={currentRecord}
          onReoptimize={(nextFocus) => handleOptimize({ sourceRecord: currentRecord, ...nextFocus })}
          onIterate={handleIterate}
          iterationGuidance={iterationGuidance}
          iterationProgress={iterationProgress}
          onSubmitIterationGuidance={handleSubmitIterationGuidance}
          onFeedback={handleFeedback}
          onAnalyze={handleAnalyzePrompt}
          evaluatorMode={evaluatorMode}
          onEvaluatorModeChange={setEvaluatorMode}
          onActiveTabChange={setResultActiveTab}
          isLoading={isLoading}
          isIterationLoading={isIterationLoading}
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

function buildStreamingOptimizeResult(meta, optimizedPrompt) {
  return {
    mode: meta.mode || "basic",
    model: meta.model || "生成中",
    task_type: meta.task_type || "simple_task",
    optimized_prompt: optimizedPrompt,
    clarification: {
      confirmed: [],
      missing: [],
    },
    full_text: optimizedPrompt ? `【优化后提示词】\n${optimizedPrompt}` : "",
    evaluation: null,
  };
}
