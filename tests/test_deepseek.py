# -*- coding: utf-8 -*-
"""Optional live DeepSeek/OpenAI-compatible API smoke test.

This test is skipped by default so local/CI test discovery never leaks secrets or
waits on a real network call. To run it intentionally, set both:

  RUN_DEEPSEEK_INTEGRATION_TESTS=1
  DEEPSEEK_API_KEY=<your key>
"""

import os
import unittest

from openai import OpenAI


@unittest.skipUnless(
    os.environ.get("RUN_DEEPSEEK_INTEGRATION_TESTS") == "1"
    and bool(os.environ.get("DEEPSEEK_API_KEY")),
    "Set RUN_DEEPSEEK_INTEGRATION_TESTS=1 and DEEPSEEK_API_KEY to run live API smoke test.",
)
class DeepSeekIntegrationTests(unittest.TestCase):
    def test_chat_completion_smoke(self):
        client = OpenAI(
            api_key=os.environ["DEEPSEEK_API_KEY"],
            base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        )

        response = client.chat.completions.create(
            model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            messages=[
                {"role": "system", "content": "You are a helpful assistant."},
                {"role": "user", "content": "Reply with exactly: ok"},
            ],
            max_tokens=10,
            timeout=30,
        )

        self.assertTrue(response.choices)
        self.assertTrue(response.choices[0].message.content.strip())


if __name__ == "__main__":
    unittest.main()
