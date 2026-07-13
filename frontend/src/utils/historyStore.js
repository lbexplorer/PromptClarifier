export const HISTORY_STORAGE_KEY = "prompt-clarifier-history-v1";

function createId(now = new Date().toISOString()) {
  if (globalThis.crypto?.randomUUID) {
    return globalThis.crypto.randomUUID();
  }

  return `history-${now}-${Math.random().toString(36).slice(2, 10)}`;
}

export function getNextVersion(records, sourceRecord) {
  const sourceId = sourceRecord?.sourceId || sourceRecord?.id || null;
  if (!sourceId) {
    return 1;
  }

  const maxVersion = records
    .filter((record) => record.sourceId === sourceId)
    .reduce((max, record) => Math.max(max, Number(record.version) || 0), 0);

  return maxVersion + 1;
}

export function createHistoryRecord({ rawPrompt, requestedMode, response, existingRecords, sourceRecord, now }) {
  const createdAt = now || new Date().toISOString();
  const id = createId(createdAt);
  const sourceId = sourceRecord?.sourceId || sourceRecord?.id || id;
  const version = sourceRecord ? getNextVersion(existingRecords, sourceRecord) : 1;
  const clarification = response?.clarification || { confirmed: [], missing: [] };

  return {
    id,
    sourceId,
    version,
    rawPrompt: rawPrompt.trim(),
    optimizedPrompt: response?.optimized_prompt || "",
    fullText: response?.full_text || "",
    clarification: {
      confirmed: Array.isArray(clarification.confirmed) ? clarification.confirmed : [],
      missing: Array.isArray(clarification.missing) ? clarification.missing : [],
    },
    evaluation: response?.evaluation || null,
    requestedMode,
    resolvedMode: response?.mode || requestedMode,
    taskType: response?.task_type || "",
    model: response?.model || "Mock",
    iteration: response?.quality_gate
      ? {
          status: response?.status || "completed",
          activeVersion: response?.active_version || response?.version || version,
          candidateVersion: response?.candidate_version || version,
          selectedCandidateId: response?.selected_candidate_id || null,
          qualityGate: response?.quality_gate,
          candidates: response?.candidates || [],
          guidance: response?.guidance || null,
        }
      : null,
    createdAt,
    copied: false,
    feedback: "none",
  };
}

export function recordToResult(record) {
  if (!record) {
    return null;
  }

  return {
    mode: record.resolvedMode,
    model: record.model,
    task_type: record.taskType,
    optimized_prompt: record.optimizedPrompt,
    clarification: record.clarification,
    full_text: record.fullText,
    evaluation: record.evaluation || null,
    status: record.iteration?.status || "completed",
    active_version: record.iteration?.activeVersion || record.version,
    candidate_version: record.iteration?.candidateVersion || record.version,
    selected_candidate_id: record.iteration?.selectedCandidateId || null,
    quality_gate: record.iteration?.qualityGate || null,
    candidates: record.iteration?.candidates || [],
    guidance: record.iteration?.guidance || null,
  };
}

export function updateHistoryRecord(records, id, updates) {
  return records.map((record) => (record.id === id ? { ...record, ...updates } : record));
}

export function filterHistoryRecords(records, query) {
  const normalizedQuery = query.trim().toLowerCase();
  if (!normalizedQuery) {
    return records;
  }

  return records.filter((record) =>
    [
      record.rawPrompt,
      record.optimizedPrompt,
      record.model,
      record.requestedMode,
      record.resolvedMode,
      record.taskType,
      record.evaluation?.evaluator_mode,
      record.evaluation?.summary,
      record.evaluation?.final_score,
      record.evaluation?.final_level,
      ...(record.evaluation?.calibration_notes || []),
      record.evaluation?.judge_result?.judge_source,
      record.evaluation?.judge_result?.verdict,
      record.evaluation?.judge_result?.explanation,
      ...(record.evaluation?.judge_result?.suggestions || []),
      ...(record.evaluation?.judge_result?.risk_flags || []),
      ...(record.evaluation?.metrics || []).flatMap((metric) => [
        metric.label,
        ...(metric.evidence || []),
        ...(metric.suggestions || []),
      ]),
      record.evaluation?.semantic_findings?.predicted_task_type,
      record.evaluation?.semantic_findings?.risk_level,
      ...(record.evaluation?.semantic_findings?.risk_reasons || []),
      ...(record.evaluation?.semantic_findings?.judge_context?.raw_signals || []),
      ...(record.evaluation?.semantic_findings?.judge_context?.optimized_signals || []),
    ]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(normalizedQuery)),
  );
}

export function loadHistoryRecords(storage = globalThis.localStorage) {
  if (!storage) {
    return [];
  }

  try {
    const rawValue = storage.getItem(HISTORY_STORAGE_KEY);
    const parsed = rawValue ? JSON.parse(rawValue) : [];
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveHistoryRecords(records, storage = globalThis.localStorage) {
  if (!storage) {
    return;
  }

  storage.setItem(HISTORY_STORAGE_KEY, JSON.stringify(records));
}

export function sortHistoryRecords(records) {
  return [...records].sort((left, right) => new Date(right.createdAt).getTime() - new Date(left.createdAt).getTime());
}

export function mergeHistoryRecords(localRecords = [], persistedRecords = []) {
  const recordsById = new Map();

  [...persistedRecords, ...localRecords].forEach((record) => {
    if (record?.id) {
      recordsById.set(record.id, record);
    }
  });

  return sortHistoryRecords([...recordsById.values()]);
}

export function groupHistoryRecords(records) {
  const groupsByKey = new Map();

  records.forEach((record) => {
    const groupKey = record.sourceId || record.rawPrompt;
    const existingGroup = groupsByKey.get(groupKey);
    const versions = existingGroup ? [...existingGroup.versions, record] : [record];
    const sortedVersions = versions.sort((left, right) => {
      const versionDelta = Number(right.version) - Number(left.version);
      if (versionDelta !== 0) {
        return versionDelta;
      }

      return new Date(right.createdAt).getTime() - new Date(left.createdAt).getTime();
    });
    const latestRecord = sortedVersions[0];

    groupsByKey.set(groupKey, {
      id: groupKey,
      rawPrompt: latestRecord.rawPrompt,
      createdAt: sortedVersions[sortedVersions.length - 1]?.createdAt || latestRecord.createdAt,
      updatedAt: latestRecord.createdAt,
      latestRecord,
      latestVersion: Number(latestRecord.version) || 1,
      versions: sortedVersions,
    });
  });

  return [...groupsByKey.values()].sort(
    (left, right) => new Date(right.updatedAt).getTime() - new Date(left.updatedAt).getTime(),
  );
}
