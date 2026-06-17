import json
import os
import re
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.api.optimize import debug_messages, optimize
from app.schemas.optimize_schema import Clarification, OptimizeRequest
from app.services.llm_client import (
    LLMClientError,
    build_messages,
    build_prompt_result,
    generate_llm_result,
    generate_mock_result,
)
from app.services.mode_detector import ManualModeDetector
from app.services.prompt_templates import load_prompt_template, load_user_runtime_prompt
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
            with patch("app.services.prompt_optimizer.generate_llm_result") as generate_result:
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
