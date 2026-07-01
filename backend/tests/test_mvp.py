import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.api.optimize import debug_messages, evaluate, optimize
from app.graphs.optimization_graph import run_optimization_graph
from app.schemas.optimize_schema import Clarification, EvaluationRequest, OptimizeRequest, OptimizeResponse
from app.services.llm_client import (
    LLMClientError,
    build_messages,
    build_prompt_result,
    generate_llm_result,
    generate_mock_result,
)
from app.services.history_store import load_history_records, save_history_records
from app.services.mode_detector import ManualModeDetector
from app.services.prompt_templates import load_prompt_template, load_user_runtime_prompt
from app.services.prompt_evaluation import (
    EmbeddingSemanticEvaluator,
    EvaluationContext,
    LLMJudgeEvaluator,
    RuleBasedEvaluator,
    evaluate_prompt,
)
from app.services.prompt_optimizer import optimize_prompt
from app.services.task_classifier import classify_task


class PromptClarifierMvpTest(unittest.TestCase):
    def setUp(self):
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ.pop("ENABLE_PRO_MODEL_ROUTING", None)

    def test_document_prompt_is_classified_as_document_task(self):
        raw_prompt = "根据上传的模板，把报告内容填进去，生成 doc 文件，保持格式"

        self.assertEqual(classify_task(raw_prompt), "document_task")

    def test_default_mode_returns_mock_response_shape(self):
        request = OptimizeRequest(raw_prompt="帮我优化这个报告内容，让它更通顺")

        response = optimize_prompt(request)

        self.assertEqual(response.mode, "basic")
        self.assertEqual(response.model, "Mock")
        self.assertEqual(response.task_type, "simple_task")
        self.assertTrue(response.optimized_prompt)
        self.assertTrue(response.clarification.confirmed)
        self.assertIn("【优化后提示词】", response.full_text)
        self.assertIn("【需求澄清】", response.full_text)
        self.assertIsNone(response.evaluation)

    def test_optimization_graph_returns_existing_optimize_response_shape(self):
        request = OptimizeRequest(raw_prompt="请拆成阶段、步骤、交付物和验收标准", mode="auto")

        response = run_optimization_graph(request)

        self.assertIsInstance(response, OptimizeResponse)
        self.assertEqual(response.mode, "planning")
        self.assertEqual(response.task_type, "structured_task")
        self.assertEqual(response.model, "Mock")
        self.assertTrue(response.optimized_prompt)
        self.assertIn("【优化后提示词】", response.full_text)
        self.assertIsNone(response.evaluation)

    def test_history_store_persists_records_to_json_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            history_file = Path(temp_dir) / "history.json"
            records = [
                {
                    "id": "record-1",
                    "rawPrompt": "帮我优化需求",
                    "optimizedPrompt": "请清晰整理需求。",
                    "createdAt": "2026-06-26T10:00:00.000Z",
                }
            ]

            saved_records = save_history_records(records, history_file)
            loaded_records = load_history_records(history_file)

        self.assertEqual(saved_records, records)
        self.assertEqual(loaded_records, records)

    def test_professional_mode_keeps_prompt_mode_and_detects_task_type(self):
        request = OptimizeRequest(raw_prompt="帮我写一段说明", mode="professional")

        response = optimize_prompt(request)

        self.assertEqual(response.task_type, "simple_task")
        self.assertTrue(response.optimized_prompt)

    def test_llm_client_uses_mock_when_provider_is_mock(self):
        optimized_prompt, clarification = generate_llm_result(
            raw_prompt="帮我优化需求",
            mode="auto",
            task_type="simple_task",
        )

        mock_prompt, _ = generate_mock_result("帮我优化需求", "auto", "simple_task")
        self.assertEqual(optimized_prompt, mock_prompt)
        self.assertTrue(clarification.confirmed)

    def test_llm_client_parses_openai_compatible_json_response(self):
        payload = {
            "optimized_prompt": "请清晰说明任务目标，并列出输出格式。",
            "clarification": {
                "confirmed": ["任务目标"],
                "missing": ["输出长度"],
            },
        }

        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1",
                "LLM_MODEL": "test-model",
            },
            clear=False,
        ):
            with patch("app.services.llm_client._post_chat_completion") as post_chat:
                post_chat.return_value = payload

                optimized_prompt, clarification = generate_llm_result(
                    raw_prompt="帮我优化需求",
                    mode="auto",
                    task_type="simple_task",
                )

        self.assertEqual(optimized_prompt, payload["optimized_prompt"])
        self.assertEqual(clarification.confirmed, ["任务目标"])
        self.assertEqual(clarification.missing, ["输出长度"])

    def test_configured_llm_error_is_not_silently_mocked(self):
        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1",
                "LLM_MODEL": "test-model",
            },
            clear=False,
        ):
            with patch("app.services.llm_client._post_chat_completion") as post_chat:
                post_chat.side_effect = LLMClientError("request failed")

                with self.assertRaises(LLMClientError):
                    generate_llm_result(
                        raw_prompt="帮我优化需求",
                        mode="auto",
                        task_type="simple_task",
                    )

    def test_llm_client_routes_professional_tasks_to_pro_model_when_enabled(self):
        payload = {
            "optimized_prompt": "结构化任务提示词",
            "clarification": {
                "confirmed": ["任务类型"],
                "missing": ["验收标准"],
            },
        }

        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1",
                "LLM_MODEL": "default-model",
                "LLM_PRO_MODEL": "pro-model",
                "ENABLE_PRO_MODEL_ROUTING": "true",
                "PRO_MODEL_TASK_TYPES": "structured_task,engineering_task",
            },
            clear=False,
        ):
            with patch("app.services.llm_client._send_chat_completion_request") as send_request:
                send_request.return_value = {
                    "choices": [{"message": {"content": __import__("json").dumps(payload, ensure_ascii=False)}}]
                }

                generate_llm_result(
                    raw_prompt="帮我优化需求",
                    mode="professional",
                    task_type="structured_task",
                )

        request_body = send_request.call_args.args[1]
        self.assertEqual(request_body["model"], "pro-model")

    def test_optimize_response_exposes_selected_pro_model(self):
        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_MODEL": "default-model",
                "LLM_PRO_MODEL": "pro-model",
                "ENABLE_PRO_MODEL_ROUTING": "true",
                "PRO_MODEL_TASK_TYPES": "structured_task",
            },
            clear=False,
        ):
            with patch("app.graphs.optimization_graph.generate_llm_result") as generate_result:
                generate_result.return_value = (
                    "优化结果",
                    Clarification(confirmed=["目标"], missing=["细节"]),
                )

                response = optimize_prompt(
                    OptimizeRequest(raw_prompt="请拆成阶段、步骤、交付物和验收标准", mode="auto")
                )

        self.assertEqual(response.mode, "planning")
        self.assertEqual(response.model, "pro-model")

    def test_api_returns_bad_gateway_when_configured_llm_fails(self):
        request = OptimizeRequest(raw_prompt="帮我优化需求")

        with patch("app.api.optimize.optimize_prompt") as optimize_prompt_mock:
            optimize_prompt_mock.side_effect = LLMClientError("request failed")

            with self.assertRaises(HTTPException) as error_context:
                optimize(request)

        self.assertEqual(error_context.exception.status_code, 502)
        self.assertIn("LLM request failed", error_context.exception.detail)

    def test_rule_based_evaluator_scores_structured_prompt_higher_than_short_prompt(self):
        structured = evaluate_prompt(
            raw_prompt="帮我写说明",
            optimized_prompt=(
                "任务目标：请基于以下产品功能生成一份清晰说明。\n"
                "具体要求：1. 保留核心信息；2. 避免夸大；3. 确保表达准确。\n"
                "输出格式：请用 Markdown 列表输出，并包含验收标准。"
            ),
            mode="professional",
            task_type="simple_task",
            evaluator_mode="rule_only",
        )
        short = evaluate_prompt(
            raw_prompt="优化一下",
            optimized_prompt="帮我优化一下。",
            mode="basic",
            task_type="simple_task",
            evaluator_mode="rule_only",
        )

        self.assertGreater(structured.overall_score, short.overall_score)
        self.assertEqual(structured.evaluators, ["rule_based"])
        self.assertEqual(structured.extension_status["llm_judge"], "skipped")
        self.assertEqual(structured.extension_status["embedding_semantic"], "skipped")
        self.assertEqual(
            [metric.key for metric in structured.metrics],
            ["clarity", "completeness", "structure", "actionability", "constraints"],
        )

    def test_rule_based_evaluator_reports_missing_output_and_constraints(self):
        context = EvaluationContext(
            raw_prompt="写一下",
            optimized_prompt="请写一段介绍。",
            mode="basic",
            task_type="simple_task",
        )

        metrics = {metric.key: metric for metric in RuleBasedEvaluator().evaluate(context)}

        self.assertIn("补充输出要求", metrics["completeness"].suggestions)
        self.assertIn("补充约束条件", metrics["completeness"].suggestions)
        self.assertTrue(metrics["constraints"].suggestions)

    def test_embedding_semantic_evaluator_reports_similarity_and_preserved_intent(self):
        context = EvaluationContext(
            raw_prompt="请帮我开发评分系统，先实现规则评估，并预留 LLM Judge 和 embedding 扩展接口。",
            optimized_prompt=(
                "请开发评分系统的评估模块，先实现基于规则的评分，并为 LLM Judge 与 embedding "
                "语义评估保留扩展接口。"
            ),
            mode="basic",
            task_type="engineering_task",
        )

        findings = EmbeddingSemanticEvaluator().evaluate(context)

        self.assertGreaterEqual(findings.similarity_score, 0.45)
        self.assertTrue(findings.intent_preserved)
        self.assertEqual(findings.predicted_task_type, "engineering_task")
        self.assertIn(findings.risk_level, {"low", "medium"})
        self.assertIn("raw_signals", findings.judge_context)

    def test_embedding_semantic_evaluator_flags_intent_drift(self):
        context = EvaluationContext(
            raw_prompt="请根据 Word 模板整理报告，保持原有格式。",
            optimized_prompt="请写一首关于夏天旅行的短诗，并使用轻松语气。",
            mode="basic",
            task_type="document_task",
        )

        findings = EmbeddingSemanticEvaluator().evaluate(context)

        self.assertFalse(findings.intent_preserved)
        self.assertEqual(findings.risk_level, "high")
        self.assertTrue(findings.risk_reasons)
        self.assertTrue(findings.judge_context["lost_signals"])

    def test_embedding_semantic_evaluator_predicts_structured_task(self):
        context = EvaluationContext(
            raw_prompt="请拆成阶段、步骤、交付物和验收标准",
            optimized_prompt="请输出阶段计划，每个阶段包含关键步骤、交付物和验收标准。",
            mode="planning",
            task_type="simple_task",
        )

        findings = EmbeddingSemanticEvaluator().evaluate(context)

        self.assertEqual(findings.predicted_task_type, "structured_task")

    def test_llm_judge_evaluator_uses_fallback_without_model_config(self):
        context = EvaluationContext(
            raw_prompt="帮我优化需求",
            optimized_prompt="请将需求整理清楚并输出结果。",
            mode="basic",
            task_type="simple_task",
        )
        metrics = RuleBasedEvaluator().evaluate(context)

        result = LLMJudgeEvaluator().evaluate(context, metrics, None, 70)

        self.assertEqual(result.judge_source, "fallback")
        self.assertGreaterEqual(result.judge_score, 0)

    def test_optimize_api_response_does_not_evaluate_by_default(self):
        response = optimize(OptimizeRequest(raw_prompt="帮我优化需求"))

        self.assertIsNone(response.evaluation)
        self.assertIn("【优化后提示词】", response.full_text)
        self.assertNotIn("质量评估", response.full_text)

    def test_evaluate_endpoint_returns_rule_based_analysis(self):
        response = evaluate(
            EvaluationRequest(
                raw_prompt="帮我优化需求",
                optimized_prompt="请将需求整理为清晰、可执行的任务，并输出 Markdown 列表。",
                mode="basic",
                task_type="simple_task",
            )
        )

        self.assertEqual(response.evaluator_mode, "rule_embedding_judge")
        self.assertIn("rule_based", response.evaluators)
        self.assertIn("embedding_semantic", response.evaluators)
        self.assertIn("llm_judge", response.evaluators)
        self.assertGreater(response.overall_score, 0)
        self.assertEqual(response.extension_status["llm_judge"], "fallback")
        self.assertEqual(response.extension_status["embedding_semantic"], "active_local")
        self.assertIsNotNone(response.semantic_findings)
        self.assertIsNotNone(response.judge_result)
        self.assertIsNotNone(response.final_score)
        self.assertIn("similarity_score", response.semantic_findings.judge_context)

    def test_evaluate_rule_only_skips_embedding_and_judge(self):
        response = evaluate(
            EvaluationRequest(
                raw_prompt="帮我优化需求",
                optimized_prompt="请将需求整理为清晰、可执行的任务，并输出 Markdown 列表。",
                mode="basic",
                task_type="simple_task",
                evaluator_mode="rule_only",
            )
        )

        self.assertEqual(response.evaluator_mode, "rule_only")
        self.assertTrue(response.metrics)
        self.assertIsNone(response.semantic_findings)
        self.assertIsNone(response.judge_result)
        self.assertEqual(response.extension_status["rule_based"], "active")
        self.assertEqual(response.extension_status["embedding_semantic"], "skipped")

    def test_evaluate_embedding_only_skips_rule_and_judge(self):
        response = evaluate(
            EvaluationRequest(
                raw_prompt="请根据 Word 模板整理报告，保持原有格式。",
                optimized_prompt="请整理 Word 报告并保持模板格式。",
                mode="basic",
                task_type="document_task",
                evaluator_mode="embedding_only",
            )
        )

        self.assertEqual(response.evaluator_mode, "embedding_only")
        self.assertEqual(response.metrics, [])
        self.assertEqual(response.overall_score, 0)
        self.assertIsNotNone(response.semantic_findings)
        self.assertIsNone(response.judge_result)
        self.assertEqual(response.extension_status["rule_based"], "skipped")

    def test_evaluate_rule_embedding_skips_judge(self):
        response = evaluate(
            EvaluationRequest(
                raw_prompt="请拆成阶段、步骤、交付物和验收标准",
                optimized_prompt="请输出阶段计划，每个阶段包含关键步骤、交付物和验收标准。",
                mode="planning",
                task_type="structured_task",
                evaluator_mode="rule_embedding",
            )
        )

        self.assertEqual(response.evaluator_mode, "rule_embedding")
        self.assertTrue(response.metrics)
        self.assertIsNotNone(response.semantic_findings)
        self.assertIsNone(response.judge_result)
        self.assertEqual(response.extension_status["llm_judge"], "skipped")

    def test_score_aggregator_caps_high_semantic_risk(self):
        response = evaluate(
            EvaluationRequest(
                raw_prompt="请根据 Word 模板整理报告，保持原有格式。",
                optimized_prompt="请写一首关于夏天旅行的短诗，并使用轻松语气。",
                mode="basic",
                task_type="document_task",
                evaluator_mode="rule_embedding_judge",
            )
        )

        self.assertEqual(response.semantic_findings.risk_level, "high")
        self.assertLessEqual(response.final_score, 60)
        self.assertTrue(response.calibration_notes)

    def test_invalid_numeric_llm_config_raises_client_error(self):
        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1",
                "LLM_MODEL": "test-model",
                "LLM_MAX_TOKENS": "not-a-number",
            },
            clear=False,
        ):
            with self.assertRaises(LLMClientError) as error_context:
                generate_llm_result(
                    raw_prompt="帮我优化需求",
                    mode="auto",
                    task_type="simple_task",
                )

        self.assertIn("LLM_MAX_TOKENS", str(error_context.exception))

    def test_manual_mode_detector_maps_legacy_codex_to_professional_without_enhancer_task(self):
        resolved = ManualModeDetector().detect("帮我修复接口报错", "codex")

        self.assertEqual(resolved.mode, "professional")
        self.assertEqual(resolved.task_type, "simple_task")

    def test_manual_mode_detector_maps_legacy_document_to_professional_without_enhancer_task(self):
        resolved = ManualModeDetector().detect("根据模板处理 Word 文档", "document")

        self.assertEqual(resolved.mode, "professional")
        self.assertEqual(resolved.task_type, "simple_task")

    def test_manual_mode_detector_auto_maps_document_task_to_professional_mode(self):
        resolved = ManualModeDetector().detect("根据模板处理 Word 文档", "auto")

        self.assertEqual(resolved.mode, "professional")
        self.assertEqual(resolved.task_type, "document_task")

    def test_manual_mode_detector_auto_maps_plain_task_to_basic_mode(self):
        resolved = ManualModeDetector().detect("帮我优化一段介绍，让它更清楚", "auto")

        self.assertEqual(resolved.mode, "basic")
        self.assertEqual(resolved.task_type, "simple_task")

    def test_manual_mode_detector_auto_maps_planning_signal_to_planning_mode(self):
        resolved = ManualModeDetector().detect("请拆成阶段、步骤、交付物和验收标准", "auto")

        self.assertEqual(resolved.mode, "planning")
        self.assertEqual(resolved.task_type, "structured_task")

    def test_manual_mode_detector_maps_new_optimization_modes(self):
        detector = ManualModeDetector()

        self.assertEqual(detector.detect("日常优化", "basic").mode, "basic")
        self.assertEqual(detector.detect("专业需求", "professional").mode, "professional")
        self.assertEqual(detector.detect("复杂任务", "planning").mode, "planning")

    def test_manual_mode_detector_selected_modes_do_not_classify_raw_prompt(self):
        detector = ManualModeDetector()

        professional = detector.detect("给代码函数和模块补充必要注释", "professional")
        planning = detector.detect("根据 Word 模板整理文档并保持格式", "planning")

        self.assertEqual(professional.mode, "professional")
        self.assertEqual(professional.task_type, "simple_task")
        self.assertEqual(planning.mode, "planning")
        self.assertEqual(planning.task_type, "simple_task")

    def test_auto_basic_and_legacy_concise_modes_use_basic_template(self):
        auto_template = load_prompt_template("auto")
        basic_template = load_prompt_template("basic")
        concise_template = load_prompt_template("concise")

        self.assertEqual(auto_template.name, "modes/basic/system.md")
        self.assertEqual(basic_template.name, "modes/basic/system.md")
        self.assertEqual(concise_template.name, "modes/basic/system.md")
        self.assertEqual(auto_template.content, concise_template.content)

    def test_professional_structured_and_planning_modes_use_dedicated_templates(self):
        professional_template = load_prompt_template("professional")
        structured_template = load_prompt_template("structured")
        planning_template = load_prompt_template("planning")

        self.assertEqual(professional_template.name, "modes/professional/system.md")
        self.assertEqual(structured_template.name, "modes/professional/system.md")
        self.assertEqual(planning_template.name, "modes/planning/system.md")

    def test_unlisted_modes_do_not_use_legacy_mode_templates(self):
        codex_template = load_prompt_template("codex")
        document_template = load_prompt_template("document")

        self.assertEqual(codex_template.name, "modes/professional/system.md")
        self.assertEqual(document_template.name, "modes/professional/system.md")

    def test_missing_template_logs_warning_and_error_before_fallback(self):
        with self.assertLogs("app.services.prompt_templates", level="WARNING") as logs:
            template = load_prompt_template("missing")

        messages = "\n".join(logs.output)
        self.assertEqual(template.name, "modes/basic/system.md")
        self.assertIn("Warning: Template missing_mode.md not found, falling back to modes/basic/system.md", messages)
        self.assertIn("Error: Template missing_mode.md is missing, using fallback modes/basic/system.md", messages)

    def test_build_messages_returns_system_and_user_roles(self):
        messages = build_messages("帮我优化需求", "basic", "simple_task")

        self.assertEqual([message["role"] for message in messages], ["system", "user"])
        self.assertEqual(len(messages), 2)

    def test_build_prompt_result_exposes_sections_templates_and_messages(self):
        result = build_prompt_result(
            raw_prompt="帮我优化需求",
            requested_mode="auto",
            resolved_mode="basic",
            task_type="simple_task",
            model="Mock",
        )

        self.assertEqual(result.raw_prompt, "帮我优化需求")
        self.assertEqual(result.requested_mode, "auto")
        self.assertEqual(result.resolved_mode, "basic")
        self.assertEqual(result.task_type, "simple_task")
        self.assertEqual(result.model, "Mock")
        self.assertIn("global_system", result.selected_templates)
        self.assertIn("mode_system", result.selected_templates)
        self.assertIn("user_runtime", result.selected_templates)
        self.assertEqual([message["role"] for message in result.messages], ["system", "user"])
        self.assertEqual(build_messages("帮我优化需求", "basic", "simple_task"), result.messages)
        self.assertGreaterEqual(len(result.sections), 5)
        first_section = result.sections[0]
        self.assertEqual(first_section.name, "Global System Prompt")
        self.assertEqual(first_section.role, "system")
        self.assertEqual(first_section.source, "system_prompt.md")
        self.assertEqual(first_section.chars, len(first_section.content))
        self.assertTrue(first_section.preview)
        self.assertIn("simple_task 不触发复杂任务模型路由", result.warnings)

    def test_debug_messages_endpoint_returns_prompt_build_without_calling_llm(self):
        request = OptimizeRequest(raw_prompt="请拆成阶段、步骤、交付物和验收标准", mode="auto")

        with patch("app.api.optimize.optimize_prompt") as optimize_prompt_mock:
            response = debug_messages(request)

        optimize_prompt_mock.assert_not_called()
        self.assertEqual(response.raw_prompt, request.raw_prompt)
        self.assertEqual(response.requested_mode, "auto")
        self.assertEqual(response.resolved_mode, "planning")
        self.assertEqual(response.task_type, "structured_task")
        self.assertEqual([message["role"] for message in response.messages], ["system", "user"])
        self.assertTrue(response.sections)
        self.assertIn("auto 已解析为 planning", " ".join(response.warnings))

    def test_debug_messages_warnings_cover_alias_manual_and_suspicious_inputs(self):
        alias_response = debug_messages(OptimizeRequest(raw_prompt="帮我优化需求", mode="codex"))
        manual_response = debug_messages(OptimizeRequest(raw_prompt="给代码函数补充注释", mode="professional"))
        document_response = debug_messages(OptimizeRequest(raw_prompt="帮我优化这个报告内容，让它更正式", mode="basic"))
        git_response = debug_messages(OptimizeRequest(raw_prompt="请说明 merge 到 main 分支的提交策略", mode="basic"))

        self.assertIn("alias codex 已解析为 professional", " ".join(alias_response.warnings))
        self.assertIn("手动 mode 不会重新根据原始输入选择 mode", " ".join(manual_response.warnings))
        self.assertIn("疑似报告/文档内容但未提供具体正文", " ".join(document_response.warnings))
        self.assertIn("疑似 git/提交/分支任务但未识别为 engineering_task", " ".join(git_response.warnings))

    def test_build_messages_loads_system_prompt(self):
        messages = build_messages("帮我优化需求", "basic", "simple_task")

        self.assertIn("用户提示词优化器", messages[0]["content"])

    def test_build_messages_system_includes_mode_system_prompt(self):
        messages = build_messages("帮我优化需求", "professional", "simple_task")

        self.assertIn("## Global System Prompt", messages[0]["content"])
        self.assertIn("## Optimization Background Prompt", messages[0]["content"])
        self.assertIn("泛泛而谈的用户提示词", messages[0]["content"])

    def test_build_messages_does_not_duplicate_section_titles(self):
        cases = [
            ("basic", "simple_task", "# Basic Optimization Prompt"),
            ("professional", "simple_task", "# Role: 用户提示词精准描述专家"),
            ("planning", "structured_task", "# Step Planning Prompt"),
        ]

        for mode, task_type, duplicate_mode_title in cases:
            with self.subTest(mode=mode):
                messages = build_messages("帮我优化需求", mode, task_type)
                system_content = messages[0]["content"]

                self.assertIn("## Global System Prompt", system_content)
                self.assertIn("## Optimization Background Prompt", system_content)
                self.assertNotIn("## Global System Prompt\n# Global System Prompt", system_content)
                self.assertNotIn(
                    f"## Optimization Background Prompt\n{duplicate_mode_title}",
                    system_content,
                )

    def test_prompt_templates_keep_global_boundaries_out_of_mode_and_runtime_sections(self):
        messages = build_messages("帮我优化需求", "basic", "simple_task")
        full_content = "\n".join(message["content"] for message in messages)
        user_content = messages[1]["content"]

        self.assertLessEqual(full_content.count("回答或执行"), 1)
        self.assertLessEqual(full_content.count("不要对用户原始需求中的任务进行实际操作"), 0)
        self.assertNotIn("system JSON schema", user_content)
        self.assertNotIn("不是回答或执行原始需求", user_content)
        self.assertIn("Runtime Context JSON", user_content)

    def test_build_messages_system_keeps_missing_inputs_out_of_optimized_prompt(self):
        messages = build_messages("帮我优化这个报告内容，让它更通顺，看起来更正式一点，不要太啰嗦。", "professional", "simple_task")
        system_content = messages[0]["content"]

        self.assertIn("不要把“请先提供”“需要补充”“待提供”", system_content)
        self.assertIn("缺失信息只能写入 `clarification.missing`", system_content)
        self.assertIn("不要与用户进行交互或询问更多信息", system_content)
        self.assertIn("输出的是优化后的提示词本身", system_content)

    def test_professional_prompt_uses_background_and_reliability_workflow(self):
        messages = build_messages("帮我优化这个报告内容，让它更通顺，看起来更正式一点，不要太啰嗦。", "professional", "simple_task")
        system_content = messages[0]["content"]

        self.assertIn("## Background", system_content)
        self.assertIn("专业、具体、可执行、可验收", system_content)
        self.assertIn("精准、具体的描述", system_content)
        self.assertIn("## Workflow", system_content)
        self.assertIn("识别需要具体化的关键要素和参数", system_content)
        self.assertIn("重新组织表达", system_content)
        self.assertNotIn("直接输出精准化后的用户提示词文本", system_content)

    def test_basic_prompt_remains_lightweight_and_distinct_from_professional(self):
        basic_content = build_messages("帮我优化需求", "basic", "simple_task")[0]["content"]

        self.assertIn("一段式、轻量、直接改写", basic_content)
        self.assertIn("不要输出多项专业维度清单", basic_content)
        self.assertIn("不要展开验收标准", basic_content)
        self.assertIn("## Background", basic_content)
        self.assertIn("零散、口语化或目标不够明确", basic_content)
        self.assertIn("## Workflow", basic_content)
        self.assertIn("补齐最小必要的任务目标", basic_content)
        self.assertNotIn("当前优化方式为“基础优化”", basic_content)

    def test_planning_prompt_uses_background_and_reliability_workflow(self):
        planning_content = build_messages("请拆成阶段、步骤、交付物和验收标准", "planning", "structured_task")[0][
            "content"
        ]

        self.assertIn("## Background", planning_content)
        self.assertIn("复杂、长期、多步骤或边界不清", planning_content)
        self.assertIn("## Workflow", planning_content)
        self.assertIn("判断任务的自然阶段边界", planning_content)
        self.assertIn("交付物和验收标准", planning_content)
        self.assertNotIn("当前优化方式为“步骤规划”", planning_content)

    def test_build_messages_user_contains_original_prompt_section(self):
        messages = build_messages("帮我优化需求", "basic", "simple_task")
        user_content = messages[1]["content"]

        self.assertIn("## Runtime Instructions", user_content)
        self.assertIn("待优化原始需求", user_content)
        self.assertIn("Runtime Context JSON", user_content)
        self.assertIn("仅用于理解本次优化策略", user_content)
        self.assertIn("## Original Prompt", user_content)
        self.assertIn("帮我优化需求", user_content)
        self.assertNotIn("## Mode Prompt", user_content)
        self.assertNotIn("当前优化方式为“基础优化”", user_content)
        self.assertNotIn("system JSON schema", user_content)

    def test_user_runtime_instructions_are_loaded_from_prompt_template(self):
        template = load_user_runtime_prompt()
        messages = build_messages("帮我优化需求", "basic", "simple_task")

        self.assertEqual(template.name, "user/runtime_instructions.md")
        self.assertIn(template.content, messages[1]["content"])
        self.assertIn("运行时输入", template.content)
        self.assertIn("仅用于理解本次优化策略", template.content)

    def test_build_messages_includes_valid_user_context_json(self):
        messages = build_messages("帮我优化需求", "professional", "structured_task")
        user_content = messages[1]["content"]
        match = re.search(r"```json\n(?P<context>.*?)\n```", user_content, re.S)

        self.assertIsNotNone(match)
        context = json.loads(match.group("context"))
        self.assertEqual(context["mode"], "professional")
        self.assertEqual(context["task_type"], "structured_task")
        self.assertNotIn("original_prompt", context)

    def test_build_messages_does_not_append_engineering_task_enhancer(self):
        messages = build_messages("修复后端接口错误", "basic", "engineering_task")

        self.assertNotIn("## Task Enhancer", messages[0]["content"])
        self.assertNotIn("## Task Enhancer", messages[1]["content"])
        self.assertNotIn("工程任务增强", messages[1]["content"])

    def test_build_messages_uses_professional_mode_prompt_in_system(self):
        messages = build_messages("给代码函数和模块补充必要注释", "professional", "engineering_task")

        self.assertIn("Optimization Background Prompt", messages[0]["content"])
        self.assertIn("精准、具体的描述", messages[0]["content"])
        self.assertIn("## Workflow", messages[0]["content"])
        self.assertNotIn("工程任务增强", messages[0]["content"])
        self.assertNotIn("工程任务增强", messages[1]["content"])

    def test_build_messages_does_not_append_document_task_enhancer(self):
        messages = build_messages("根据模板整理文档", "basic", "document_task")

        self.assertNotIn("## Task Enhancer", messages[0]["content"])
        self.assertNotIn("## Task Enhancer", messages[1]["content"])
        self.assertNotIn("文档处理增强", messages[1]["content"])

    def test_post_chat_completion_uses_template_built_messages(self):
        payload = {
            "optimized_prompt": "优化结果",
            "clarification": {
                "confirmed": ["目标"],
                "missing": ["细节"],
            },
        }

        with patch.dict(
            "os.environ",
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "test-key",
                "LLM_BASE_URL": "https://example.test/v1",
                "LLM_MODEL": "test-model",
            },
            clear=False,
        ):
            with patch("app.services.llm_client._send_chat_completion_request") as send_request:
                send_request.return_value = {
                    "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]
                }

                generate_llm_result(
                    raw_prompt="帮我优化需求",
                    mode="basic",
                    task_type="simple_task",
                )

        request_body = send_request.call_args.args[1]
        self.assertEqual([message["role"] for message in request_body["messages"]], ["system", "user"])
        self.assertIn("Optimization Background Prompt", request_body["messages"][0]["content"])
        self.assertIn("Runtime Context JSON", request_body["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
