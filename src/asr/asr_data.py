"""
ASR 数据模型 - 从 AsrTools 提取并适配
段落、时间戳、SRT/TXT 导出
"""

import json
import re
from typing import List
from pathlib import Path


class ASRDataSeg:
    def __init__(self, text, start_time, end_time):
        self.text = text
        self.start_time = start_time
        self.end_time = end_time

    def to_srt_ts(self) -> str:
        return f"{self._ms_to_srt_time(self.start_time)} --> {self._ms_to_srt_time(self.end_time)}"

    @staticmethod
    def _ms_to_srt_time(ms) -> str:
        total_seconds, milliseconds = divmod(ms, 1000)
        minutes, seconds = divmod(total_seconds, 60)
        hours, minutes = divmod(minutes, 60)
        return f"{int(hours):02}:{int(minutes):02}:{int(seconds):02},{int(milliseconds):03}"

    @property
    def transcript(self) -> str:
        return self.text

    def __str__(self) -> str:
        return f"ASRDataSeg({self.text}, {self.start_time}, {self.end_time})"


class ASRData:
    def __init__(self, segments: List[ASRDataSeg]):
        self.segments = segments

    def __iter__(self):
        return iter(self.segments)

    def __len__(self) -> int:
        return len(self.segments)

    def has_data(self) -> bool:
        return len(self.segments) > 0

    def to_txt(self) -> str:
        """纯文本（无时间戳）"""
        return "\n".join(seg.transcript for seg in self.segments)

    def to_srt(self, save_path=None) -> str:
        """SRT 字幕格式"""
        srt_text = "\n".join(
            f"{n}\n{seg.to_srt_ts()}\n{seg.transcript}\n"
            for n, seg in enumerate(self.segments, 1)
        )
        if save_path:
            Path(save_path).parent.mkdir(parents=True, exist_ok=True)
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(srt_text)
        return srt_text

    def save(self, save_path: str) -> None:
        """根据后缀名保存"""
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        if save_path.endswith(".srt"):
            self.to_srt(save_path=save_path)
        elif save_path.endswith(".txt"):
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(self.to_txt())
        else:
            # 默认保存为 txt
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(self.to_txt())

    def __str__(self):
        return self.to_txt()
