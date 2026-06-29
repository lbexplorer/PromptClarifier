from dataclasses import dataclass
import json
import math
import re
from typing import Protocol

from app.schemas.optimize_schema import EvaluationMetric, JudgeResult, PromptEvaluation, SemanticEvaluation
from app.services.llm_client import (
    DEFAULT_OPENAI_BASE_URL,
    LLMClientError,
    _env_float,
    _env_int,
    _env_value,
    _parse_json_content,
    _send_chat_completion_request,
)


EVALUATOR_MODES = {"rule_only", "embedding_only", "rule_embedding", "rule_embedding_judge"}


@dataclass(frozen=True)
class EvaluationContext:
    """Runtime context shared by all prompt evaluators."""

    raw_prompt: str
    optimized_prompt: str
    mode: str
    task_type: str


class PromptEvaluator(Protocol):
    """Common interface for deterministic and model-backed evaluators."""

    name: str

    def evaluate(self, context: EvaluationContext) -> list[EvaluationMetric]:
        """Return quality metrics for the prompt under evaluation."""


class RuleBasedEvaluator:
    """Deterministic prompt evaluator based on lightweight text heuristics."""

    name = "rule_based"

    ACTION_SIGNALS = (
        "请",
        "完成",
        "生成",
        "输出",
        "整理",
        "分析",
        "改写",
        "优化",
        "列出",
        "说明",
        "拆解",
    )
    CONTEXT_SIGNALS = ("背景", "目标", "任务", "对象", "场景", "原始需求", "基于", "以下")
    OUTPUT_SIGNALS = ("输出", "格式", "返回", "给出", "列表", "JSON", "Markdown", "文档", "结果")
    CONSTRAINT_SIGNALS = ("要求", "约束", "不要", "避免", "必须", "保留", "限制", "验收", "标准")
    STRUCTURE_SIGNALS = ("\n", "1.", "2.", "- ", "：", "##", "###")
    VAGUE_TERMS = ("更好", "优化一下", "完善一下", "随便", "大概", "一些", "等等")

    def evaluate(self, context: EvaluationContext) -> list[EvaluationMetric]:
        prompt = context.optimized_prompt.strip()
        return [
            self._clarity_metric(prompt),
            self._completeness_metric(prompt),
            self._structure_metric(prompt),
            self._actionability_metric(prompt),
            self._constraints_metric(prompt),
        ]

    def _clarity_metric(self, prompt: str) -> EvaluationMetric:
        score = 50
        evidence = []
        suggestions = []
        length = len(prompt)

        if any(signal in prompt for signal in self.ACTION_SIGNALS):
            score += 20
            evidence.append("包含明确的任务动作")
        else:
            suggestions.append("补充明确动作，例如生成、分析、整理或输出")

        if 40 <= length <= 1200:
            score += 20
            evidence.append("文本长度处于可理解范围")
        elif length < 40:
            score -= 20
            suggestions.append("当前提示词偏短，建议补充任务背景和输出要求")
        else:
            score -= 10
            suggestions.append("当前提示词较长，建议拆分为目标、要求和输出格式")

        vague_hits = [term for term in self.VAGUE_TERMS if term in prompt]
        if vague_hits:
            score -= min(20, len(vague_hits) * 6)
            suggestions.append("减少模糊表达：" + "、".join(vague_hits))
        else:
            evidence.append("未发现明显模糊表达")

        return _metric("clarity", "清晰度", score, evidence, suggestions)

    def _completeness_metric(self, prompt: str) -> EvaluationMetric:
        checks = [
            ("任务目标", any(signal in prompt for signal in ("目标", "任务", "完成", "请"))),
            ("上下文对象", any(signal in prompt for signal in self.CONTEXT_SIGNALS)),
            ("输出要求", any(signal in prompt for signal in self.OUTPUT_SIGNALS)),
            ("约束条件", any(signal in prompt for signal in self.CONSTRAINT_SIGNALS)),
        ]
        passed = [label for label, ok in checks if ok]
        missing = [label for label, ok in checks if not ok]
        score = 35 + len(passed) * 15
        evidence = [f"已覆盖{label}" for label in passed]
        suggestions = [f"补充{label}" for label in missing]

        return _metric("completeness", "完整性", score, evidence, suggestions)

    def _structure_metric(self, prompt: str) -> EvaluationMetric:
        signal_count = sum(1 for signal in self.STRUCTURE_SIGNALS if signal in prompt)
        line_count = len([line for line in prompt.splitlines() if line.strip()])
        score = 45 + min(35, signal_count * 8)
        evidence = []
        suggestions = []

        if line_count >= 3:
            score += 15
            evidence.append("内容已分段组织")
        else:
            suggestions.append("可按目标、具体要求、输出格式分段")

        if signal_count >= 2:
            evidence.append("包含列表或标题等结构信号")
        else:
            suggestions.append("增加列表、编号或标题以提升可读性")

        return _metric("structure", "结构化程度", score, evidence, suggestions)

    def _actionability_metric(self, prompt: str) -> EvaluationMetric:
        has_action = any(signal in prompt for signal in self.ACTION_SIGNALS)
        has_deliverable = any(signal in prompt for signal in self.OUTPUT_SIGNALS)
        has_acceptance = any(signal in prompt for signal in ("验收", "标准", "检查", "确保", "直接使用", "可执行"))
        score = 40
        evidence = []
        suggestions = []

        if has_action:
            score += 20
            evidence.append("包含可执行动作")
        else:
            suggestions.append("明确模型需要执行的具体动作")

        if has_deliverable:
            score += 20
            evidence.append("包含交付物或结果描述")
        else:
            suggestions.append("说明期望获得的最终结果")

        if has_acceptance:
            score += 15
            evidence.append("包含结果质量或验收线索")
        else:
            suggestions.append("增加验收标准或质量判断规则")

        return _metric("actionability", "可执行性", score, evidence, suggestions)

    def _constraints_metric(self, prompt: str) -> EvaluationMetric:
        constraint_hits = [signal for signal in self.CONSTRAINT_SIGNALS if signal in prompt]
        output_hits = [signal for signal in self.OUTPUT_SIGNALS if signal in prompt]
        score = 35 + min(30, len(constraint_hits) * 8) + min(25, len(output_hits) * 7)
        evidence = []
        suggestions = []

        if constraint_hits:
            evidence.append("包含约束信号：" + "、".join(constraint_hits[:4]))
        else:
            suggestions.append("补充必须遵守或需要避免的约束")

        if output_hits:
            evidence.append("包含输出格式或结果信号：" + "、".join(output_hits[:4]))
        else:
            suggestions.append("明确输出格式、结果类型或呈现方式")

        return _metric("constraints", "约束与输出格式", score, evidence, suggestions)


