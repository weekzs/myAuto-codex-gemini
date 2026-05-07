import shutil
import unittest
import uuid
from pathlib import Path

from src.screenshot.video_screenshotter import VideoScreenshotter


class VideoScreenshotterTests(unittest.TestCase):
    def setUp(self):
        self.test_root = Path(__file__).resolve().parent / "_tmp"
        self.test_root.mkdir(parents=True, exist_ok=True)
        self.temp_dir = self.test_root / f"screenshot_{uuid.uuid4().hex}"
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_normalize_timestamp_accepts_common_formats(self):
        self.assertEqual(VideoScreenshotter._normalize_timestamp("83"), "00:01:23")
        self.assertEqual(VideoScreenshotter._normalize_timestamp("01:23"), "00:01:23")
        self.assertEqual(
            VideoScreenshotter._normalize_timestamp("00:01:23,500"),
            "00:01:23.5",
        )

    def test_missing_video_returns_error_and_logs_callback(self):
        screenshotter = VideoScreenshotter(ffmpeg_path="ffmpeg")
        messages = []
        captured = screenshotter.capture_screenshots(
            video_path=str(self.temp_dir / "missing.mp4"),
            timestamps=[{"timestamp": "00:00:01", "description": "测试"}],
            output_dir=str(self.temp_dir / "images"),
            log_callback=messages.append,
        )
        self.assertEqual(captured, [])
        self.assertTrue(screenshotter.last_errors)
        self.assertIn("视频文件不存在", screenshotter.last_errors[-1])
        self.assertTrue(any("视频文件不存在" in msg for msg in messages))


if __name__ == "__main__":
    unittest.main()
