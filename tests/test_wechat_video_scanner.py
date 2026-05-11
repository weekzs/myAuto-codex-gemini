import tempfile
import unittest
from pathlib import Path

from src.config.settings import Settings
from src.wechat.video_scanner import scan_wechat_videos


class WeChatVideoScannerTest(unittest.TestCase):
    def test_scans_supported_video_files_newest_first(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            old_video = root / "old.mp4"
            new_video = root / "nested" / "new.mov"
            ignored = root / "note.txt"
            new_video.parent.mkdir()
            old_video.write_bytes(b"old")
            new_video.write_bytes(b"new")
            ignored.write_text("not a video", encoding="utf-8")
            old_mtime = 1000
            new_mtime = 2000
            old_video.touch()
            new_video.touch()
            import os

            os.utime(old_video, (old_mtime, old_mtime))
            os.utime(new_video, (new_mtime, new_mtime))

            items = scan_wechat_videos(root)

            self.assertEqual([item.name for item in items], ["new.mov", "old.mp4"])
            self.assertTrue(all(item.signature for item in items))

    def test_settings_tracks_processed_wechat_video_signatures(self):
        settings = Settings.__new__(Settings)
        settings._config = {"wechat_processed_files": ["a"]}

        settings.mark_wechat_processed(["b", "a", ""])

        self.assertEqual(settings.get_wechat_processed_files(), {"a", "b"})


if __name__ == "__main__":
    unittest.main()
