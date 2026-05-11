"""
Worker threads for background processing.
Never block the UI thread with long-running operations.
"""

from PyQt6.QtCore import QThread, pyqtSignal
from pathlib import Path
from typing import List

from src.wechat.video_scanner import scan_wechat_videos


class ProcessingWorker(QThread):
    """
    Worker thread for video/subtitle processing.
    Runs controller methods in background thread.
    """

    # Signals to communicate with UI
    # NOTE: Do NOT declare 'finished' here — it shadows QThread.finished
    # and breaks thread cleanup, causing crashes.
    task_done = pyqtSignal()
    error = pyqtSignal(str)
    stopped = pyqtSignal()

    def __init__(self, controller, task_type, **kwargs):
        super().__init__()
        self.controller = controller
        self.task_type = task_type
        self.kwargs = kwargs
        self._is_stopped = False

    def stop(self):
        """Force-stop the worker and active subprocesses."""
        self._is_stopped = True
        self.controller.stop_processing()
        self.requestInterruption()
        if self.isRunning():
            self.terminate()
            self.wait(1500)
        self.stopped.emit()

    def run(self):
        """Execute the task in background thread."""
        try:
            if self.task_type == "bili_url":
                self.controller.process_bili_url(
                    url=self.kwargs.get("url"),
                    scope=self.kwargs.get("scope"),
                    enable_images=self.kwargs.get("enable_images", False),
                    episode_indices=self.kwargs.get("episode_indices", []),
                )
            elif self.task_type == "subtitle_files":
                self.controller.process_subtitle_files(
                    subtitle_files=self.kwargs.get("subtitle_files", [])
                )
            elif self.task_type == "video_files":
                self.controller.process_video_files(
                    video_files=self.kwargs.get("video_files", []),
                    enable_images=self.kwargs.get("enable_images", False),
                )
            else:
                self.error.emit(f"Unknown task type: {self.task_type}")
                return

            # controller 已通过 processing_finished / processing_stopped / processing_error
            # 通知 UI；worker 只在 _is_stopped 时补发 stopped 让 UI 恢复按钮，
            # 但 processing_stopped 信号已经做了 UI 恢复，所以这里什么都不用做。
            # 保留 stopped.emit() 仅用于 _cleanup_worker（已连接 finished 信号）
            # 注意：不再 emit stopped，避免重复重置 UI。

        except Exception as e:
            if not self._is_stopped:
                self.error.emit(str(e))
            # 如果是 stopped 状态下的异常，controller 已经发出了 processing_stopped，
            # 不再重复 emit，避免 UI 状态被覆盖


class APITestWorker(QThread):
    """Worker thread for testing API connection."""

    success = pyqtSignal(bool)
    test_done = pyqtSignal()

    def __init__(self, summarizer):
        super().__init__()
        self.summarizer = summarizer

    def run(self):
        """Test API connection in background."""
        try:
            result = self.summarizer.test_connection()
            self.success.emit(result)
        except Exception:
            self.success.emit(False)
        finally:
            self.test_done.emit()


class WeChatScanWorker(QThread):
    """Scan a configured WeChat folder without blocking the UI."""

    scan_done = pyqtSignal(list)
    progress = pyqtSignal(int, str)  # (found_count, current_path)
    error = pyqtSignal(str)

    def __init__(self, root_dir: str, limit: int = 500):
        super().__init__()
        self.root_dir = root_dir
        self.limit = limit

    def run(self):
        try:
            results = scan_wechat_videos(
                self.root_dir,
                self.limit,
                progress_callback=lambda count, path: self.progress.emit(count, path),
            )
            self.scan_done.emit(results)
        except Exception as exc:
            self.error.emit(str(exc))
