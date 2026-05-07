"""
视频截图引擎 - 基于 ffmpeg
根据AI分析的时间戳列表，从视频中截取关键帧图片
"""

import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import Dict, List


class VideoScreenshotter:
    """使用ffmpeg从视频中按时间戳截取图片"""

    def __init__(self, ffmpeg_path: str = ""):
        """
        Args:
            ffmpeg_path: ffmpeg可执行文件路径，空则使用系统PATH或项目根目录
        """
        self.logger = logging.getLogger(__name__)
        self.ffmpeg_path = ffmpeg_path or "ffmpeg"
        self._stop_requested = False
        self._active_process = None
        self._process_lock = threading.Lock()
        self.last_errors: List[str] = []

    def reset_stop(self):
        self._stop_requested = False

    def request_stop(self):
        self._stop_requested = True
        with self._process_lock:
            proc = self._active_process
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    def find_ffmpeg(self) -> str:
        """查找可用的ffmpeg路径"""
        # 1. 如果指定了路径，直接用
        if self.ffmpeg_path and self.ffmpeg_path != "ffmpeg":
            p = Path(self.ffmpeg_path)
            # If it's a directory, look for ffmpeg.exe inside
            if p.is_dir():
                exe = p / "ffmpeg.exe"
                if exe.exists():
                    return str(exe)
            if p.exists():
                return str(p)

        # 2. 检查项目根目录
        # Go up from src/screenshot/ to project root
        project_root = Path(__file__).parent.parent.parent
        root_ffmpeg = project_root / "ffmpeg.exe"
        if root_ffmpeg.exists():
            return str(root_ffmpeg)

        # 3. 使用系统PATH中的ffmpeg
        return "ffmpeg"

    def capture_screenshots(
        self,
        video_path: str,
        timestamps: List[Dict[str, str]],
        output_dir: str,
        format: str = "png",
        stop_callback=None,
        log_callback=None,
    ) -> List[Dict[str, str]]:
        """
        按时间戳列表从视频中截取图片。

        Args:
            video_path: 视频文件路径
            timestamps: [{"timestamp": "HH:MM:SS", "description": "描述"}, ...]
            output_dir: 图片输出目录
            format: 图片格式 (png/jpg)

        Returns:
            [{"timestamp": "00:02:35", "description": "...", "image_path": "path/to/img.png", "filename": "001_00-02-35.png"}, ...]
        """
        ffmpeg = self.find_ffmpeg()
        self.reset_stop()
        self.last_errors = []
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        video_file = Path(video_path)
        if not video_file.exists():
            message = f"视频文件不存在，无法截图: {video_path}"
            self._record_error(message, log_callback=log_callback)
            return []
        if video_file.stat().st_size <= 0:
            message = f"视频文件为空，无法截图: {video_path}"
            self._record_error(message, log_callback=log_callback)
            return []

        results = []
        for idx, ts_info in enumerate(timestamps, 1):
            if self._stop_requested or (callable(stop_callback) and stop_callback()):
                self.logger.info("截图任务已强制停止")
                break
            raw_timestamp = ts_info.get("timestamp", "00:00:00")
            timestamp = self._normalize_timestamp(raw_timestamp)
            description = ts_info.get("description", "")

            # Generate s filename: replace : with -
            ts_safe = timestamp.replace(":", "-").replace(".", "-")
            filename = f"{idx:03d}_{ts_safe}.{format}"
            img_path = output_path / filename

            try:
                stderr = self._run_ffmpeg_capture(
                    ffmpeg=ffmpeg,
                    video_path=str(video_file),
                    timestamp=timestamp,
                    img_path=img_path,
                    fast_seek=True,
                )

                if self._stop_requested or (
                    callable(stop_callback) and stop_callback()
                ):
                    self.logger.info("截图任务已强制停止")
                    break

                if not self._is_valid_image_file(img_path):
                    if img_path.exists():
                        try:
                            img_path.unlink()
                        except Exception:
                            pass
                    self.logger.info(f"快速截图失败，尝试精确定位: {timestamp}")
                    stderr = self._run_ffmpeg_capture(
                        ffmpeg=ffmpeg,
                        video_path=str(video_file),
                        timestamp=timestamp,
                        img_path=img_path,
                        fast_seek=False,
                    )

                if self._is_valid_image_file(img_path):
                    self.logger.info(f"截图成功: {filename} @ {timestamp}")
                    results.append(
                        {
                            "timestamp": timestamp,
                            "description": description,
                            "image_path": img_path.as_posix(),
                            "filename": filename,
                        }
                    )
                else:
                    stderr_snippet = self._decode_stderr(stderr)
                    self._record_error(
                        f"截图失败: {timestamp} - {stderr_snippet}",
                        log_callback=log_callback,
                    )

            except subprocess.TimeoutExpired:
                with self._process_lock:
                    proc = self._active_process
                    self._active_process = None
                if proc and proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                self._record_error(f"截图超时: {timestamp}", log_callback=log_callback)
            except FileNotFoundError:
                self._record_error(
                    "ffmpeg未找到，请确保ffmpeg已安装或配置正确路径",
                    log_callback=log_callback,
                )
                break  # No point continuing if ffmpeg is not found
            except Exception as e:
                self._record_error(
                    f"截图异常 @ {timestamp}: {e}", log_callback=log_callback
                )

        self.logger.info(f"截图完成: {len(results)}/{len(timestamps)} 张成功")
        return results

    def _run_ffmpeg_capture(
        self,
        ffmpeg: str,
        video_path: str,
        timestamp: str,
        img_path: Path,
        fast_seek: bool,
    ) -> bytes:
        """Run ffmpeg once and return stderr for diagnostics."""
        if fast_seek:
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                timestamp,
                "-i",
                video_path,
                "-frames:v",
                "1",
                "-q:v",
                "2",
                "-y",
                str(img_path),
            ]
        else:
            cmd = [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                video_path,
                "-ss",
                timestamp,
                "-frames:v",
                "1",
                "-q:v",
                "2",
                "-y",
                str(img_path),
            ]

        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **kwargs,
        )
        with self._process_lock:
            self._active_process = proc
        try:
            try:
                _stdout, stderr = proc.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    proc.communicate(timeout=5)
                except Exception:
                    pass
                raise
            return stderr or b""
        finally:
            with self._process_lock:
                if self._active_process is proc:
                    self._active_process = None

    @staticmethod
    def _normalize_timestamp(value) -> str:
        """Normalize timestamps to ffmpeg-friendly HH:MM:SS[.mmm]."""
        raw = str(value or "00:00:00").strip().replace(",", ".")
        if raw.isdigit():
            seconds = int(raw)
            h, rem = divmod(seconds, 3600)
            m, s = divmod(rem, 60)
            return f"{h:02d}:{m:02d}:{s:02d}"
        parts = raw.split(":")
        try:
            if len(parts) == 2:
                minutes = int(parts[0])
                seconds = float(parts[1])
                h, m = divmod(minutes, 60)
                return f"{h:02d}:{m:02d}:{seconds:06.3f}".rstrip("0").rstrip(".")
            if len(parts) == 3:
                h = int(parts[0])
                m = int(parts[1])
                seconds = float(parts[2])
                return f"{h:02d}:{m:02d}:{seconds:06.3f}".rstrip("0").rstrip(".")
        except Exception:
            pass
        return raw or "00:00:00"

    @staticmethod
    def _is_valid_image_file(path: Path) -> bool:
        try:
            return path.exists() and path.stat().st_size > 0
        except Exception:
            return False

    @staticmethod
    def _decode_stderr(stderr: bytes) -> str:
        if not stderr:
            return "ffmpeg未输出错误信息"
        text = stderr.decode("utf-8", errors="replace").strip()
        text = " ".join(text.split())
        return text[:360] if text else "ffmpeg未输出错误信息"

    def _record_error(self, message: str, log_callback=None):
        self.last_errors.append(message)
        self.logger.warning(message)
        if log_callback:
            try:
                log_callback(f"  {message}")
            except Exception:
                pass

    def test_ffmpeg(self) -> bool:
        """测试ffmpeg是否可用"""
        try:
            ffmpeg = self.find_ffmpeg()
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

            result = subprocess.run(
                [ffmpeg, "-version"],
                capture_output=True,
                timeout=10,
                **kwargs,
            )
            return result.returncode == 0
        except Exception:
            return False
