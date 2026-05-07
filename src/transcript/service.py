"""Unified transcript acquisition for URL and local video workflows."""

from __future__ import annotations

import html
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Optional
from urllib.request import Request, urlopen

try:
    import yt_dlp
except Exception:
    yt_dlp = None


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str


@dataclass
class TranscriptBundle:
    title: str
    plain_text: str
    txt_path: Optional[Path] = None
    srt_path: Optional[Path] = None
    video_path: Optional[Path] = None
    source_url: str = ""
    provider: str = ""
    duration: int = 0
    audio_path: Optional[Path] = None


class TranscriptService:
    """Acquire plain text or timestamped transcripts behind one interface."""

    DEFAULT_LANGUAGE_PRIORITY = (
        "zh-Hans",
        "zh-CN",
        "zh",
        "zh-Hant",
        "zh-TW",
        "en",
    )
    EXT_PRIORITY = ("srt", "vtt", "json3", "srv3", "ttml", "xml")

    def __init__(
        self,
        settings,
        downloader,
        run_subprocess: Optional[Callable[..., subprocess.CompletedProcess]] = None,
        ffmpeg_resolver: Optional[Callable[[], str]] = None,
        set_active_asr: Optional[Callable[[Any], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        asr_factory: Optional[Callable[..., Any]] = None,
    ):
        self.settings = settings
        self.downloader = downloader
        self.run_subprocess = run_subprocess
        self.ffmpeg_resolver = ffmpeg_resolver
        self.set_active_asr = set_active_asr
        self.log_callback = log_callback
        self.asr_factory = asr_factory

    def request_stop(self):
        active_asr = getattr(self, "_active_asr", None)
        if active_asr is not None:
            try:
                active_asr.request_stop()
            except Exception:
                pass

    def acquire(
        self,
        source_type: str,
        url: str = "",
        video_path: Optional[Path] = None,
        title: str = "",
        need_timestamps: bool = False,
        noplaylist: Optional[bool] = True,
        playlist_items: Optional[str] = None,
        progress_hook=None,
        stop_callback=None,
    ) -> TranscriptBundle:
        """Acquire a transcript from a supported source."""
        if source_type == "url":
            return self._acquire_url(
                url=url,
                title=title,
                need_timestamps=need_timestamps,
                noplaylist=noplaylist,
                playlist_items=playlist_items,
                progress_hook=progress_hook,
                stop_callback=stop_callback,
            )
        if source_type == "video":
            if video_path is None:
                raise ValueError("video_path is required for local video transcripts")
            return self._acquire_local_video(
                video_path=Path(video_path),
                need_timestamps=need_timestamps,
                stop_callback=stop_callback,
            )
        raise ValueError(f"Unsupported transcript source type: {source_type}")

    def _acquire_url(
        self,
        url: str,
        title: str,
        need_timestamps: bool,
        noplaylist: Optional[bool],
        playlist_items: Optional[str],
        progress_hook=None,
        stop_callback=None,
    ) -> TranscriptBundle:
        self._ensure_not_stopped(stop_callback)
        subtitle_error = None
        try:
            bundle = self._try_yt_dlp_subtitle(
                url=url,
                title=title,
                need_timestamps=need_timestamps,
                noplaylist=noplaylist,
                playlist_items=playlist_items,
                stop_callback=stop_callback,
            )
            if bundle:
                if need_timestamps:
                    bundle.video_path = self._download_video_for_url(
                        url,
                        playlist_items=playlist_items,
                        noplaylist=True,
                        progress_hook=progress_hook,
                    )
                return bundle
        except Exception as exc:
            subtitle_error = exc
            self._log(f"在线字幕获取失败，回退 ASR: {exc}")

        self._ensure_not_stopped(stop_callback)
        self._log("正在下载音频并使用 ASR 转写...")
        downloaded = self.downloader.download_audio(
            url=url,
            playlist_items=playlist_items,
            noplaylist=noplaylist,
            progress_hook=progress_hook,
        )
        item = self._first_successful_download(downloaded)
        if item is None:
            if subtitle_error:
                raise RuntimeError(f"字幕获取失败，且音频下载也失败: {subtitle_error}")
            raise RuntimeError("音频下载失败，无法生成 transcript")

        audio_path = Path(item.get("file_path"))
        resolved_title = title or item.get("title") or audio_path.stem
        bundle = self._transcribe_audio(
            audio_path=audio_path,
            title=resolved_title,
            need_timestamps=need_timestamps,
            source_url=url,
            provider="asr",
            duration=int(item.get("duration") or 0),
            stop_callback=stop_callback,
        )
        if need_timestamps:
            bundle.video_path = self._download_video_for_url(
                url,
                playlist_items=playlist_items,
                noplaylist=True,
                progress_hook=progress_hook,
            )
        return bundle

    def _acquire_local_video(
        self,
        video_path: Path,
        need_timestamps: bool,
        stop_callback=None,
    ) -> TranscriptBundle:
        self._ensure_not_stopped(stop_callback)
        if not video_path.exists():
            raise FileNotFoundError(f"视频文件不存在: {video_path}")

        audio_path = self.settings.audio_dir / f"{self._sanitize(video_path.stem)}.mp3"
        ffmpeg_bin = self._resolve_ffmpeg()
        cmd = [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-acodec",
            "libmp3lame",
            "-ab",
            "128k",
            str(audio_path),
        ]
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        self._log(f"正在提取音频: {video_path.name}")
        if self.run_subprocess:
            self.run_subprocess(cmd, check=True, **kwargs)
        else:
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)

        bundle = self._transcribe_audio(
            audio_path=audio_path,
            title=video_path.stem,
            need_timestamps=need_timestamps,
            source_url="",
            provider="asr",
            duration=0,
            stop_callback=stop_callback,
        )
        bundle.video_path = video_path
        return bundle

    def _try_yt_dlp_subtitle(
        self,
        url: str,
        title: str,
        need_timestamps: bool,
        noplaylist: Optional[bool],
        playlist_items: Optional[str],
        stop_callback=None,
    ) -> Optional[TranscriptBundle]:
        if yt_dlp is None:
            raise RuntimeError("yt-dlp 未安装，无法直接获取在线字幕")

        info = self._extract_url_info(url, noplaylist=noplaylist, playlist_items=playlist_items)
        entry = self._select_first_info_entry(info)
        if not entry:
            return None

        track = self._select_subtitle_track(entry)
        if not track:
            return None

        self._ensure_not_stopped(stop_callback)
        content = self._load_subtitle_content(track)
        segments = self._parse_subtitle_content(content, track.get("ext", ""))
        if not segments:
            plain_text = self._subtitle_text_fallback(content)
            if not plain_text.strip():
                return None
            segments = [TranscriptSegment(0, 0, plain_text)]

        plain_text = self._segments_to_plain_text(segments)
        if not plain_text.strip():
            return None

        resolved_title = title or entry.get("title") or "online_video"
        txt_path, srt_path = self._write_transcript_files(
            title=resolved_title,
            plain_text=plain_text,
            segments=segments,
            need_timestamps=need_timestamps,
        )
        self._log(f"已获取在线字幕: {resolved_title}")
        return TranscriptBundle(
            title=resolved_title,
            plain_text=plain_text,
            txt_path=txt_path,
            srt_path=srt_path,
            source_url=entry.get("webpage_url") or url,
            provider="yt-dlp-subtitle",
            duration=int(entry.get("duration") or 0),
        )

    def _extract_url_info(
        self,
        url: str,
        noplaylist: Optional[bool],
        playlist_items: Optional[str],
    ) -> dict:
        clean_url = self.downloader.normalize_bilibili_url(url, keep_page=True)
        if hasattr(self.downloader, "_build_ydl_opts"):
            opts = self.downloader._build_ydl_opts(
                source_url=clean_url,
                noplaylist=noplaylist,
                playlist_items=playlist_items,
            )
        else:
            opts = {"quiet": True, "no_warnings": True}
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(clean_url, download=False)
                if isinstance(info, dict) and info.get("entries") is not None:
                    info["entries"] = list(info["entries"])
                return info or {}
        except Exception as exc:
            if hasattr(self.downloader, "_friendly_download_error"):
                raise self.downloader._friendly_download_error(exc) from exc
            raise

    @staticmethod
    def _select_first_info_entry(info: dict) -> dict:
        entries = info.get("entries") if isinstance(info, dict) else None
        if entries:
            for entry in entries:
                if entry:
                    return entry
            return {}
        return info if isinstance(info, dict) else {}

    def _select_subtitle_track(self, info: dict) -> Optional[dict]:
        tracks = []
        for source_rank, source_key in enumerate(("subtitles", "automatic_captions")):
            source = info.get(source_key) or {}
            for lang, formats in source.items():
                if not isinstance(formats, list):
                    continue
                for fmt in formats:
                    if not isinstance(fmt, dict):
                        continue
                    if not fmt.get("url") and not fmt.get("data"):
                        continue
                    track = dict(fmt)
                    track["language"] = lang
                    track["_source_rank"] = source_rank
                    tracks.append(track)

        if not tracks:
            return None

        tracks.sort(key=self._subtitle_track_score)
        return tracks[0]

    def _subtitle_track_score(self, track: dict) -> tuple:
        lang = str(track.get("language") or "").lower()
        ext = str(track.get("ext") or "").lower()
        language_priority = self.settings.get(
            "subtitle_language_priority", self.DEFAULT_LANGUAGE_PRIORITY
        )
        lang_rank = len(language_priority) + 2
        for idx, preferred in enumerate(language_priority):
            preferred_lower = str(preferred).lower()
            if lang == preferred_lower:
                lang_rank = idx
                break
            if preferred_lower == "zh" and lang.startswith("zh"):
                lang_rank = min(lang_rank, idx + 1)
            if preferred_lower == "en" and lang.startswith("en"):
                lang_rank = min(lang_rank, idx + 1)

        try:
            ext_rank = self.EXT_PRIORITY.index(ext)
        except ValueError:
            ext_rank = len(self.EXT_PRIORITY)
        return (int(track.get("_source_rank", 9)), lang_rank, ext_rank)

    def _load_subtitle_content(self, track: dict) -> str:
        if track.get("data"):
            return str(track["data"])

        url = track.get("url")
        if not url:
            return ""

        headers = getattr(self.downloader, "DEFAULT_HEADERS", {}) or {}
        request = Request(url, headers=dict(headers))
        with urlopen(request, timeout=30) as response:
            data = response.read()
        return data.decode("utf-8", errors="replace")

    def _parse_subtitle_content(self, content: str, ext: str) -> list[TranscriptSegment]:
        ext = (ext or "").lower()
        if ext == "json3":
            return self._parse_json3(content)
        if ext == "srt":
            return self._parse_srt(content)
        if ext in ("vtt", "webvtt"):
            return self._parse_vtt(content)

        segments = self._parse_srt(content)
        if segments:
            return segments
        segments = self._parse_vtt(content)
        if segments:
            return segments
        return []

    def _parse_json3(self, content: str) -> list[TranscriptSegment]:
        try:
            payload = json.loads(content)
        except Exception:
            return []
        events = payload.get("events") or []
        segments: list[TranscriptSegment] = []
        for event in events:
            segs = event.get("segs") or []
            text = "".join(str(seg.get("utf8", "")) for seg in segs)
            text = self._clean_subtitle_text(text)
            if not text:
                continue
            start_ms = float(event.get("tStartMs") or 0)
            duration_ms = float(event.get("dDurationMs") or 0)
            segments.append(
                TranscriptSegment(
                    start=start_ms / 1000.0,
                    end=(start_ms + duration_ms) / 1000.0,
                    text=text,
                )
            )
        return self._merge_duplicate_segments(segments)

    def _parse_srt(self, content: str) -> list[TranscriptSegment]:
        blocks = re.split(r"\n\s*\n", content.replace("\r\n", "\n").replace("\r", "\n"))
        segments: list[TranscriptSegment] = []
        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            time_idx = next((i for i, line in enumerate(lines) if "-->" in line), -1)
            if time_idx < 0:
                continue
            start, end = self._parse_time_range(lines[time_idx])
            text = self._clean_subtitle_text(" ".join(lines[time_idx + 1 :]))
            if text:
                segments.append(TranscriptSegment(start=start, end=end, text=text))
        return self._merge_duplicate_segments(segments)

    def _parse_vtt(self, content: str) -> list[TranscriptSegment]:
        cleaned = re.sub(r"^\ufeff?WEBVTT.*?$", "", content, flags=re.MULTILINE)
        cleaned = re.sub(r"(?ms)^NOTE\b.*?(?:\n\s*\n|\Z)", "", cleaned)
        return self._parse_srt(cleaned)

    def _parse_time_range(self, line: str) -> tuple[float, float]:
        left, right = line.split("-->", 1)
        return self._timestamp_to_seconds(left), self._timestamp_to_seconds(right)

    @staticmethod
    def _timestamp_to_seconds(value: str) -> float:
        value = value.strip().split()[0].replace(",", ".")
        parts = value.split(":")
        try:
            if len(parts) == 3:
                hours, minutes, seconds = parts
                return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
            if len(parts) == 2:
                minutes, seconds = parts
                return int(minutes) * 60 + float(seconds)
            return float(value)
        except Exception:
            return 0.0

    @staticmethod
    def _seconds_to_srt_time(seconds: float) -> str:
        seconds = max(0.0, float(seconds or 0))
        whole = int(seconds)
        millis = int(round((seconds - whole) * 1000))
        if millis >= 1000:
            whole += 1
            millis -= 1000
        hours, rem = divmod(whole, 3600)
        minutes, sec = divmod(rem, 60)
        return f"{hours:02}:{minutes:02}:{sec:02},{millis:03}"

    def _segments_to_plain_text(self, segments: Iterable[TranscriptSegment]) -> str:
        lines = []
        previous = ""
        for seg in segments:
            text = self._clean_subtitle_text(seg.text)
            if not text or text == previous:
                continue
            lines.append(text)
            previous = text
        return "\n".join(lines).strip()

    def _segments_to_srt(self, segments: list[TranscriptSegment]) -> str:
        blocks = []
        for idx, seg in enumerate(segments, start=1):
            start = self._seconds_to_srt_time(seg.start)
            end = self._seconds_to_srt_time(seg.end if seg.end > seg.start else seg.start + 2)
            blocks.append(f"{idx}\n{start} --> {end}\n{seg.text.strip()}\n")
        return "\n".join(blocks).strip() + "\n"

    def _subtitle_text_fallback(self, content: str) -> str:
        lines = []
        for raw_line in content.replace("\r\n", "\n").replace("\r", "\n").splitlines():
            line = raw_line.strip()
            if not line or line.isdigit() or "-->" in line:
                continue
            if line.upper().startswith("WEBVTT") or line.startswith(("NOTE", "STYLE")):
                continue
            text = self._clean_subtitle_text(line)
            if text:
                lines.append(text)
        return "\n".join(lines)

    def _merge_duplicate_segments(
        self, segments: list[TranscriptSegment]
    ) -> list[TranscriptSegment]:
        merged: list[TranscriptSegment] = []
        previous_text = ""
        for seg in segments:
            text = self._clean_subtitle_text(seg.text)
            if not text or text == previous_text:
                continue
            merged.append(TranscriptSegment(seg.start, seg.end, text))
            previous_text = text
        return merged

    @staticmethod
    def _clean_subtitle_text(text: str) -> str:
        text = html.unescape(text or "")
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"\{\\.*?\}", "", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _transcribe_audio(
        self,
        audio_path: Path,
        title: str,
        need_timestamps: bool,
        source_url: str,
        provider: str,
        duration: int,
        stop_callback=None,
    ) -> TranscriptBundle:
        self._ensure_not_stopped(stop_callback)
        asr = self._create_asr(audio_path, stop_callback=stop_callback)
        self._active_asr = asr
        if self.set_active_asr:
            self.set_active_asr(asr)
        try:
            asr_data = asr.run()
        finally:
            self._active_asr = None
            if self.set_active_asr:
                self.set_active_asr(None)

        self._ensure_not_stopped(stop_callback)
        plain_text = asr_data.to_txt().strip()
        if not plain_text:
            raise RuntimeError(f"ASR 结果为空: {title}")

        txt_path = self._write_txt(title, plain_text)
        srt_path = None
        if need_timestamps:
            srt_path = self._transcript_path(title, ".srt")
            asr_data.to_srt(save_path=str(srt_path))

        return TranscriptBundle(
            title=title,
            plain_text=plain_text,
            txt_path=txt_path,
            srt_path=srt_path,
            source_url=source_url,
            provider=provider,
            duration=duration,
            audio_path=audio_path,
        )

    def _create_asr(self, audio_path: Path, stop_callback=None):
        if self.asr_factory:
            return self.asr_factory(
                str(audio_path),
                use_cache=True,
                cache_dir=str(self.settings.asr_cache_dir),
                stop_callback=stop_callback,
            )
        from src.asr.bcut_asr import BcutASR

        return BcutASR(
            str(audio_path),
            use_cache=True,
            cache_dir=str(self.settings.asr_cache_dir),
            stop_callback=stop_callback,
        )

    def _write_transcript_files(
        self,
        title: str,
        plain_text: str,
        segments: list[TranscriptSegment],
        need_timestamps: bool,
    ) -> tuple[Path, Optional[Path]]:
        txt_path = self._write_txt(title, plain_text)
        srt_path = None
        if need_timestamps:
            srt_path = self._transcript_path(title, ".srt")
            srt_path.write_text(self._segments_to_srt(segments), encoding="utf-8")
        return txt_path, srt_path

    def _write_txt(self, title: str, plain_text: str) -> Path:
        txt_path = self._transcript_path(title, ".txt")
        txt_path.write_text(plain_text.strip() + "\n", encoding="utf-8")
        return txt_path

    def _transcript_path(self, title: str, suffix: str) -> Path:
        self.settings.subtitles_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        stem = f"{self._sanitize(title)}_{stamp}"
        path = self.settings.subtitles_dir / f"{stem}{suffix}"
        if not path.exists():
            return path
        for counter in range(2, 1000):
            candidate = self.settings.subtitles_dir / f"{stem}_{counter}{suffix}"
            if not candidate.exists():
                return candidate
        return self.settings.subtitles_dir / f"{stem}_{time.time_ns()}{suffix}"

    def _download_video_for_url(
        self,
        url: str,
        playlist_items: Optional[str],
        noplaylist: bool,
        progress_hook=None,
    ) -> Optional[Path]:
        self._log("图文笔记需要视频画面，正在准备截图视频...")
        videos = self.downloader.download_video(
            url=url,
            quality=self.settings.video_quality,
            playlist_items=playlist_items,
            noplaylist=noplaylist,
            progress_hook=progress_hook,
        )
        item = self._first_successful_download(videos)
        if not item:
            return None
        path = Path(item.get("file_path"))
        return path if path.exists() else None

    @staticmethod
    def _first_successful_download(items) -> Optional[dict]:
        for item in items or []:
            if item and not item.get("error") and item.get("file_path"):
                return item
        return None

    def _resolve_ffmpeg(self) -> str:
        if self.ffmpeg_resolver:
            resolved = self.ffmpeg_resolver()
            if resolved:
                return resolved
        return "ffmpeg"

    @staticmethod
    def _ensure_not_stopped(stop_callback=None):
        if callable(stop_callback) and stop_callback():
            raise RuntimeError("Processing stopped")

    @staticmethod
    def _sanitize(name: str) -> str:
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(name or "")).strip().strip(".")
        return safe or "untitled"

    def _log(self, message: str):
        if self.log_callback:
            try:
                self.log_callback(message)
            except Exception:
                pass
