"""
Business logic controller using Qt signals/slots.

The UI still calls the same public entry points, but URL and local-video
processing now share one transcript acquisition path before note generation.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QObject, pyqtSignal

from src.downloader.bili_downloader import BiliDownloader
from src.summarizer.html_exporter import write_note_outputs
from src.transcript import TranscriptBundle, TranscriptService


class VideoProcessController(QObject):
    """Controller for video processing workflow."""

    progress_updated = pyqtSignal(float, str)
    log_message = pyqtSignal(str)

    processing_started = pyqtSignal()
    processing_finished = pyqtSignal(list)
    processing_stopped = pyqtSignal(list)
    processing_error = pyqtSignal(str)

    SCOPE_CURRENT = "仅当前单集"
    SCOPE_SMART = "智能识别"
    SCOPE_ALL = "全部分集"
    SCOPE_CUSTOM = "自定义选集"

    def __init__(self, settings, summarizer, downloader, screenshotter):
        super().__init__()
        self.settings = settings
        self.summarizer = summarizer
        self.downloader = downloader
        self.screenshotter = screenshotter
        self._should_stop = False
        self._active_processes = set()
        self._process_lock = threading.Lock()
        self._active_asr = None
        self.transcript_service = self._create_transcript_service()

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------

    def stop_processing(self):
        self._should_stop = True
        self.log_message.emit("正在停止任务...")
        for target in (self.downloader, self.screenshotter, self.transcript_service):
            for method_name in ("cancel", "request_stop"):
                method = getattr(target, method_name, None)
                if callable(method):
                    try:
                        method()
                    except Exception:
                        pass
        asr = self._active_asr
        if asr is not None:
            try:
                asr.request_stop()
            except Exception:
                pass
        self._kill_active_processes()

    def process_bili_url(
        self,
        url: str,
        scope: str,
        enable_images: bool,
        episode_indices: Optional[list] = None,
    ):
        outputs = []
        try:
            self._prepare_processing(reset_downloader=True)
            scope = scope or self.SCOPE_CURRENT
            self.log_message.emit(f"开始处理链接任务（范围：{scope}）")

            entries = self._resolve_url_entries(url, scope, episode_indices or [])
            total = max(1, len(entries))
            for idx, entry in enumerate(entries, start=1):
                if self._should_stop:
                    self.log_message.emit("任务已取消")
                    break

                title = entry.get("title") or f"视频 {idx}"
                self.log_message.emit(f"[{idx}/{total}] 获取字幕/转写: {title}")
                self.progress_updated.emit(
                    (idx - 1) / total, f"获取 transcript: {title}"
                )

                output = self._process_url_item(entry, idx, total, enable_images)
                if output is not None:
                    outputs.append(output)

            self._finish_processing(outputs)
        except Exception as exc:
            self._handle_processing_exception(exc, outputs)

    def process_subtitle_files(self, subtitle_files: List[Path]):
        outputs = []
        try:
            self._prepare_processing(reset_downloader=False)
            self.log_message.emit(f"开始处理本地字幕，共 {len(subtitle_files)} 个")

            total = max(1, len(subtitle_files))
            for idx, subtitle_path in enumerate(subtitle_files, start=1):
                if self._should_stop:
                    self.log_message.emit("任务已取消")
                    break

                subtitle_path = Path(subtitle_path)
                self.progress_updated.emit(
                    (idx - 1) / total, f"处理字幕: {subtitle_path.name}"
                )
                result = self.summarizer.summarize_file(
                    subtitle_path,
                    output_dir=self.settings.output_dir,
                    stop_callback=lambda: self._should_stop,
                    log_callback=lambda msg: self.log_message.emit(msg),
                )

                if self._should_stop:
                    self.log_message.emit("任务已取消")
                    break
                if not result.get("success"):
                    raise RuntimeError(result.get("error") or "字幕总结失败")

                outputs.append(
                    (
                        result.get("output_path"),
                        subtitle_path,
                        None,
                        result.get("output_paths", []),
                    )
                )

            self._finish_processing(outputs)
        except Exception as exc:
            self._handle_processing_exception(exc, outputs)

    def process_video_files(self, video_files: List[Path], enable_images: bool):
        outputs = []
        try:
            self._prepare_processing(reset_downloader=False)
            self.log_message.emit(f"开始处理本地视频，共 {len(video_files)} 个")

            total = max(1, len(video_files))
            for idx, video_path in enumerate(video_files, start=1):
                if self._should_stop:
                    self.log_message.emit("任务已取消")
                    break

                video_path = Path(video_path)
                self.progress_updated.emit(
                    (idx - 1) / total, f"获取 transcript: {video_path.name}"
                )
                bundle = self.transcript_service.acquire(
                    "video",
                    video_path=video_path,
                    title=video_path.stem,
                    need_timestamps=enable_images,
                    stop_callback=lambda: self._should_stop,
                )
                output = self._process_transcript_bundle(
                    bundle, idx, total, enable_images
                )
                if output is not None:
                    outputs.append(output)

            self._finish_processing(outputs)
        except Exception as exc:
            self._handle_processing_exception(exc, outputs)

    # ------------------------------------------------------------------
    # Transcript and note pipeline
    # ------------------------------------------------------------------

    def _create_transcript_service(self) -> TranscriptService:
        return TranscriptService(
            settings=self.settings,
            downloader=self.downloader,
            run_subprocess=self._run_subprocess,
            ffmpeg_resolver=self._resolve_ffmpeg,
            set_active_asr=self._set_active_asr,
            log_callback=lambda msg: self.log_message.emit(msg),
        )

    def _set_active_asr(self, asr):
        self._active_asr = asr

    def _process_url_item(
        self, entry: Dict[str, Any], idx: int, total: int, enable_images: bool
    ):
        bundle = self.transcript_service.acquire(
            "url",
            url=entry.get("url", ""),
            title=entry.get("title", ""),
            need_timestamps=enable_images,
            noplaylist=entry.get("noplaylist", True),
            playlist_items=entry.get("playlist_items"),
            progress_hook=self._download_progress_hook,
            stop_callback=lambda: self._should_stop,
        )
        return self._process_transcript_bundle(bundle, idx, total, enable_images)

    def _process_transcript_bundle(
        self, bundle: TranscriptBundle, idx: int, total: int, enable_images: bool
    ):
        if self._should_stop:
            return None
        if not bundle.plain_text.strip():
            raise RuntimeError(f"Transcript 结果为空: {bundle.title}")

        title = bundle.title or "untitled"
        base = 0.35 + 0.5 * ((idx - 1) / float(max(1, total)))

        if enable_images:
            image_output = self._try_generate_image_note(bundle, base, total)
            if image_output is not None:
                return image_output

        self.progress_updated.emit(base + 0.35 / float(max(1, total)), f"AI 总结: {title}")
        self.log_message.emit("AI 正在生成纯文本笔记...")
        summary = self.summarizer.summarize(
            bundle.plain_text,
            title=title,
            stop_callback=lambda: self._should_stop,
            log_callback=lambda msg: self.log_message.emit(msg),
        )

        if self._should_stop:
            return None
        if not summary.get("success"):
            raise RuntimeError(summary.get("error") or "AI 总结失败")

        self.progress_updated.emit(base + 0.48 / float(max(1, total)), "写入笔记")
        saved = self._write_summary(title, summary.get("summary", ""))
        return (
            saved["primary_path"],
            bundle.txt_path,
            bundle.audio_path,
            saved["output_paths"],
        )

    def _try_generate_image_note(
        self, bundle: TranscriptBundle, base: float, total: int
    ):
        title = bundle.title or "untitled"
        if not bundle.srt_path or not Path(bundle.srt_path).exists():
            self.log_message.emit("图文笔记需要 SRT 时间轴，当前结果无 SRT，回退纯文本笔记")
            return None
        if not bundle.video_path or not Path(bundle.video_path).exists():
            self.log_message.emit("图文笔记需要视频画面，当前视频不可用，回退纯文本笔记")
            return None

        self.progress_updated.emit(base + 0.22 / float(max(1, total)), f"生成图文笔记: {title}")
        self.log_message.emit("生成图文笔记（含截图）...")
        result = self.summarizer.summarize_file_with_images(
            file_path=Path(bundle.srt_path),
            video_path=Path(bundle.video_path),
            screenshotter=self.screenshotter,
            output_dir=self.settings.output_dir,
            video_url=bundle.source_url,
            log_callback=lambda msg: self.log_message.emit(msg),
            stop_callback=lambda: self._should_stop,
        )

        if self._should_stop:
            return None
        if not result.get("success"):
            self.log_message.emit(
                f"图文笔记生成失败，回退纯文本笔记: {result.get('error')}"
            )
            return None

        out_file = result.get("output_path")
        output_paths = result.get("output_paths") or [out_file]
        self.log_message.emit(
            "图文笔记已保存: "
            + ", ".join(Path(p).name for p in output_paths if p)
        )
        return (out_file, bundle.srt_path, bundle.audio_path, output_paths)

    # ------------------------------------------------------------------
    # URL entry resolution
    # ------------------------------------------------------------------

    def _resolve_url_entries(
        self, url: str, scope: str, episode_indices: List[int]
    ) -> List[Dict[str, Any]]:
        if not url:
            raise ValueError("请输入视频链接")

        if scope == self.SCOPE_CUSTOM:
            if not episode_indices:
                raise ValueError("未选择任何集数，请先选择需要处理的分集")
            clean_url = self._strip_page_param(url)
            self.log_message.emit(f"探测合集信息: {clean_url}")
            self.progress_updated.emit(0.05, "探测合集信息中...")
            probe = self.downloader.extract_info(clean_url, noplaylist=False)
            selected = [
                item
                for item in probe.get("entries", [])
                if item.get("index") in episode_indices
            ]
            if not selected:
                raise RuntimeError("所选集数未找到对应视频，请重新选择")
            self.log_message.emit(
                f"将处理 {len(selected)} 个选定分集: 第 "
                + ", ".join(str(i) for i in sorted(episode_indices))
                + " 集"
            )
            return [self._entry_from_probe(item, url) for item in selected]

        if scope == self.SCOPE_ALL:
            clean_url = self._strip_page_param(url)
            self.log_message.emit(f"探测合集信息: {clean_url}")
            self.progress_updated.emit(0.05, "探测合集信息中...")
            probe = self.downloader.extract_info(clean_url, noplaylist=False)
            entries = probe.get("entries", [])
            if probe.get("total", 0) > 1 and entries:
                self.log_message.emit(
                    f"探测到合集 {probe.get('playlist_title', '')}，共 {len(entries)} 个视频"
                )
                return [self._entry_from_probe(item, url) for item in entries]
            self.log_message.emit("探测结果为单个视频，按单集处理")
            return [self._single_url_entry(url)]

        if scope == self.SCOPE_SMART:
            self.log_message.emit("正在智能识别链接内容...")
            self.progress_updated.emit(0.05, "智能识别链接中...")
            probe = self.downloader.extract_info(url, noplaylist=None)
            entries = probe.get("entries", [])
            if probe.get("total", 0) > 1 and entries:
                self.log_message.emit(f"智能识别到 {len(entries)} 个分集")
                return [self._entry_from_probe(item, url) for item in entries]
            return [self._single_url_entry(url, title=probe.get("playlist_title", ""))]

        return [self._single_url_entry(url)]

    def _entry_from_probe(self, entry: Dict[str, Any], fallback_url: str) -> Dict[str, Any]:
        index = entry.get("index")
        title = entry.get("title") or (f"P{index}" if index else "")
        return {
            "url": entry.get("url") or fallback_url,
            "title": title,
            "playlist_items": None,
            "noplaylist": True,
        }

    def _single_url_entry(self, url: str, title: str = "") -> Dict[str, Any]:
        return {
            "url": url,
            "title": title,
            "playlist_items": "1",
            "noplaylist": True,
        }

    @staticmethod
    def _strip_page_param(url: str) -> str:
        return BiliDownloader.normalize_bilibili_url(url, keep_page=False)

    # ------------------------------------------------------------------
    # Process management
    # ------------------------------------------------------------------

    def _prepare_processing(self, reset_downloader: bool):
        self._should_stop = False
        if reset_downloader:
            try:
                self.downloader.reset_cancel()
            except Exception:
                pass
        try:
            self.screenshotter.reset_stop()
        except Exception:
            pass
        self.processing_started.emit()

    def _finish_processing(self, outputs: List[tuple]):
        if not self._should_stop:
            self.progress_updated.emit(1.0, "已完成")
            self.processing_finished.emit(outputs)
            self.log_message.emit(f"任务完成，共生成 {len(outputs)} 份笔记")
        else:
            self.progress_updated.emit(0.0, "已停止")
            self.processing_stopped.emit(outputs)
            self.log_message.emit("任务已停止")

    def _handle_processing_exception(self, exc: Exception, outputs: List[tuple]):
        if not self._should_stop:
            self.processing_error.emit(str(exc))
        else:
            self.progress_updated.emit(0.0, "已停止")
            self.processing_stopped.emit(outputs)
            self.log_message.emit("任务已停止")

    def _register_process(self, proc):
        with self._process_lock:
            self._active_processes.add(proc)

    def _unregister_process(self, proc):
        with self._process_lock:
            self._active_processes.discard(proc)

    def _kill_active_processes(self):
        with self._process_lock:
            processes = list(self._active_processes)
        for proc in processes:
            try:
                if proc.poll() is None:
                    proc.kill()
            except Exception:
                pass

    def _run_subprocess(self, cmd, timeout=None, check=False, **kwargs):
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        self._register_process(proc)
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            stdout, stderr = proc.communicate()
            raise
        finally:
            self._unregister_process(proc)

        if self._should_stop:
            raise RuntimeError("Processing stopped")
        if check and proc.returncode != 0:
            raise subprocess.CalledProcessError(
                proc.returncode,
                cmd,
                output=stdout,
                stderr=stderr,
            )
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)

    def _download_progress_hook(self, data: Dict[str, Any]):
        status = data.get("status")
        if status == "downloading":
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            if total > 0:
                ratio = max(0.0, min(1.0, downloaded / float(total)))
                speed = data.get("speed") or 0
                speed_mb = speed / 1024.0 / 1024.0 if speed else 0
                eta = data.get("eta")
                eta_text = f" ETA {int(eta)}s" if eta is not None else ""
                self.progress_updated.emit(
                    ratio * 0.3,
                    f"下载中 {ratio * 100:.0f}% {speed_mb:.2f}MB/s{eta_text}",
                )
            else:
                self.progress_updated.emit(0.1, "下载中")
        elif status == "finished":
            self.progress_updated.emit(0.32, "下载完成，准备转写")

    # ------------------------------------------------------------------
    # Output helpers
    # ------------------------------------------------------------------

    def _write_summary(self, title: str, summary_text: str) -> dict:
        # 尝试从 AI 返回的 Markdown 中提取真实标题（H1）
        h1_match = re.search(r"^#\s+(.+)$", summary_text, re.MULTILINE)
        if h1_match:
            ai_title = h1_match.group(1).strip()
            # 清理标题中的大部分 Emoji 和非法路径字符
            ai_title_clean = re.sub(r'[\\/:*?"<>|\x00-\x1F]|[\U00010000-\U0010ffff]', "", ai_title).strip()
            # 如果原始标题太像随机代码（例如本地缓存：a1b2c3d4）或是无标题，则借用 AI 标题
            if title == "untitled" or bool(re.match(r"^[a-zA-Z0-9_\-\.]{5,32}$", title)):
                if ai_title_clean:
                    title = ai_title_clean

        stamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"{self._sanitize(title)}_summary_{stamp}.md"
        out_file = self.settings.output_dir / filename
        saved = write_note_outputs(
            summary_text,
            out_file,
            self.settings.output_format,
            title=title,
        )
        self.log_message.emit(
            "笔记已保存: " + ", ".join(p.name for p in saved["output_paths"])
        )
        return saved

    @staticmethod
    def _sanitize(name: str) -> str:
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(name)).strip().strip(".")
        return safe or "untitled"

    def _resolve_ffmpeg(self) -> str:
        path = self.settings.get("ffmpeg_path", "")
        if path and Path(path).exists():
            return path
        local = self.settings.base_dir / "ffmpeg.exe"
        if local.exists():
            return str(local)
        return "ffmpeg"
