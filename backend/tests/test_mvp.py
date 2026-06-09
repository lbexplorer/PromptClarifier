import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.api.optimize import optimize
from app.schemas.optimize_schema import OptimizeRequest
from app.services.llm_client import LLMClientError, generate_llm_result, generate_mock_result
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

        self.assertEqual(response.task_type, "simple_task")
        self.assertTrue(response.optimized_prompt)
        self.assertTrue(response.clarification.confirmed)
        self.assertIn("【优化后提示词】", response.full_text)
        self.assertIn("【需求澄清】", response.full_text)

    def test_structured_mode_overrides_auto_classification(self):
        request = OptimizeRequest(raw_prompt="帮我写一段说明", mode="structured")

        response = optimize_prompt(request)

        self.assertEqual(response.task_type, "structured_task")
        self.assertIn("任务目标", response.optimized_prompt)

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

    def test_llm_client_routes_structured_tasks_to_pro_model_when_enabled(self):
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
                    mode="structured",
                    task_type="structured_task",
                )

        request_body = send_request.call_args.args[1]
        self.assertEqual(request_body["model"], "pro-model")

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


if __name__ == "__main__":
    unittest.main()
