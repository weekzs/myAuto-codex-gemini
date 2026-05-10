"""
ASR 基类 - 从 AsrTools 提取并适配
文件读取、CRC32 缓存、模板方法
"""

import json
import logging
import os
import zlib
import threading
from pathlib import Path

from .asr_data import ASRDataSeg, ASRData


class BaseASR:
    SUPPORTED_SOUND_FORMAT = ["flac", "m4a", "mp3", "wav"]

    _lock = threading.Lock()

    def __init__(
        self,
        audio_path,
        use_cache: bool = False,
        cache_dir: str = "data/asr_cache",
        stop_callback=None,
    ):
        self.audio_path = audio_path
        self.file_binary = None
        self.crc32_hex = None
        env_cache = os.environ.get("LINGYI_ASR_USE_CACHE")
        if env_cache is not None:
            use_cache = str(env_cache).strip().lower() in ("1", "true", "yes", "on")
        self.use_cache = use_cache
        self._stop_callback = stop_callback
        self._stop_requested = False

        # 缓存目录使用项目内的 data/asr_cache
        self.cache_file = os.path.join(cache_dir, "asr_cache.json")
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)

        self._set_data()
        self.cache = self._load_cache()

    def request_stop(self):
        self._stop_requested = True

    def _is_stopped(self) -> bool:
        if self._stop_requested:
            return True
        if callable(self._stop_callback):
            try:
                return bool(self._stop_callback())
            except Exception:
                return False
        return False

    def _ensure_not_stopped(self):
        if self._is_stopped():
            raise RuntimeError("ASR task stopped")

    def _load_cache(self):
        if not self.use_cache:
            return {}
        with self._lock:
            if os.path.exists(self.cache_file):
                try:
                    with open(self.cache_file, "r", encoding="utf-8") as f:
                        cache = json.load(f)
                        if isinstance(cache, dict):
                            return cache
                except (json.JSONDecodeError, IOError):
                    return {}
            return {}

    def _save_cache(self):
        if not self.use_cache:
            return
        with self._lock:
            try:
                with open(self.cache_file, "w", encoding="utf-8") as f:
                    json.dump(self.cache, f, ensure_ascii=False, indent=2)
                # 缓存文件超过 10MB 则清除
                if (
                    os.path.exists(self.cache_file)
                    and os.path.getsize(self.cache_file) > 10 * 1024 * 1024
                ):
                    os.remove(self.cache_file)
            except IOError as e:
                logging.error(f"Failed to save cache: {e}")

    def _set_data(self):
        if isinstance(self.audio_path, bytes):
            self.file_binary = self.audio_path
        else:
            self.audio_path = str(self.audio_path)
            ext = self.audio_path.split(".")[-1].lower()
            assert ext in self.SUPPORTED_SOUND_FORMAT, f"不支持的音频格式: {ext}"
            assert os.path.exists(self.audio_path), f"文件不存在: {self.audio_path}"
            with open(self.audio_path, "rb") as f:
                self.file_binary = f.read()
        crc32_value = zlib.crc32(self.file_binary) & 0xFFFFFFFF
        self.crc32_hex = format(crc32_value, "08x")

    def _get_key(self):
        return f"{self.__class__.__name__}-{self.crc32_hex}"

    def run(self):
        self._ensure_not_stopped()
        k = self._get_key()
        if k in self.cache and self.use_cache:
            resp_data = self.cache[k]
        else:
            resp_data = self._run()
            self.cache[k] = resp_data
            self._save_cache()
        self._ensure_not_stopped()
        segments = self._make_segments(resp_data)
        return ASRData(segments)

    def _make_segments(self, resp_data: dict) -> list:
        raise NotImplementedError

    def _run(self) -> dict:
        raise NotImplementedError
