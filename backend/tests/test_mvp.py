import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.api.optimize import debug_messages, evaluate, iterate, optimize
from app.graphs.optimization_graph import parse_requirement_node, run_optimization_graph, self_check_node
from app.schemas.optimize_schema import (
    Clarification,
    EvaluationRequest,
    IterationRequest,
    IterationCandidate,
    IterationDecision,
    IterationResponse,
    OptimizeRequest,
    OptimizeResponse,
    ParsedRequirement,
    PromptEvaluation,
    QualityGateResult,
    SemanticEvaluation,
    SelfCheckResult,
    SelfCheckItem,
    HumanGuidanceAnswer,
)
from app.services.llm_client import (
    LLMClientError,
    LLMOutputFormatError,
    build_messages,
    build_prompt_result,
    generate_llm_result,
    generate_mock_result,
    normalize_optimization_payload,
    parse_json_object_content,
)
from app.services.history_store import load_history_records, save_history_records
from app.services.mode_detector import ManualModeDetector
from app.services.prompt_strategy import route_prompt_strategy
from app.services.prompt_templates import load_prompt_template, load_user_runtime_prompt
from app.services.prompt_evaluation import (
    EmbeddingSemanticEvaluator,
    EvaluationContext,
    LLMJudgeEvaluator,
    RuleBasedEvaluator,
    evaluate_prompt,
)
from app.services.prompt_optimizer import optimize_prompt
from app.services.requirement_parser import (
    build_parsed_requirement_context,
    build_requirement_parser_messages,
    format_generation_input_with_requirement,
    parse_requirement,
    parse_requirement_fallback,
)
from app.services.requirement_self_check import run_requirement_self_check
from app.services.prompt_iteration import build_refinement_instruction, iterate_prompt
from app.services.quality_gate import compare_iteration_quality
from app.services.human_guidance import build_human_guidance
from app.services.task_classifier import classify_task
from app.observability.langsmith import (
    build_langsmith_run_config,
    summarize_iteration_input,
    summarize_iteration_response,
    summarize_optimize_input,
    summarize_optimize_output,
    is_langsmith_enabled,
)