class LLMJudgeEvaluator:
    """Judge prompt quality using structured evaluator evidence."""

    name = "llm_judge"

    def evaluate(
        self,
        context: EvaluationContext,
        metrics: list[EvaluationMetric],
        semantic_findings: SemanticEvaluation | None,
        rule_score: int | None,
    ) -> JudgeResult:
        fallback = self._fallback_judge(context, metrics, semantic_findings, rule_score)
        provider = _env_value("LLM_PROVIDER", "mock").lower()
        api_key = _env_value("LLM_API_KEY")
        model = _env_value("LLM_JUDGE_MODEL") or _env_value("LLM_MODEL")

        if provider in {"", "mock"} or not api_key or not model:
            return fallback

        try:
            return self._call_llm_judge(context, metrics, semantic_findings, rule_score, model)
        except LLMClientError:
            return fallback

    def _call_llm_judge(
        self,
        context: EvaluationContext,
        metrics: list[EvaluationMetric],
        semantic_findings: SemanticEvaluation | None,
        rule_score: int | None,
        model: str,
    ) -> JudgeResult:
        endpoint = f"{_env_value('LLM_BASE_URL', DEFAULT_OPENAI_BASE_URL).rstrip('/')}/chat/completions"
        body = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "你是 PromptClarifier 的 LLM as Judge。"
                        "只能基于输入的规则证据和语义证据评价优化后提示词。"
                        "输出必须是 JSON，不要输出 markdown。"
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "raw_prompt": context.raw_prompt,
                            "optimized_prompt": context.optimized_prompt,
                            "mode": context.mode,
                            "task_type": context.task_type,
                            "rule_score": rule_score,
                            "rule_metrics": [_dump_model(metric) for metric in metrics],
                            "semantic_findings": _dump_model(semantic_findings) if semantic_findings else None,
                            "required_schema": {
                                "judge_score": "integer 0-100",
                                "confidence": "number 0-1",
                                "verdict": "short Chinese verdict",
                                "explanation": "Chinese explanation",
                                "suggestions": ["Chinese suggestions"],
                                "risk_flags": ["Chinese risk flags"],
                            },
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            "temperature": _env_float("LLM_JUDGE_TEMPERATURE", 0.1),
            "response_format": {"type": "json_object"},
        }
        max_tokens = _env_int("LLM_JUDGE_MAX_TOKENS") or _env_int("LLM_MAX_TOKENS")
        if max_tokens is not None:
            body["max_tokens"] = max_tokens

        completion = _send_chat_completion_request(endpoint, body)
        try:
            content = completion["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMClientError("LLM judge response is missing message content.") from exc

        payload = _parse_json_content(content)
        return _judge_result(
            judge_source="llm",
            judge_score=payload.get("judge_score", 0),
            confidence=payload.get("confidence", 0.5),
            verdict=payload.get("verdict", ""),
            explanation=payload.get("explanation", ""),
            suggestions=payload.get("suggestions", []),
            risk_flags=payload.get("risk_flags", []),
        )

    def _fallback_judge(
        self,
        context: EvaluationContext,
        metrics: list[EvaluationMetric],
        semantic_findings: SemanticEvaluation | None,
        rule_score: int | None,
    ) -> JudgeResult:
        semantic_score = _semantic_score(semantic_findings)
        available_scores = [score for score in (rule_score, semantic_score) if score is not None]
        judge_score = round(sum(available_scores) / len(available_scores)) if available_scores else 0
        suggestions = []
        for metric in metrics:
            suggestions.extend(metric.suggestions[:1])
        risk_flags = list(semantic_findings.risk_reasons if semantic_findings else [])
        if not suggestions:
            suggestions.append("结合规则证据和语义证据继续补充任务边界与输出要求")

        if semantic_findings and not semantic_findings.intent_preserved:
            verdict = "优化后提示词可能偏离原始意图"
        elif semantic_findings and semantic_findings.risk_level == "high":
            verdict = "语义风险较高，建议重新检查优化结果"
        elif judge_score >= 80:
            verdict = "整体质量较好，可直接作为提示词基础"
        elif judge_score >= 60:
            verdict = "整体可用，但仍需补充关键细节"
        else:
            verdict = "提示词质量不足，建议继续完善"

        return _judge_result(
            judge_source="fallback",
            judge_score=judge_score,
            confidence=0.55,
            verdict=verdict,
            explanation=(
                "当前为本地 fallback Judge，基于规则评分、语义相似度、意图保留和风险信号生成综合判断。"
            ),
            suggestions=suggestions[:5],
            risk_flags=risk_flags[:5],
        )


class EmbeddingSemanticEvaluator:
    """Local deterministic semantic evaluator based on lightweight vectors."""

    name = "embedding_semantic"

    TASK_SIGNALS = {
        "engineering_task": ("代码", "接口", "bug", "错误", "函数", "模块", "git", "分支", "commit", "测试", "开发"),
        "document_task": ("文档", "报告", "模板", "doc", "word", "pdf", "正文", "材料", "排版"),
        "structured_task": ("阶段", "步骤", "计划", "规划", "里程碑", "交付物", "验收", "拆解", "评分系统"),
    }
    STOPWORDS = {
        "请",
        "帮我",
        "进行",
        "一个",
        "这个",
        "那个",
        "以及",
        "然后",
        "当前",
        "需要",
        "可以",
        "输出",
        "要求",
    }
    CONSTRAINT_SIGNALS = ("不要", "不能", "禁止", "避免", "保留", "必须", "只", "仅", "不得")
    SEMANTIC_KEYWORDS = (
        "评分系统",
        "规则评估",
        "语义评估",
        "扩展接口",
        "提示词",
        "原始提示词",
        "优化后提示词",
        "质量评估",
        "风险等级",
        "意图保留",
        "任务类型",
        "历史记录",
        "前端",
        "后端",
        "接口",
        "模型",
        "测试",
        "文档",
        "报告",
        "模板",
        "代码",
        "函数",
        "模块",
        "阶段",
        "步骤",
        "计划",
        "交付物",
        "验收标准",
        "LLM",
        "Judge",
        "embedding",
        "Embedding",
    )
    CONCEPT_ALIASES = {
        "规则评估": (("规则", "评估"), ("规则", "评分")),
        "语义评估": (("语义", "评估"), ("embedding", "评估"), ("embedding", "语义")),
        "扩展接口": (("扩展", "接口"), ("预留", "接口")),
        "意图保留": (("意图", "保留"), ("核心", "意图")),
    }

    def evaluate(self, context: EvaluationContext) -> SemanticEvaluation:
        raw_prompt = context.raw_prompt.strip()
        optimized_prompt = context.optimized_prompt.strip()
        similarity = _cosine_similarity(_vectorize(raw_prompt), _vectorize(optimized_prompt))
        raw_signals = self._semantic_signals(raw_prompt)
        optimized_signals = self._semantic_signals(optimized_prompt)
        lost_signals = [signal for signal in raw_signals if signal not in optimized_signals]
        added_signals = [signal for signal in optimized_signals if signal not in raw_signals]
        retention = self._retention_ratio(raw_signals, optimized_signals)
        predicted_task_type = self._predict_task_type(f"{raw_prompt}\n{optimized_prompt}") or context.task_type
        risk_reasons = self._risk_reasons(raw_prompt, optimized_prompt, similarity, retention, lost_signals)
        risk_level = self._risk_level(similarity, retention, risk_reasons)
        intent_preserved = similarity >= 0.45 and retention >= 0.45 and risk_level != "high"

        if intent_preserved and not risk_reasons:
            risk_reasons.append("核心语义信号已保留")

        return SemanticEvaluation(
            similarity_score=round(similarity, 4),
            intent_preserved=intent_preserved,
            predicted_task_type=predicted_task_type,
            risk_level=risk_level,
            risk_reasons=risk_reasons,
            judge_context={
                "raw_signals": raw_signals,
                "optimized_signals": optimized_signals,
                "lost_signals": lost_signals,
                "added_signals": added_signals[:12],
                "similarity_score": round(similarity, 4),
                "intent_signal_retention": round(retention, 4),
                "risk_reasons": risk_reasons,
            },
        )

    def _semantic_signals(self, text: str) -> list[str]:
        signals = []
        for keyword in self.SEMANTIC_KEYWORDS:
            if keyword.lower() in text.lower() and keyword not in signals:
                signals.append(keyword)

        lowered_text = text.lower()
        for concept, aliases in self.CONCEPT_ALIASES.items():
            if concept in signals:
                continue
            if any(all(part.lower() in lowered_text for part in alias) for alias in aliases):
                signals.append(concept)

        for token in re.findall(r"[A-Za-z0-9_#+.-]+", text):
            if token in self.STOPWORDS or len(token) < 2:
                continue
            if token not in signals:
                signals.append(token)

        if signals:
            return signals[:24]

        fallback_tokens = _tokenize(text)
        for token in fallback_tokens:
            if token in self.STOPWORDS or len(token) < 2:
                continue
            if token not in signals:
                signals.append(token)
        return signals[:12]

    def _retention_ratio(self, raw_signals: list[str], optimized_signals: list[str]) -> float:
        if not raw_signals:
            return 1.0

        optimized_set = set(optimized_signals)
        retained = sum(1 for signal in raw_signals if signal in optimized_set)
        return retained / len(raw_signals)

    def _predict_task_type(self, text: str) -> str:
        scores = {
            task_type: sum(1 for signal in signals if signal.lower() in text.lower())
            for task_type, signals in self.TASK_SIGNALS.items()
        }
        task_type, score = max(scores.items(), key=lambda item: item[1])
        return task_type if score > 0 else "simple_task"

    def _risk_reasons(
        self,
        raw_prompt: str,
        optimized_prompt: str,
        similarity: float,
        retention: float,
        lost_signals: list[str],
    ) -> list[str]:
        reasons = []
        if similarity < 0.35:
            reasons.append("原始提示词与优化后提示词语义相似度偏低")
        elif similarity < 0.5:
            reasons.append("原始提示词与优化后提示词语义相似度中等")

        if retention < 0.4:
            reasons.append("原始核心意图信号保留不足")
        elif retention < 0.65:
            reasons.append("部分原始意图信号未在优化后提示词中出现")

        raw_constraints = {signal for signal in self.CONSTRAINT_SIGNALS if signal in raw_prompt}
        optimized_constraints = {signal for signal in self.CONSTRAINT_SIGNALS if signal in optimized_prompt}
        missing_constraints = raw_constraints - optimized_constraints
        if missing_constraints:
            reasons.append("原始约束信号未完整保留：" + "、".join(sorted(missing_constraints)))

        if lost_signals:
            reasons.append("可能丢失语义信号：" + "、".join(lost_signals[:6]))

        return reasons

    def _risk_level(self, similarity: float, retention: float, risk_reasons: list[str]) -> str:
        if similarity < 0.35 or retention < 0.35:
            return "high"
        if similarity < 0.55 or retention < 0.65 or len(risk_reasons) >= 2:
            return "medium"
        return "low"


class ScoreAggregator:
    """Calibrate final score from available evaluator evidence."""

    def aggregate(
        self,
        evaluator_mode: str,
        rule_score: int | None,
        semantic_findings: SemanticEvaluation | None,
        judge_result: JudgeResult | None,
    ) -> tuple[int, str, list[str]]:
        notes = []
        semantic_score = _semantic_score(semantic_findings)

        if judge_result:
            final_score = judge_result.judge_score
            notes.append("最终分数以 LLM Judge 判断为基础，并结合规则与语义风险校准")
        elif evaluator_mode == "rule_only":
            final_score = rule_score or 0
            notes.append("仅使用规则证据生成最终评分")
        elif evaluator_mode == "embedding_only":
            final_score = semantic_score or 0
            notes.append("仅使用语义证据生成最终评分")
        else:
            scores = [score for score in (rule_score, semantic_score) if score is not None]
            final_score = round(sum(scores) / len(scores)) if scores else 0
            notes.append("使用规则证据与语义证据生成最终评分")

        if semantic_findings:
            if not semantic_findings.intent_preserved or semantic_findings.risk_level == "high":
                if final_score > 60:
                    notes.append("语义高风险或意图未保留，最终分数封顶为 60")
                final_score = min(final_score, 60)
            elif semantic_findings.risk_level == "medium":
                if final_score > 78:
                    notes.append("语义风险为 medium，最终分数封顶为 78")
                final_score = min(final_score, 78)

        if rule_score is not None and rule_score < 55 and final_score > 65:
            notes.append("规则证据较弱，最终分数封顶为 65")
            final_score = min(final_score, 65)

        final_score = max(0, min(100, final_score))
        return final_score, _level(final_score), notes


def evaluate_prompt(
    raw_prompt: str,
    optimized_prompt: str,
    mode: str,
    task_type: str,
    evaluator_mode: str = "rule_embedding_judge",
) -> PromptEvaluation:
    """Run prompt evaluators and aggregate a display-ready quality result."""
    normalized_mode = evaluator_mode if evaluator_mode in EVALUATOR_MODES else "rule_embedding_judge"
    context = EvaluationContext(
        raw_prompt=raw_prompt.strip(),
        optimized_prompt=optimized_prompt.strip(),
        mode=mode,
        task_type=task_type,
    )
    run_rule = normalized_mode in {"rule_only", "rule_embedding", "rule_embedding_judge"}
    run_embedding = normalized_mode in {"embedding_only", "rule_embedding", "rule_embedding_judge"}
    run_judge = normalized_mode == "rule_embedding_judge"

    metrics = RuleBasedEvaluator().evaluate(context) if run_rule else []
    semantic_findings = EmbeddingSemanticEvaluator().evaluate(context) if run_embedding else None
    overall_score = _weighted_score(metrics) if metrics else 0
    judge_result = (
        LLMJudgeEvaluator().evaluate(context, metrics, semantic_findings, overall_score if metrics else None)
        if run_judge
        else None
    )
    final_score, final_level, calibration_notes = ScoreAggregator().aggregate(
        evaluator_mode=normalized_mode,
        rule_score=overall_score if metrics else None,
        semantic_findings=semantic_findings,
        judge_result=judge_result,
    )

    return PromptEvaluation(
        evaluator_mode=normalized_mode,
        overall_score=overall_score,
        level=_level(overall_score),
        summary=_summary(final_level),
        evaluators=_active_evaluators(run_rule, run_embedding, run_judge),
        metrics=metrics,
        extension_status={
            RuleBasedEvaluator.name: "active" if run_rule else "skipped",
            LLMJudgeEvaluator.name: judge_result.judge_source if judge_result else "skipped",
            EmbeddingSemanticEvaluator.name: "active_local" if run_embedding else "skipped",
        },
        semantic_findings=semantic_findings,
        judge_result=judge_result,
        final_score=final_score,
        final_level=final_level,
        calibration_notes=calibration_notes,
    )


def _tokenize(text: str) -> list[str]:
    ascii_tokens = re.findall(r"[A-Za-z0-9_#+.-]+", text.lower())
    chinese_chunks = re.findall(r"[\u4e00-\u9fff]+", text)
    chinese_tokens = []
    for chunk in chinese_chunks:
        chinese_tokens.extend(_char_ngrams(chunk, 2))
        if len(chunk) >= 3:
            chinese_tokens.extend(_char_ngrams(chunk, 3))

    return ascii_tokens + chinese_tokens


def _char_ngrams(text: str, size: int) -> list[str]:
    if len(text) <= size:
        return [text]
    return [text[index : index + size] for index in range(0, len(text) - size + 1)]


def _vectorize(text: str) -> dict[str, float]:
    vector: dict[str, float] = {}
    for token in _tokenize(text):
        vector[token] = vector.get(token, 0.0) + 1.0
    return vector


def _cosine_similarity(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0

    common = set(left) & set(right)
    numerator = sum(left[token] * right[token] for token in common)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)


def _dump_model(value):
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value.dict()


def _judge_result(
    judge_source: str,
    judge_score,
    confidence,
    verdict,
    explanation,
    suggestions,
    risk_flags,
) -> JudgeResult:
    return JudgeResult(
        judge_source=judge_source,
        judge_score=max(0, min(100, round(float(judge_score or 0)))),
        confidence=max(0.0, min(1.0, float(confidence or 0))),
        verdict=str(verdict or "暂无综合判断"),
        explanation=str(explanation or "暂无详细解释"),
        suggestions=[str(item) for item in suggestions if str(item).strip()] if isinstance(suggestions, list) else [],
        risk_flags=[str(item) for item in risk_flags if str(item).strip()] if isinstance(risk_flags, list) else [],
    )


def _semantic_score(semantic_findings: SemanticEvaluation | None) -> int | None:
    if semantic_findings is None:
        return None

    score = round(semantic_findings.similarity_score * 100)
    if semantic_findings.intent_preserved:
        score += 10
    else:
        score -= 20

    if semantic_findings.risk_level == "medium":
        score -= 8
    elif semantic_findings.risk_level == "high":
        score -= 25

    return max(0, min(100, score))


def _active_evaluators(run_rule: bool, run_embedding: bool, run_judge: bool) -> list[str]:
    evaluators = []
    if run_rule:
        evaluators.append(RuleBasedEvaluator.name)
    if run_embedding:
        evaluators.append(EmbeddingSemanticEvaluator.name)
    if run_judge:
        evaluators.append(LLMJudgeEvaluator.name)
    return evaluators


def _metric(key: str, label: str, score: int, evidence: list[str], suggestions: list[str]) -> EvaluationMetric:
    bounded_score = max(0, min(100, score))
    return EvaluationMetric(
        key=key,
        label=label,
        score=bounded_score,
        level=_level(bounded_score),
        evidence=evidence or ["暂无明显优势信号"],
        suggestions=suggestions or ["当前维度暂无明显改进建议"],
    )


def _weighted_score(metrics: list[EvaluationMetric]) -> int:
    if not metrics:
        return 0

    weights = {
        "clarity": 0.24,
        "completeness": 0.22,
        "structure": 0.18,
        "actionability": 0.2,
        "constraints": 0.16,
    }
    weighted_total = sum(metric.score * weights.get(metric.key, 0.2) for metric in metrics)
    return round(weighted_total)


def _level(score: int) -> str:
    if score >= 85:
        return "excellent"
    if score >= 70:
        return "good"
    if score >= 55:
        return "fair"
    return "weak"


def _summary(level: str) -> str:
    summaries = {
        "excellent": "提示词目标清晰、结构完整，具备较好的直接执行条件。",
        "good": "提示词整体可用，关键目标和输出要求较明确，仍可继续补充细节。",
        "fair": "提示词具备基础可用性，但在结构、约束或输出格式上仍需完善。",
        "weak": "提示词信息不足，建议先补充任务目标、约束和期望输出。",
    }
    return summaries[level]
