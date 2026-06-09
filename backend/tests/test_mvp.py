import unittest

from app.schemas.optimize_schema import OptimizeRequest
from app.services.prompt_optimizer import optimize_prompt
from app.services.task_classifier import classify_task


class PromptClarifierMvpTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