class PromptClarifierMvpTest(unittest.TestCase):
    def setUp(self):
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ.pop("ENABLE_PRO_MODEL_ROUTING", None)

    def _evaluation(self, final_score=70, risk_level="low", intent_preserved=True):
        return PromptEvaluation(
            evaluator_mode="rule_embedding",
            overall_score=final_score,
            level="good",
            summary="测试评估",
            evaluators=["rule_based", "embedding_semantic"],
            metrics=[],
            extension_status={"rule_based": "active", "embedding_semantic": "active_local", "llm_judge": "skipped"},
            semantic_findings=SemanticEvaluation(
                similarity_score=0.8,
                intent_preserved=intent_preserved,
                predicted_task_type="simple_task",
                risk_level=risk_level,
                risk_reasons=[],
                judge_context={},
            ),
            final_score=final_score,
            final_level="good",
        )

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

    def test_requirement_parser_fallback_extracts_generic_code_task_slots(self):
        raw_prompt = (
            r"请修改 backend\app\services\auth_service.py 中的 validate_token 函数，"
            "修复错误 Invalid token signature，必须保持现有 API 兼容，完成后运行 pytest tests/test_auth.py。"
        )

        parsed = parse_requirement_fallback(raw_prompt, "basic", "engineering_task")

        self.assertIn(r"backend\app\services\auth_service.py", parsed.file_paths)
        self.assertTrue(any(item["value"] == "validate_token" for item in parsed.key_facts))
        self.assertTrue(any(item["value"] == "Invalid token signature" for item in parsed.key_facts))
        self.assertTrue(any(action["type"] == "modify_text" for action in parsed.actions))
        self.assertTrue(any(item["value"] == "必须保持现有 API 兼容" for item in parsed.constraints))
        self.assertTrue(any(item["value"] == "完成后运行 pytest tests/test_auth.py" for item in parsed.constraints))

    def test_requirement_parser_fallback_extracts_generic_document_slots(self):
        raw_prompt = (
            r"请根据 C:\Reports\Q2_summary.docx 整理成 Markdown，总结背景、风险和下一步，"
            "保留原有编号，不要改变事实。输出格式：Markdown 表格。"
        )

        parsed = parse_requirement_fallback(raw_prompt, "basic", "document_task")

        self.assertIn(r"C:\Reports\Q2_summary.docx", parsed.file_paths)
        self.assertTrue(any(action["type"] == "generate" for action in parsed.actions))
        self.assertTrue(any(item["value"] == "保留原有编号" for item in parsed.constraints))
        self.assertTrue(any(item["value"] == "不要改变事实" for item in parsed.constraints))
        self.assertTrue(any(variable["value"] == "Markdown 表格" for variable in parsed.variables))

    def test_requirement_parser_fallback_extracts_generic_product_slots(self):
        raw_prompt = (
            "为新用户设计注册引导需求，目标用户：首次使用 SaaS 的团队管理员。"
            "功能点：导入成员、设置权限、完成后生成配置摘要。输出：PRD 大纲。"
        )

        parsed = parse_requirement_fallback(raw_prompt, "basic", "simple_task")

        self.assertTrue(any(item["value"] == "首次使用 SaaS 的团队管理员" for item in parsed.key_facts))
        self.assertTrue(any(action["type"] == "generate" for action in parsed.actions))
        self.assertIn("PRD 大纲", parsed.outputs)
        self.assertTrue(any(item["value"] == "导入成员" for item in parsed.key_facts))

    def test_requirement_parser_fallback_extracts_generic_data_analysis_slots(self):
        raw_prompt = (
            r"分析 data/sales_2026.csv，对比华东和华南的月度 GMV、转化率，"
            "生成异常原因列表，并检查缺失值。"
        )

        parsed = parse_requirement_fallback(raw_prompt, "basic", "simple_task")

        self.assertIn("data/sales_2026.csv", parsed.file_paths)
        self.assertTrue(any(item["value"] == "月度 GMV" for item in parsed.key_facts))
        self.assertTrue(any(item["value"] == "转化率" for item in parsed.key_facts))
        self.assertTrue(any(action["type"] == "analyze" for action in parsed.actions))
        self.assertTrue(any(action["type"] == "compare" for action in parsed.actions))
        self.assertTrue(any(action["type"] == "check" for action in parsed.actions))

    def test_requirement_parser_fallback_keeps_paper_case_through_generic_rules(self):
        raw_prompt = (
            r"D:\Program Files\科研材料\软件故障定位\论文\MDPI_template_ACS。"
            "对论文进行修改，结合编辑的意见，明确：这篇论文是 offline telemetry + local window diagnostic framework。"
            "根据我所提供的修改意见对论文进行修改，在完成一整章节的修改之后再统一进行验证。"
            "首先对Introduction 修改，位置：Section 1 最后（Positioning before Section 2），新增一句："
            "This study focuses on an offline analysis setting based on pre-processed UAV telemetry data, "
            "and does not target onboard deployment or real-time flight control."
        )

        parsed = parse_requirement_fallback(raw_prompt, "basic", "simple_task")

        self.assertIn(r"D:\Program Files\科研材料\软件故障定位\论文\MDPI_template_ACS", parsed.file_paths)
        self.assertTrue(any(item["value"] == "offline telemetry + local window diagnostic framework" for item in parsed.key_facts))
        self.assertTrue(any("Section 1 最后" in item["value"] for item in parsed.key_facts))
        self.assertTrue(any(action["content"].startswith("This study focuses") for action in parsed.actions))
        self.assertTrue(any(item["value"] == "在完成一整章节的修改之后再统一进行验证" for item in parsed.constraints))
        self.assertFalse(any(item["field"] in {"待修改论文正文", "完整编辑意见"} for item in parsed.missing))

    def test_requirement_parser_source_does_not_keep_sample_specific_whitelists(self):
        source = (Path(__file__).resolve().parents[1] / "app" / "services" / "requirement_parser.py").read_text(
            encoding="utf-8"
        )

        for forbidden in ("MDPI_template_ACS", "offline telemetry", "待修改论文正文", "完整编辑意见"):
            self.assertNotIn(forbidden, source)

    def test_requirement_parser_fallback_stays_compact_for_short_input(self):
        parsed = parse_requirement_fallback("帮我优化这句话", "basic", "simple_task")

        self.assertLessEqual(len(parsed.key_facts), 1)
        self.assertLessEqual(len(parsed.actions), 1)
        self.assertEqual(parsed.missing, [])

    def test_requirement_parser_messages_include_schema_template(self):
        messages = build_requirement_parser_messages("帮我优化需求", "basic", "simple_task")
        rendered = "\n".join(message["content"] for message in messages)

        self.assertEqual([message["role"] for message in messages], ["system", "user"])
        self.assertIn("ParsedRequirement JSON Schema", rendered)
        self.assertIn('"intent"', rendered)
        self.assertIn('"key_facts"', rendered)
        self.assertIn('"actions"', rendered)
        self.assertIn('"constraints"', rendered)
        self.assertIn('"outputs"', rendered)
        self.assertIn('"variables"', rendered)
        self.assertIn('"missing"', rendered)
        self.assertNotIn('"file_paths"', rendered)
        self.assertNotIn('"original_sentences"', rendered)

    def test_parse_requirement_uses_fallback_when_model_is_mock(self):
        parsed = parse_requirement("请在文件末尾新增一句：Keep the public API stable.", "basic", "simple_task")

        self.assertIsInstance(parsed, ParsedRequirement)
        self.assertIn("Keep the public API stable.", parsed.original_sentences)
        self.assertTrue(any(action["content"] == "Keep the public API stable." for action in parsed.actions))

    def test_compact_context_deduplicates_exact_facts_and_actions(self):
        sentence = "Keep the public API stable."
        parsed = ParsedRequirement(
            intent="修改模块",
            task_type="document_task",
            summary="在文件末尾插入指定句子。",
            key_facts=[
                {
                    "key": "path",
                    "value": r"D:\project\service.py",
                    "role": "target",
                    "source_text": r"D:\project\service.py",
                    "preserve": "exact",
                    "importance": "high",
                },
                {
                    "key": "path",
                    "value": r"D:\project\service.py",
                    "role": "target",
                    "source_text": r"D:\project\service.py",
                    "preserve": "exact",
                    "importance": "high",
                },
                {
                    "key": "term",
                    "value": "public API",
                    "role": "term",
                    "source_text": "public API",
                    "preserve": "exact",
                    "importance": "high",
                },
            ],
            actions=[
                {
                    "type": "insert_text",
                    "target": "文件",
                    "position": "末尾",
                    "content": sentence,
                    "preserve": "exact",
                },
                {
                    "type": "insert_text",
                    "target": "文件",
                    "position": "末尾",
                    "content": sentence,
                    "preserve": "exact",
                },
            ],
            constraints=[{"type": "workflow", "value": "完成后统一验证", "importance": "high"}],
            missing=[{"field": "上下文", "level": "optional", "question": "是否提供上下文？"}],
            file_paths=[r"D:\project\service.py"],
            source_terms=["public API"],
            original_sentences=[sentence],
        )

        context = build_parsed_requirement_context(parsed)

        self.assertEqual(context.count(r"D:\project\service.py"), 1)
        self.assertEqual(context.count("- term: public API"), 1)
        self.assertEqual(context.count(sentence), 1)
        self.assertNotIn("Parsed Requirement JSON", context)
        self.assertNotIn("optional", context)

    def test_generation_input_uses_compact_context_instead_of_full_json(self):
        parsed = parse_requirement_fallback(
            r"D:\project\service.py。位置：文件末尾，新增一句："
            "Keep the public API stable.",
            "basic",
            "simple_task",
        )

        generation_input = format_generation_input_with_requirement("原始提示词", parsed)

        self.assertIn("Parsed Requirement Compact Context", generation_input)
        self.assertIn("preserve=exact", generation_input)
        self.assertIn(r"D:\project\service.py", generation_input)
        self.assertIn("Keep the public API stable.", generation_input)
        self.assertNotIn("Parsed Requirement JSON", generation_input)
        self.assertNotIn('"file_paths"', generation_input)

    def test_parse_requirement_node_adds_parsed_requirement_to_graph_state(self):
        state = {
            "raw_prompt": "请在文件末尾新增一句：Keep the public API stable.",
            "resolved_mode": "basic",
            "task_type": "simple_task",
            "trace": [],
        }

        result = parse_requirement_node(state)

        self.assertIsInstance(result["parsed_requirement"], ParsedRequirement)
        self.assertIn("parse_requirement_node", [item["node"] for item in result["trace"]])

    def test_requirement_self_check_flags_missing_exact_and_high_importance_items(self):
        parsed = ParsedRequirement(
            intent="修改模块",
            task_type="engineering_task",
            key_facts=[
                {
                    "key": "target_path",
                    "value": r"backend\app\services\auth_service.py",
                    "role": "target",
                    "source_text": r"backend\app\services\auth_service.py",
                    "preserve": "exact",
                    "importance": "high",
                },
                {
                    "key": "function",
                    "value": "validate_token",
                    "role": "term",
                    "source_text": "validate_token",
                    "preserve": "exact",
                    "importance": "high",
                },
            ],
            constraints=[{"type": "compatibility", "value": "必须保持现有 API 兼容", "importance": "high"}],
        )

        result = run_requirement_self_check("请修复认证逻辑，保持兼容。", parsed)

        self.assertIsInstance(result, SelfCheckResult)
        self.assertFalse(result.passed)
        missing_values = [item.value for item in result.missing_items]
        self.assertIn(r"backend\app\services\auth_service.py", missing_values)
        self.assertIn("validate_token", missing_values)
        self.assertIn("必须保持现有 API 兼容", missing_values)
        self.assertTrue(result.warnings)

    def test_requirement_self_check_passes_when_required_items_are_preserved(self):
        parsed = ParsedRequirement(
            intent="新增句子",
            task_type="simple_task",
            key_facts=[
                {
                    "key": "target_path",
                    "value": r"D:\project\service.py",
                    "role": "target",
                    "source_text": r"D:\project\service.py",
                    "preserve": "exact",
                    "importance": "high",
                }
            ],
            actions=[
                {
                    "type": "insert_text",
                    "target": "文件",
                    "position": "末尾",
                    "content": "Keep the public API stable.",
                    "preserve": "exact",
                }
            ],
        )

        result = run_requirement_self_check(
            r"请打开 D:\project\service.py，在文件末尾新增一句：Keep the public API stable.",
            parsed,
        )

        self.assertTrue(result.passed)
        self.assertEqual(result.missing_items, [])
        self.assertEqual(result.warnings, [])

    def test_optimization_graph_trace_includes_self_check_node_without_changing_response_shape(self):
        request = OptimizeRequest(raw_prompt=r"请修改 backend\app\services\auth_service.py 中的 validate_token 函数", mode="basic")

        with patch("app.graphs.optimization_graph.generate_llm_result") as generate_result:
            generate_result.return_value = (
                "请修改认证逻辑。",
                Clarification(confirmed=["目标"], missing=[]),
            )
            response = run_optimization_graph(request)

        self.assertIsInstance(response, OptimizeResponse)
        self.assertFalse(hasattr(response, "self_check"))

    def test_langsmith_run_config_uses_metadata_without_exposing_api_key(self):
        with patch.dict(
            os.environ,
            {
                "LANGSMITH_TRACING": "true",
                "LANGSMITH_API_KEY": "secret-langsmith-key",
                "LANGSMITH_PROJECT": "prompt-clarifier-test",
            },
            clear=False,
        ):
            request = OptimizeRequest(raw_prompt="帮我优化一个需求", mode="professional")
            config = build_langsmith_run_config(request, operation="optimize")
            enabled = is_langsmith_enabled()

        self.assertTrue(enabled)
        self.assertEqual(config["run_name"], "PromptClarifier optimize")
        self.assertIn("prompt-clarifier", config["tags"])
        self.assertEqual(config["metadata"]["requested_mode"], "professional")
        self.assertEqual(config["metadata"]["raw_prompt_chars"], len("帮我优化一个需求"))
        self.assertNotIn("secret-langsmith-key", json.dumps(config, ensure_ascii=False))

    def test_langsmith_input_summary_excludes_raw_prompt_and_api_key(self):
        with patch.dict(
            os.environ,
            {
                "LANGSMITH_TRACING": "true",
                "LANGSMITH_API_KEY": "secret-langsmith-key",
                "LANGSMITH_PROJECT": "prompt-clarifier-test",
            },
            clear=False,
        ):
            summary = summarize_optimize_input(
                {"request": OptimizeRequest(raw_prompt="这是一段需要优化的完整原始需求", mode="basic")}
            )

        serialized = json.dumps(summary, ensure_ascii=False)
        self.assertEqual(summary["operation"], "optimize")
        self.assertEqual(summary["requested_mode"], "basic")
        self.assertEqual(summary["raw_prompt_chars"], len("这是一段需要优化的完整原始需求"))
        self.assertNotIn("secret-langsmith-key", serialized)
        self.assertNotIn("这是一段需要优化的完整原始需求", serialized)

    def test_iteration_langsmith_summary_reports_candidates_without_prompt_body(self):
        request = IterationRequest(
            raw_prompt="原始需求",
            previous_optimized_prompt="上一版提示词",
            mode="basic",
            task_type="simple_task",
            version=2,
            candidate_count=3,
        )
        response = IterationResponse(
            status="completed",
            mode="basic",
            model="Mock",
            task_type="simple_task",
            version=3,
            previous_version=2,
            active_version=3,
            candidate_version=3,
            optimized_prompt="最终优化提示词" * 20,
            clarification=Clarification(confirmed=["目标"], missing=[]),
            full_text="完整结果",
            evaluation=self._evaluation(final_score=82),
            previous_evaluation=self._evaluation(final_score=70),
            parsed_requirement=ParsedRequirement(intent="优化", task_type="simple_task"),
            self_check=SelfCheckResult(checked_items=[], missing_items=[]),
            previous_self_check=SelfCheckResult(checked_items=[], missing_items=[]),
            refinement_instruction="",
            decision=IterationDecision(should_refine=True, reasons=["评分提升"]),
            quality_gate=QualityGateResult(
                status="accepted",
                previous_score=70,
                candidate_score=82,
                score_delta=12,
                previous_missing_count=1,
                candidate_missing_count=0,
                risk_change="low->low",
            ),
            candidates=[
                IterationCandidate(
                    candidate_id="candidate-1",
                    strategy="constraint_recovery",
                    optimized_prompt="候选提示词",
                    clarification=Clarification(confirmed=[], missing=[]),
                    evaluation=self._evaluation(final_score=82),
                    self_check=SelfCheckResult(checked_items=[], missing_items=[]),
                    quality_gate=QualityGateResult(
                        status="accepted",
                        previous_score=70,
                        candidate_score=82,
                        score_delta=12,
                        previous_missing_count=1,
                        candidate_missing_count=0,
                        risk_change="low->low",
                    ),
                    selected=True,
                    status="selected",
                )
            ],
            selected_candidate_id="candidate-1",
        )

        input_summary = summarize_iteration_input({"request": request})
        output_summary = summarize_iteration_response(response)

        self.assertEqual(input_summary["candidate_count"], 3)
        self.assertEqual(output_summary["quality_gate_status"], "accepted")
        self.assertEqual(output_summary["selected_candidate_id"], "candidate-1")
        self.assertEqual(output_summary["candidate_status_counts"]["selected"], 1)
        self.assertEqual(output_summary["optimized_prompt_chars"], len(response.optimized_prompt))
        self.assertNotIn(response.optimized_prompt, json.dumps(output_summary, ensure_ascii=False))

    def test_self_check_node_adds_trace_and_warnings(self):
        state = {
            "optimized_prompt": "请修复认证逻辑。",
            "parsed_requirement": ParsedRequirement(
                intent="修改模块",
                task_type="engineering_task",
                key_facts=[
                    {
                        "key": "target_path",
                        "value": r"backend\app\services\auth_service.py",
                        "role": "target",
                        "source_text": r"backend\app\services\auth_service.py",
                        "preserve": "exact",
                        "importance": "high",
                    }
                ],
            ),
            "warnings": [],
            "trace": [],
        }

        result = self_check_node(state)

        self.assertIsInstance(result["self_check"], SelfCheckResult)
        self.assertFalse(result["self_check"].passed)
        self.assertTrue(result["warnings"])
        self.assertIn("self_check_node", [item["node"] for item in result["trace"]])

    def test_debug_messages_endpoint_returns_self_check_preview(self):
        request = OptimizeRequest(raw_prompt=r"请在 D:\project\service.py 末尾新增一句：Keep the public API stable.", mode="basic")

        response = debug_messages(request)

        self.assertIsInstance(response.parsed_requirement, ParsedRequirement)
        self.assertIsInstance(response.self_check, SelfCheckResult)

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

    def test_parse_json_object_content_accepts_fenced_and_wrapped_json(self):
        payload = parse_json_object_content(
            "以下是结构化结果：\n```json\n"
            '{"optimized_prompt":"请整理需求。","clarification":{"confirmed":[],"missing":[]}}'
            "\n```\n以上。"
        )

        self.assertEqual(payload["optimized_prompt"], "请整理需求。")

    def test_normalize_optimization_payload_accepts_common_field_aliases(self):
        optimized_prompt, clarification = normalize_optimization_payload(
            {
                "prompt": "请用 Markdown 列表整理需求。",
                "clarification": {
                    "confirmed": ["目标"],
                },
            }
        )

        self.assertEqual(optimized_prompt, "请用 Markdown 列表整理需求。")
        self.assertEqual(clarification.confirmed, ["目标"])
        self.assertEqual(clarification.missing, [])

    def test_normalize_optimization_payload_requires_optimized_prompt(self):
        with self.assertRaises(LLMOutputFormatError):
            normalize_optimization_payload({"clarification": {"confirmed": [], "missing": []}})

    def test_langsmith_output_summary_excludes_full_prompt_and_keeps_debug_counts(self):
        response = OptimizeResponse(
            mode="professional",
            model="test-model",
            task_type="engineering_task",
            optimized_prompt="请根据原始需求输出实现方案。" * 10,
            clarification=Clarification(confirmed=["目标"], missing=["边界"]),
            full_text="完整结果",
        )
        state = {
            "response": response,
            "trace": [
                {"node": "detect_mode_node", "latency_ms": 1.2},
                {"node": "generate_prompt_node", "latency_ms": 321.0},
            ],
            "self_check": SelfCheckResult(
                checked_items=[
                    SelfCheckItem(source="key_fact", value="路径", passed=True, reason="covered"),
                    SelfCheckItem(source="action", value="修改", passed=False, reason="missing"),
                ],
                missing_items=[
                    SelfCheckItem(source="action", value="修改", passed=False, reason="missing"),
                ],
                warnings=["存在遗漏"],
            ),
        }

        summary = summarize_optimize_output(state)

        self.assertEqual(summary["mode"], "professional")
        self.assertEqual(summary["task_type"], "engineering_task")
        self.assertEqual(summary["optimized_prompt_chars"], len(response.optimized_prompt))
        self.assertEqual(summary["self_check_missing_count"], 1)
        self.assertEqual(summary["trace_nodes"]["generate_prompt_node"], 321.0)
        self.assertNotIn(response.optimized_prompt, json.dumps(summary, ensure_ascii=False))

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

    def test_quality_gate_accepts_score_gain_without_constraint_regression(self):
        previous_evaluation = self._evaluation(final_score=70, risk_level="low")
        candidate_evaluation = self._evaluation(final_score=76, risk_level="low")
        previous_self_check = SelfCheckResult(passed=True)
        candidate_self_check = SelfCheckResult(passed=True)

        result = compare_iteration_quality(
            previous_evaluation=previous_evaluation,
            candidate_evaluation=candidate_evaluation,
            previous_self_check=previous_self_check,
            candidate_self_check=candidate_self_check,
        )

        self.assertEqual(result.status, "accepted")
        self.assertEqual(result.score_delta, 6)
        self.assertTrue(result.reasons)
        self.assertEqual(result.blocking_issues, [])

    def test_quality_gate_rejects_score_gain_with_new_exact_missing(self):
        previous_evaluation = self._evaluation(final_score=70, risk_level="low")
        candidate_evaluation = self._evaluation(final_score=82, risk_level="low")
        previous_self_check = SelfCheckResult(passed=True)
        candidate_self_check = SelfCheckResult(
            passed=False,
            missing_items=[
                SelfCheckItem(
                    source="key_facts",
                    value=r"C:\Reports\Q2_summary.docx",
                    reason="preserve=exact missing",
                )
            ],
        )

        result = compare_iteration_quality(
            previous_evaluation=previous_evaluation,
            candidate_evaluation=candidate_evaluation,
            previous_self_check=previous_self_check,
            candidate_self_check=candidate_self_check,
        )

        self.assertEqual(result.status, "rejected")
        self.assertTrue(any("硬约束" in item or "遗漏" in item for item in result.blocking_issues))

    def test_quality_gate_accepts_with_warning_when_constraints_improve_but_score_drops(self):
        previous_evaluation = self._evaluation(final_score=70, risk_level="medium")
        candidate_evaluation = self._evaluation(final_score=68, risk_level="medium")
        previous_self_check = SelfCheckResult(
            passed=False,
            missing_items=[
                SelfCheckItem(source="key_facts", value="path", reason="missing"),
                SelfCheckItem(source="constraints", value="不要改变事实", reason="missing"),
            ],
        )
        candidate_self_check = SelfCheckResult(
            passed=False,
            missing_items=[SelfCheckItem(source="constraints", value="不要改变事实", reason="missing")],
        )

        result = compare_iteration_quality(
            previous_evaluation=previous_evaluation,
            candidate_evaluation=candidate_evaluation,
            previous_self_check=previous_self_check,
            candidate_self_check=candidate_self_check,
        )

        self.assertEqual(result.status, "accepted_with_warning")
        self.assertTrue(result.warnings)

    def test_quality_gate_rejects_when_semantic_risk_increases(self):
        result = compare_iteration_quality(
            previous_evaluation=self._evaluation(final_score=70, risk_level="low"),
            candidate_evaluation=self._evaluation(final_score=80, risk_level="high"),
            previous_self_check=SelfCheckResult(passed=True),
            candidate_self_check=SelfCheckResult(passed=True),
        )

        self.assertEqual(result.status, "rejected")
        self.assertTrue(any("风险" in item for item in result.blocking_issues))

    def test_human_guidance_generates_options_from_self_check_and_evaluation(self):
        previous_self_check = SelfCheckResult(
            passed=False,
            missing_items=[SelfCheckItem(source="key_facts", value="path", reason="preserve=exact missing")],
        )
        evaluation = self._evaluation(final_score=58, risk_level="medium")

        guidance = build_human_guidance(
            previous_self_check=previous_self_check,
            previous_evaluation=evaluation,
            user_feedback="",
        )

        self.assertTrue(guidance.required)
        self.assertLessEqual(len(guidance.options), 3)
        option_ids = [option.id for option in guidance.options]
        self.assertIn("preserve_exact_details", option_ids)
        self.assertIn("improve_actionability", option_ids)

    def test_human_guidance_uses_quality_gate_rejected_reasons(self):
        guidance = build_human_guidance(
            previous_self_check=SelfCheckResult(passed=True),
            previous_evaluation=self._evaluation(final_score=86, risk_level="low"),
            user_feedback="",
            rejected_reasons=["候选新增了硬约束遗漏"],
        )

        self.assertTrue(guidance.required)
        option_ids = [option.id for option in guidance.options]
        self.assertIn("revise_rejected_strategy", option_ids)

    def test_iterate_returns_guidance_required_before_generating_candidates(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            response = iterate_prompt(
                IterationRequest(
                    raw_prompt="请优化需求，保留所有约束。",
                    previous_optimized_prompt="上一版提示词。",
                    mode="basic",
                    task_type="simple_task",
                    version=1,
                    candidate_count=3,
                )
            )

        mocked_generate.assert_not_called()
        self.assertEqual(response.status, "guidance_required")
        self.assertIsNotNone(response.guidance)
        self.assertTrue(response.guidance.required)
        self.assertEqual(response.candidates, [])
        self.assertEqual(response.version, 1)

    def test_iterate_uses_guidance_answer_to_continue_candidate_generation(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.return_value = (
                "候选：保留全部约束。",
                Clarification(confirmed=["已保留约束"], missing=[]),
            )
            response = iterate_prompt(
                IterationRequest(
                    raw_prompt="请优化需求，保留所有约束。",
                    previous_optimized_prompt="上一版提示词。",
                    mode="basic",
                    task_type="simple_task",
                    version=1,
                    candidate_count=1,
                    guidance_answer=HumanGuidanceAnswer(
                        selected_options=["preserve_exact_details"],
                        custom_feedback="不要删掉路径和原句。",
                    ),
                )
            )

        self.assertEqual(response.status, "completed")
        self.assertIsNotNone(response.guidance)
        self.assertFalse(response.guidance.required)
        self.assertTrue(response.candidates)
        self.assertIn("不要删掉路径和原句", response.refinement_instruction)

    def test_iteration_endpoint_returns_v2_with_evaluation_and_context(self):
        request = IterationRequest(
            raw_prompt=r"请修改 C:\Reports\Q2_summary.docx，保留原有编号，不要改变事实，输出 Markdown 表格。",
            previous_optimized_prompt="请整理报告并输出表格。",
            mode="basic",
            task_type="document_task",
            version=1,
            user_feedback="上一版丢失了文件路径和保留编号约束。",
            evaluator_mode="rule_only",
        )

        response = iterate(request)

        self.assertEqual(response.previous_version, 1)
        self.assertEqual(response.version, 2)
        self.assertEqual(response.active_version, 2)
        self.assertEqual(response.candidate_version, 2)
        self.assertEqual(response.mode, "basic")
        self.assertEqual(response.model, "Mock")
        self.assertTrue(response.optimized_prompt)
        self.assertTrue(response.candidates)
        self.assertIsNotNone(response.selected_candidate_id)
        self.assertIsInstance(response.quality_gate, QualityGateResult)
        self.assertIsNotNone(response.evaluation)
        self.assertIsNotNone(response.previous_evaluation)
        self.assertTrue(response.parsed_requirement.key_facts)
        self.assertIsInstance(response.self_check, SelfCheckResult)
        self.assertIn("C:\\Reports\\Q2_summary.docx", response.refinement_instruction)
        self.assertIn("V2", response.full_text)

    def test_iterate_prompt_selects_best_acceptable_candidate(self):
        evaluations = [
            self._evaluation(final_score=60, risk_level="low"),
            self._evaluation(final_score=72, risk_level="low"),
            self._evaluation(final_score=80, risk_level="low"),
            self._evaluation(final_score=76, risk_level="low"),
        ]

        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = [
                ("候选 A：保持原文。", Clarification(confirmed=["A"], missing=[])),
                ("候选 B：结构增强。", Clarification(confirmed=["B"], missing=[])),
                ("候选 C：简洁整合。", Clarification(confirmed=["C"], missing=[])),
            ]
            with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
                mocked_evaluate.side_effect = evaluations
                response = iterate_prompt(
                    IterationRequest(
                        raw_prompt="请优化需求，保留所有约束。",
                        previous_optimized_prompt="上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=1,
                        candidate_count=3,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

        self.assertEqual(len(response.candidates), 3)
        self.assertEqual(response.selected_candidate_id, "candidate-2")
        self.assertEqual(response.optimized_prompt, "候选 B：结构增强。")
        self.assertTrue(response.candidates[1].selected)
        self.assertEqual(response.quality_gate.status, "accepted")

    def test_iterate_prompt_keeps_previous_when_all_candidates_rejected(self):
        previous_evaluation = self._evaluation(final_score=70, risk_level="low")

        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = [
                ("候选 A：偏离原意。", Clarification(confirmed=["A"], missing=[])),
                ("候选 B：偏离原意。", Clarification(confirmed=["B"], missing=[])),
            ]
            with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
                mocked_evaluate.side_effect = [
                    previous_evaluation,
                    self._evaluation(final_score=82, risk_level="high"),
                    self._evaluation(final_score=81, risk_level="high"),
                    previous_evaluation,
                ]
                response = iterate_prompt(
                    IterationRequest(
                        raw_prompt="请优化需求，保留所有约束。",
                        previous_optimized_prompt="上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=1,
                        candidate_count=2,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

        self.assertEqual(response.version, 1)
        self.assertEqual(response.active_version, 1)
        self.assertIsNone(response.selected_candidate_id)
        self.assertEqual(response.optimized_prompt, "上一版提示词。")
        self.assertTrue(all(candidate.quality_gate.status == "rejected" for candidate in response.candidates))
        self.assertEqual(response.quality_gate.status, "rejected")

    def test_iterate_marks_one_candidate_generation_failure_and_continues(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = [
                LLMOutputFormatError("LLM message content is not valid JSON."),
                ("候选 B：结构增强。", Clarification(confirmed=["B"], missing=[])),
            ]
            with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
                mocked_evaluate.side_effect = [
                    self._evaluation(final_score=70, risk_level="low"),
                    self._evaluation(final_score=78, risk_level="low"),
                ]
                response = iterate_prompt(
                    IterationRequest(
                        raw_prompt="请优化需求，保留所有约束。",
                        previous_optimized_prompt="上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=1,
                        candidate_count=2,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

        self.assertEqual(len(response.candidates), 2)
        self.assertEqual(response.candidates[0].status, "generation_failed")
        self.assertIn("not valid JSON", response.candidates[0].error)
        self.assertEqual(response.selected_candidate_id, "candidate-2")
        self.assertEqual(response.optimized_prompt, "候选 B：结构增强。")

    def test_iterate_keeps_previous_when_all_candidates_fail_output_format(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = [
                LLMOutputFormatError("candidate A invalid JSON"),
                LLMOutputFormatError("candidate B missing optimized_prompt"),
            ]
            with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
                mocked_evaluate.return_value = self._evaluation(final_score=70, risk_level="low")
                response = iterate_prompt(
                    IterationRequest(
                        raw_prompt="请优化需求，保留所有约束。",
                        previous_optimized_prompt="上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=1,
                        candidate_count=2,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

        self.assertEqual(response.version, 1)
        self.assertEqual(response.optimized_prompt, "上一版提示词。")
        self.assertIsNone(response.selected_candidate_id)
        self.assertEqual(response.quality_gate.status, "rejected")
        self.assertTrue(all(candidate.status == "generation_failed" for candidate in response.candidates))
        self.assertTrue(response.quality_gate.blocking_issues)

    def test_iterate_does_not_swallow_configured_llm_request_errors(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = LLMClientError("request failed")

            with self.assertRaises(LLMClientError):
                iterate_prompt(
                    IterationRequest(
                        raw_prompt="请优化需求，保留所有约束。",
                        previous_optimized_prompt="上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=1,
                        candidate_count=1,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

    def test_iterate_allows_third_round_and_selects_best_candidate(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            mocked_generate.side_effect = [
                ("第三轮候选 A。", Clarification(confirmed=["A"], missing=[])),
                ("第三轮候选 B。", Clarification(confirmed=["B"], missing=[])),
            ]
            with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
                mocked_evaluate.side_effect = [
                    self._evaluation(final_score=70, risk_level="low"),
                    self._evaluation(final_score=75, risk_level="low"),
                    self._evaluation(final_score=82, risk_level="low"),
                ]
                response = iterate_prompt(
                    IterationRequest(
                        raw_prompt="请继续优化，保留所有约束。",
                        previous_optimized_prompt="V3 上一版提示词。",
                        mode="basic",
                        task_type="simple_task",
                        version=3,
                        user_feedback="继续提升结构。",
                        candidate_count=2,
                        guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                    )
                )

        self.assertEqual(response.previous_version, 3)
        self.assertEqual(response.version, 4)
        self.assertEqual(response.active_version, 4)
        self.assertEqual(response.selected_candidate_id, "candidate-2")
        self.assertEqual(response.optimized_prompt, "第三轮候选 B。")

    def test_iterate_stops_after_three_rounds(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            response = iterate_prompt(
                IterationRequest(
                    raw_prompt="请继续优化，保留所有约束。",
                    previous_optimized_prompt="V4 当前最好版本。",
                    mode="basic",
                    task_type="simple_task",
                    version=4,
                    user_feedback="继续优化。",
                    candidate_count=3,
                    guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                )
            )

        mocked_generate.assert_not_called()
        self.assertEqual(response.version, 4)
        self.assertEqual(response.optimized_prompt, "V4 当前最好版本。")
        self.assertFalse(response.decision.should_refine)
        self.assertIn("最大迭代轮次", response.decision.stopping_reason)

    def test_iterate_does_not_request_guidance_after_max_rounds(self):
        with patch("app.services.prompt_iteration.generate_llm_result") as mocked_generate:
            response = iterate_prompt(
                IterationRequest(
                    raw_prompt="请继续优化，必须保留所有约束和原始细节。",
                    previous_optimized_prompt="V4 当前最好版本。",
                    mode="basic",
                    task_type="simple_task",
                    version=4,
                    candidate_count=3,
                )
            )

        mocked_generate.assert_not_called()
        self.assertEqual(response.status, "completed")
        self.assertEqual(response.version, 4)
        self.assertEqual(response.optimized_prompt, "V4 当前最好版本。")
        self.assertFalse(response.decision.should_refine)
        self.assertIn("最大迭代轮次", response.decision.stopping_reason)
        self.assertFalse(response.guidance.required if response.guidance else False)

    def test_iteration_reuses_existing_evaluation_for_previous_prompt(self):
        existing_evaluation = evaluate_prompt(
            raw_prompt="帮我优化需求",
            optimized_prompt="请将需求整理为清晰、可执行的任务，并输出 Markdown 列表。",
            mode="basic",
            task_type="simple_task",
            evaluator_mode="rule_only",
        )

        with patch("app.services.prompt_iteration.evaluate_prompt") as mocked_evaluate:
            mocked_evaluate.return_value = existing_evaluation
            response = iterate_prompt(
                IterationRequest(
                    raw_prompt="帮我优化需求",
                    previous_optimized_prompt="请将需求整理为清晰、可执行的任务，并输出 Markdown 列表。",
                    mode="basic",
                    task_type="simple_task",
                    version=1,
                    evaluation=existing_evaluation,
                    evaluator_mode="rule_only",
                    candidate_count=1,
                    guidance_answer=HumanGuidanceAnswer(selected_options=["system_default"]),
                )
            )

        self.assertEqual(response.previous_evaluation, existing_evaluation)
        self.assertEqual(mocked_evaluate.call_count, 1)
        self.assertIsNotNone(response.evaluation)

    def test_refinement_instruction_uses_raw_requirement_as_quality_anchor(self):
        parsed = ParsedRequirement(
            intent="修改文档",
            task_type="document_task",
            key_facts=[
                {
                    "key": "path",
                    "value": r"C:\Reports\Q2_summary.docx",
                    "role": "target",
                    "source_text": r"C:\Reports\Q2_summary.docx",
                    "preserve": "exact",
                    "importance": "high",
                }
            ],
            constraints=[
                {"type": "quality", "value": "不要改变事实", "importance": "high"},
            ],
        )
        previous_self_check = run_requirement_self_check("请整理报告。", parsed)
        previous_evaluation = evaluate_prompt(
            raw_prompt=r"请修改 C:\Reports\Q2_summary.docx，不要改变事实。",
            optimized_prompt="请整理报告。",
            mode="basic",
            task_type="document_task",
            evaluator_mode="rule_only",
        )

        instruction = build_refinement_instruction(
            raw_prompt=r"请修改 C:\Reports\Q2_summary.docx，不要改变事实。",
            previous_optimized_prompt="请整理报告。",
            parsed_requirement=parsed,
            previous_self_check=previous_self_check,
            previous_evaluation=previous_evaluation,
            user_feedback="路径丢失。",
        )

        self.assertIn("原始需求", instruction)
        self.assertIn("结构化需求摘要", instruction)
        self.assertIn(r"C:\Reports\Q2_summary.docx", instruction)
        self.assertIn("不要改变事实", instruction)
        self.assertIn("路径丢失", instruction)

    def test_iteration_request_limits_candidate_count_to_supported_range(self):
        low = IterationRequest(
            raw_prompt="需求",
            previous_optimized_prompt="上一版",
            candidate_count=0,
        )
        high = IterationRequest(
            raw_prompt="需求",
            previous_optimized_prompt="上一版",
            candidate_count=99,
        )

        self.assertEqual(low.candidate_count, 1)
        self.assertEqual(high.candidate_count, 3)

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

    def test_manual_mode_detector_maps_legacy_codex_to_professional_with_task_signal(self):
        resolved = ManualModeDetector().detect("帮我修复接口报错", "codex")

        self.assertEqual(resolved.mode, "professional")
        self.assertEqual(resolved.task_type, "engineering_task")

    def test_manual_mode_detector_maps_legacy_document_to_professional_with_task_signal(self):
        resolved = ManualModeDetector().detect("根据模板处理 Word 文档", "document")

        self.assertEqual(resolved.mode, "professional")
        self.assertEqual(resolved.task_type, "document_task")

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

    def test_manual_mode_detector_selected_modes_preserve_task_signals(self):
        detector = ManualModeDetector()

        professional = detector.detect("给代码函数和模块补充必要注释", "professional")
        planning = detector.detect("根据 Word 模板整理文档并保持格式", "planning")

        self.assertEqual(professional.mode, "professional")
        self.assertEqual(professional.task_type, "engineering_task")
        self.assertEqual(planning.mode, "planning")
        self.assertEqual(planning.task_type, "document_task")

    def test_prompt_strategy_routes_project_markdown_control_to_engineering_analysis(self):
        raw_prompt = (
            r"在提示词优化项目 E:\Github\prompt-optimizer-develop 中，分析这个项目是如何实现"
            "对最终输出内容的控制，让优化后的提示词始终是 Markdown 格式。"
            "请评估是否可以借鉴。"
        )
        parsed = parse_requirement_fallback(raw_prompt, "professional", "engineering_task")

        strategy = route_prompt_strategy(
            raw_prompt=raw_prompt,
            requested_mode="professional",
            resolved_mode="professional",
            task_type="engineering_task",
            parsed_requirement=parsed,
        )

        self.assertEqual(strategy.mode, "professional")
        self.assertEqual(strategy.task_type, "engineering_analysis")
        self.assertEqual(strategy.task_adapter, "engineering_analysis")
        self.assertEqual(strategy.output_shape, "markdown_task_spec_compact")
        self.assertGreaterEqual(strategy.confidence, 0.75)
        self.assertTrue(strategy.reasons)

    def test_prompt_strategy_distinguishes_implementation_and_document_tasks(self):
        implementation = route_prompt_strategy(
            raw_prompt="请修复后端接口报错，修改代码后运行 pytest 验证",
            requested_mode="professional",
            resolved_mode="professional",
            task_type="engineering_task",
            parsed_requirement=parse_requirement_fallback("请修复后端接口报错，修改代码后运行 pytest 验证", "professional", "engineering_task"),
        )
        document = route_prompt_strategy(
            raw_prompt="请根据 Word 模板整理报告，保持编号和原格式，输出 Markdown",
            requested_mode="professional",
            resolved_mode="professional",
            task_type="document_task",
            parsed_requirement=parse_requirement_fallback("请根据 Word 模板整理报告，保持编号和原格式，输出 Markdown", "professional", "document_task"),
        )

        self.assertEqual(implementation.task_type, "engineering_implementation")
        self.assertEqual(implementation.task_adapter, "engineering_implementation")
        self.assertEqual(document.task_type, "document_task")
        self.assertEqual(document.task_adapter, "document_task")

    def test_prompt_strategy_uses_compact_professional_shape_for_short_inputs(self):
        raw_prompt = "帮我设计一个浏览器扩展版提示词优化工具，支持读取网页输入框并给出是否覆盖原提示词的选择。"
        parsed = parse_requirement_fallback(raw_prompt, "professional", "engineering_task")

        strategy = route_prompt_strategy(
            raw_prompt=raw_prompt,
            requested_mode="professional",
            resolved_mode="professional",
            task_type="engineering_task",
            parsed_requirement=parsed,
        )

        self.assertEqual(strategy.mode, "professional")
        self.assertEqual(strategy.output_shape, "markdown_task_spec_compact")
        self.assertIn("短输入专业改写使用紧凑结构", " ".join(strategy.reasons))

    def test_professional_prompt_contains_compact_output_contract(self):
        result = build_prompt_result(
            raw_prompt="帮我设计一个浏览器扩展版提示词优化工具。",
            requested_mode="professional",
            resolved_mode="professional",
            task_type="engineering_implementation",
            model="Mock",
            task_adapter="engineering_implementation",
            output_shape="markdown_task_spec_compact",
            routing_reasons=["短输入专业改写使用紧凑结构"],
        )

        system_content = result.messages[0]["content"]
        user_content = result.messages[1]["content"]
        self.assertIn("markdown_task_spec_compact", user_content)
        self.assertIn("任务目标", system_content)
        self.assertIn("执行要求", system_content)
        self.assertIn("输出要求", system_content)
        self.assertIn("约束条件", system_content)
        self.assertIn("不要默认展开为六段大模板", system_content)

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
        self.assertIn("task_adapter", result.selected_templates)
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
        self.assertIsInstance(response.parsed_requirement, ParsedRequirement)
        self.assertTrue(response.parsed_requirement.required_actions)

    def test_debug_messages_exposes_strategy_and_task_adapter_template(self):
        request = OptimizeRequest(
            raw_prompt=(
                r"分析 E:\Github\prompt-optimizer-develop 如何控制 Markdown 输出，"
                "并评估这套机制是否可以被当前项目借鉴。"
            ),
            mode="professional",
        )

        response = debug_messages(request)
        system_content = response.messages[0]["content"]

        self.assertEqual(response.resolved_mode, "professional")
        self.assertEqual(response.task_type, "engineering_analysis")
        self.assertEqual(response.selected_templates["task_adapter"], "tasks/engineering_analysis.md")
        self.assertIn("Task Adapter Prompt", system_content)
        self.assertIn("输出格式识别", system_content)
        self.assertIn("关键实现环节", system_content)
        self.assertIn("可借鉴性评估", system_content)

    def test_debug_messages_warnings_cover_alias_manual_and_suspicious_inputs(self):
        alias_response = debug_messages(OptimizeRequest(raw_prompt="帮我优化需求", mode="codex"))
        manual_response = debug_messages(OptimizeRequest(raw_prompt="给代码函数补充注释", mode="professional"))
        document_response = debug_messages(OptimizeRequest(raw_prompt="帮我优化这个报告内容，让它更正式", mode="basic"))
        git_response = debug_messages(OptimizeRequest(raw_prompt="请说明 merge 到 main 分支的提交策略", mode="basic"))

        self.assertIn("alias codex 已解析为 professional", " ".join(alias_response.warnings))
        self.assertIn("手动 mode 只锁定优化深度，task_type 仍按输入识别", " ".join(manual_response.warnings))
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
        self.assertIn("不得因为一段式或轻量改写而删除用户已经给出的具体信息", basic_content)
        self.assertIn("必须保留用户原文中的文件路径、专有术语、章节位置、操作步骤、硬性约束和原文句子", basic_content)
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

    def test_build_messages_includes_output_contract_and_original_prompt_evidence_json(self):
        messages = build_messages('请保留路径 C:\\Reports\\Q2.docx 和变量 {{tone}}', "professional", "document_task")
        system_content = messages[0]["content"]
        user_content = messages[1]["content"]

        self.assertIn("外层响应必须是 JSON", system_content)
        self.assertIn("optimized_prompt 内部内容可以使用 Markdown", system_content)
        self.assertNotIn("不要返回 Markdown", system_content)
        self.assertIn("Original Prompt Evidence JSON", user_content)
        match = re.search(r"## Original Prompt Evidence JSON\n```json\n(?P<evidence>.*?)\n```", user_content, re.S)
        self.assertIsNotNone(match)
        evidence = json.loads(match.group("evidence"))
        self.assertEqual(evidence["original_prompt"], '请保留路径 C:\\Reports\\Q2.docx 和变量 {{tone}}')


if __name__ == "__main__":
    unittest.main()
