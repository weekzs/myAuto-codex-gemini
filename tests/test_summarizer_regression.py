import unittest
import shutil
import uuid
from pathlib import Path
from types import SimpleNamespace

import src.summarizer.ai_summarizer as ai_summarizer_module
from src.summarizer.ai_summarizer import AISummarizer


class StubSettings:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.output_dir = data_dir / "output"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.api_key = "test-key"
        self.api_base_url = "https://example.com/v1"
        self.model = "deepseek-chat"
        self.temperature = 0.3
        self.note_detail_level = "detailed"
        self._config = {
            "chunk_size": 10000,
            "auto_optimize_long_content": True,
            "auto_chunk_summary": False,
            "auto_continue_summary": True,
            "continuation_rounds": 1,
            "api_overload_retries": 2,
            "api_overload_retry_delay": 0,
            "max_concurrent_ai": 2,
            "custom_prompt": "",
            "use_custom_only": False,
            "note_include_solutions": False,
            "preset_prompt_key": "详细笔记（推荐）",
            "enable_video_timestamps": False,
            "max_tokens": 0,
        }

    def get(self, key, default=None):
        return self._config.get(key, default)

    def get_summary_prompt(self):
        return "请将以下文本整理成学习笔记：\n{text}"


class FakeResponse:
    def __init__(
        self,
        content: str,
        finish_reason: str = "stop",
        total_tokens: int = 0,
    ):
        self.choices = [
            SimpleNamespace(
                message=SimpleNamespace(content=content),
                finish_reason=finish_reason,
            )
        ]
        self.usage = SimpleNamespace(total_tokens=total_tokens)


class FakeCompletions:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if not self._responses:
            raise AssertionError("No fake responses left")
        response = self._responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


class FakeAPIStatusError(Exception):
    def __init__(self, status_code: int, body):
        super().__init__(f"Error code: {status_code}")
        self.status_code = status_code
        self.body = body
        self.message = ""


class SummarizerRegressionTests(unittest.TestCase):
    def setUp(self):
        self.test_root = Path(__file__).resolve().parent / "_tmp"
        self.test_root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.test_root / f"case_{uuid.uuid4().hex}"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        settings = StubSettings(self.temp_dir)
        self.summarizer = AISummarizer(settings)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_finish_reason_length_triggers_continuation(self):
        self.assertTrue(
            self.summarizer._should_request_continuation(
                "这一段内容表面上看是完整的。",
                finish_reason="length",
            )
        )

    def test_image_budget_increases_when_screenshots_increase(self):
        base_budget = self.summarizer._get_safe_max_tokens(
            "短文本",
            image_mode=True,
            image_count=0,
        )
        boosted_budget = self.summarizer._get_safe_max_tokens(
            "短文本",
            image_mode=True,
            image_count=8,
        )
        self.assertGreater(boosted_budget, base_budget)

    def test_overload_retry_logs_and_recovers(self):
        logs = []
        original_api_status_error = ai_summarizer_module.openai.APIStatusError
        ai_summarizer_module.openai.APIStatusError = FakeAPIStatusError
        try:
            self.summarizer.client = FakeClient(
                [
                    FakeAPIStatusError(
                        529,
                        {
                            "type": "error",
                            "error": {
                                "type": "overloaded_error",
                                "message": "server cluster is currently under high load",
                                "http_code": "529",
                            },
                        },
                    ),
                    FakeResponse("重试成功", finish_reason="stop", total_tokens=10),
                ]
            )
            response = self.summarizer._chat_completion_with_retry(
                "截图分析",
                log_callback=logs.append,
                model="deepseek-chat",
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=5,
            )
        finally:
            ai_summarizer_module.openai.APIStatusError = original_api_status_error

        self.assertEqual(response.choices[0].message.content, "重试成功")
        self.assertEqual(len(self.summarizer.client.chat.completions.calls), 2)
        self.assertTrue(any("自动重试" in msg for msg in logs))
        self.assertTrue(any("服务已恢复" in msg for msg in logs))

    def test_clean_model_output_removes_think_and_supplementary_images(self):
        cleaned = self.summarizer._clean_model_output(
            "<think>这里是不该展示给用户的推理</think>\n"
            "# 标题\n\n"
            "正文内容。\n\n"
            "## 补充图示\n\n"
            "![测试图](images/001.png)\n"
        )
        self.assertNotIn("<think>", cleaned)
        self.assertNotIn("这里是不该展示给用户的推理", cleaned)
        self.assertNotIn("补充图示", cleaned)
        self.assertIn("# 标题", cleaned)

    def test_single_image_note_continues_when_api_stops_on_length(self):
        self.summarizer.client = FakeClient(
            [
                FakeResponse(
                    "<think>先分析字幕结构</think>\n"
                    "# 标题\n\n## 内容概述\n第一部分写完了。",
                    finish_reason="length",
                    total_tokens=1200,
                ),
                FakeResponse(
                    "## 总结\n这里是自动续写补上的收尾内容。",
                    finish_reason="stop",
                    total_tokens=200,
                ),
            ]
        )

        result = self.summarizer.summarize_with_images(
            text="这是一段测试字幕，用来验证图文笔记被 length 截断时会自动续写。",
            title="测试标题",
            image_info=[
                {
                    "timestamp": "00:00:05",
                    "description": "测试画面",
                    "filename": "001.png",
                }
            ],
            images_folder_name="images",
            video_url="",
        )

        self.assertTrue(result["success"])
        self.assertIn("## 总结", result["summary"])
        self.assertNotIn("<think>", result["summary"])
        self.assertNotIn("补充图示", result["summary"])
        self.assertEqual(len(self.summarizer.client.chat.completions.calls), 2)


if __name__ == "__main__":
    unittest.main()
