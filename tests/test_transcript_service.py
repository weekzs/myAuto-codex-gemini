import subprocess
import tempfile
import unittest
from pathlib import Path

import src.transcript.service as service_mod
from src.transcript.service import TranscriptService


class FakeSettings:
    def __init__(self, root: Path):
        self.root = root
        self.audio_dir = root / "audio"
        self.subtitles_dir = root / "subtitles"
        self.asr_cache_dir = root / "asr_cache"
        self.video_quality = "720p"
        self._config = {}
        for path in (self.audio_dir, self.subtitles_dir, self.asr_cache_dir):
            path.mkdir(parents=True, exist_ok=True)

    def get(self, key, default=None):
        return self._config.get(key, default)


class FakeDownloader:
    DEFAULT_HEADERS = {}

    def __init__(self, root: Path):
        self.root = root
        self.audio_calls = 0
        self.video_calls = 0

    @staticmethod
    def normalize_bilibili_url(url, keep_page=True):
        return url

    @staticmethod
    def _build_ydl_opts(**overrides):
        return {key: value for key, value in overrides.items() if value is not None}

    def download_audio(self, **kwargs):
        self.audio_calls += 1
        audio_path = self.root / "audio" / "fallback.mp3"
        audio_path.parent.mkdir(parents=True, exist_ok=True)
        audio_path.write_bytes(b"audio")
        return [
            {
                "file_path": audio_path,
                "title": "Fallback Title",
                "duration": 12,
            }
        ]

    def download_video(self, **kwargs):
        self.video_calls += 1
        video_path = self.root / "video.mp4"
        video_path.write_bytes(b"video")
        return [{"file_path": video_path, "title": "Video"}]


class FakeASRData:
    def to_txt(self):
        return "ASR transcript line one\nASR transcript line two"

    def to_srt(self, save_path):
        Path(save_path).write_text(
            "1\n00:00:00,000 --> 00:00:02,000\nASR transcript line one\n",
            encoding="utf-8",
        )


class FakeASR:
    def __init__(self, *args, **kwargs):
        self.stopped = False

    def run(self):
        return FakeASRData()

    def request_stop(self):
        self.stopped = True


class FakeYoutubeDL:
    info = {}

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def extract_info(self, url, download=False):
        return dict(self.info)


class FakeYtDlpModule:
    YoutubeDL = FakeYoutubeDL


class TranscriptServiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.settings = FakeSettings(self.root)
        self.downloader = FakeDownloader(self.root)
        self.old_yt_dlp = service_mod.yt_dlp
        service_mod.yt_dlp = FakeYtDlpModule

    def tearDown(self):
        service_mod.yt_dlp = self.old_yt_dlp
        self.tmp.cleanup()

    def make_service(self, run_subprocess=None):
        return TranscriptService(
            settings=self.settings,
            downloader=self.downloader,
            run_subprocess=run_subprocess,
            asr_factory=lambda *args, **kwargs: FakeASR(*args, **kwargs),
        )

    def test_url_subtitle_success_skips_asr_and_writes_txt_only(self):
        FakeYoutubeDL.info = {
            "title": "Online Subtitle",
            "duration": 20,
            "webpage_url": "https://example.test/video",
            "subtitles": {
                "zh": [
                    {
                        "ext": "vtt",
                        "data": (
                            "WEBVTT\n\n"
                            "00:00:00.000 --> 00:00:01.000\n你好\n\n"
                            "00:00:01.000 --> 00:00:03.000\n世界\n"
                        ),
                    }
                ]
            },
        }

        bundle = self.make_service().acquire(
            "url",
            url="https://example.test/video",
            need_timestamps=False,
        )

        self.assertEqual(bundle.provider, "yt-dlp-subtitle")
        self.assertEqual(self.downloader.audio_calls, 0)
        self.assertEqual(bundle.plain_text, "你好\n世界")
        self.assertIsNotNone(bundle.txt_path)
        self.assertTrue(bundle.txt_path.exists())
        self.assertIsNone(bundle.srt_path)

    def test_url_without_subtitle_falls_back_to_asr(self):
        FakeYoutubeDL.info = {
            "title": "No Subtitle",
            "duration": 12,
            "subtitles": {},
            "automatic_captions": {},
        }

        bundle = self.make_service().acquire(
            "url",
            url="https://example.test/no-subtitle",
            need_timestamps=False,
        )

        self.assertEqual(bundle.provider, "asr")
        self.assertEqual(self.downloader.audio_calls, 1)
        self.assertIn("ASR transcript", bundle.plain_text)
        self.assertTrue(bundle.txt_path.exists())
        self.assertIsNone(bundle.srt_path)

    def test_local_video_plain_note_writes_txt_without_srt(self):
        video_path = self.root / "local.mp4"
        video_path.write_bytes(b"video")
        calls = []

        def fake_run(cmd, check=False, **kwargs):
            calls.append(cmd)
            Path(cmd[-1]).write_bytes(b"audio")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        bundle = self.make_service(run_subprocess=fake_run).acquire(
            "video",
            video_path=video_path,
            need_timestamps=False,
        )

        self.assertEqual(len(calls), 1)
        self.assertTrue(bundle.txt_path.exists())
        self.assertIsNone(bundle.srt_path)
        self.assertEqual(bundle.video_path, video_path)

    def test_local_video_image_note_writes_srt(self):
        video_path = self.root / "image-note.mp4"
        video_path.write_bytes(b"video")

        def fake_run(cmd, check=False, **kwargs):
            Path(cmd[-1]).write_bytes(b"audio")
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        bundle = self.make_service(run_subprocess=fake_run).acquire(
            "video",
            video_path=video_path,
            need_timestamps=True,
        )

        self.assertTrue(bundle.txt_path.exists())
        self.assertIsNotNone(bundle.srt_path)
        self.assertTrue(bundle.srt_path.exists())
        self.assertEqual(bundle.video_path, video_path)


if __name__ == "__main__":
    unittest.main()
