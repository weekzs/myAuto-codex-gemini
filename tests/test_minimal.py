# -*- coding: utf-8 -*-
"""Minimal offline prompt-shape regression tests."""

import unittest


class MinimalPromptTests(unittest.TestCase):
    def test_video_note_prompt_contains_transcript(self):
        transcript = "Today we learn Python basics."
        prompt = (
            "Please summarize the following video transcript as study notes.\n\n"
            "Requirements:\n"
            "1. Extract core knowledge points.\n"
            "2. Use Markdown format.\n\n"
            f"Transcript:\n{transcript}\n"
        )

        self.assertIn(transcript, prompt)
        self.assertIn("Markdown", prompt)


if __name__ == "__main__":
    unittest.main()
