"""Scan a user-selected WeChat folder for local video files.

This module intentionally reads only normal files from a directory chosen by the
user. It does not inspect WeChat databases, chat records, or internal state.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional


VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".flv", ".wmv", ".m4v"}


@dataclass(frozen=True)
class WeChatVideoFile:
    path: Path
    name: str
    size: int
    modified_ts: float

    @property
    def signature(self) -> str:
        return f"{self.path.resolve()}|{self.size}|{int(self.modified_ts)}"


def scan_wechat_videos(
    root: str | Path,
    limit: int = 500,
    progress_callback: Optional[Callable[[int, str], None]] = None,
) -> list[WeChatVideoFile]:
    """Return video files under *root*, newest first.

    *progress_callback*, if provided, is called as ``callback(found_count, current_path)``
    each time a new video file is discovered, allowing the caller to show live progress.
    """
    root_path = Path(root).expanduser()
    if not root_path.exists() or not root_path.is_dir():
        return []

    items: list[WeChatVideoFile] = []
    for path in _iter_files(root_path):
        if path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_size <= 0:
            continue
        items.append(
            WeChatVideoFile(
                path=path,
                name=path.name,
                size=int(stat.st_size),
                modified_ts=float(stat.st_mtime),
            )
        )
        if progress_callback is not None:
            progress_callback(len(items), str(path))

        if len(items) >= limit * 2: # fetch more to allow sorting of partial results
            break

    items.sort(key=lambda item: item.modified_ts, reverse=True)
    return items[:limit]


def _iter_files(root: Path) -> Iterable[Path]:
    try:
        yield from (path for path in root.rglob("*") if path.is_file())
    except OSError:
        return
