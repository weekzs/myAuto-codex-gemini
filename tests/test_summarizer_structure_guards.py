import sys
import tempfile
import types
import unittest
from pathlib import Path


fake_openai = types.ModuleType("openai")
fake_openai.OpenAI = object
fake_openai.APIConnectionError = type("APIConnectionError", (Exception,), {})
fake_openai.RateLimitError = type("RateLimitError", (Exception,), {})
fake_openai.APIStatusError = type("APIStatusError", (Exception,), {})
sys.modules.setdefault("openai", fake_openai)

fake_dotenv = types.ModuleType("dotenv")
fake_dotenv.load_dotenv = lambda *args, **kwargs: None
sys.modules.setdefault("dotenv", fake_dotenv)

from src.summarizer.ai_summarizer import AISummarizer


class StubSettings:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.output_dir = data_dir / "output"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.note_detail_level = "standard"
        self.model = "fake-model"
        self.temperature = 0.3
        self.api_key = ""
        self.api_base_url = ""
        self._config = {}

    def get(self, key, default=None):
        return self._config.get(key, default)

    def get_summary_prompt(self):
        return "{text}"


class SummarizerStructureGuardTest(unittest.TestCase):
    def test_clean_chunk_artifacts_removes_visible_segment_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            summarizer = AISummarizer(StubSettings(Path(tmp)))
            cleaned = summarizer._clean_chunk_artifacts(
                "# 主题\n\n"
                "## 分段摘要 1\n"
                "这里是有效内容。\n\n"
                "### 第 2/3 段：局部标题\n"
                "这里也是有效内容。\n\n"
                "> 当前分段来自长视频切片。\n"
            )

        self.assertNotIn("分段摘要", cleaned)
        self.assertNotIn("第 2/3 段", cleaned)
        self.assertNotIn("当前分段", cleaned)
        self.assertIn("这里是有效内容", cleaned)
        self.assertIn("这里也是有效内容", cleaned)

    def test_dynamic_structure_brief_blocks_unrelated_code_and_math_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            summarizer = AISummarizer(StubSettings(Path(tmp)))
            brief = summarizer._build_dynamic_structure_brief(
                "这期内容围绕诗歌意象、人物命运、历史语境和情感表达展开，重点分析文本如何形成审美张力。"
            )

        self.assertIn("不要生成代码块", brief)
        self.assertIn("不要硬塞公式", brief)


if __name__ == "__main__":
    unittest.main()
