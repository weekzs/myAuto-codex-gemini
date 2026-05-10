"""Render settings dialog screenshots used by the Cookie auth guide."""

import sys
from pathlib import Path

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "data" / "ui_previews"
sys.path.insert(0, str(ROOT))

from src.gui_pyqt.dialogs.settings_dialog import SettingsDialog


class PreviewSettings:
    def __init__(
        self,
        theme="normal",
        site_cookies=None,
        cookie_source="browser",
        cookie_browser="chrome",
    ):
        self.api_key = ""
        self.api_base_url = "https://api.deepseek.com"
        self.model = "deepseek-chat"
        self.note_detail_level = "standard"
        self.output_dir = ROOT / "data" / "summaries"
        self.subtitles_dir = ROOT / "data" / "subtitles"
        self.video_quality = "720p"
        self._config = {
            "api_history": [],
            "preset_prompt_key": "详细笔记（推荐）",
            "extra_requirement": "",
            "use_custom_only": False,
            "note_include_solutions": True,
            "yt_dlp_cookie_source": cookie_source,
            "yt_dlp_cookie_browser": cookie_browser,
            "yt_dlp_site_cookies": site_cookies or {"youtube": "", "bilibili": ""},
            "ui_theme": theme,
            "max_concurrent_ai": 2,
            "max_tokens": 0,
            "auto_optimize_long_content": True,
            "auto_chunk_summary": True,
            "auto_continue_summary": True,
            "continuation_rounds": 2,
            "save_chunk_summaries": False,
            "screenshot_count": "auto",
            "enable_video_timestamps": False,
        }

    def get(self, key, default=None):
        return self._config.get(key, default)

    def set(self, key, value):
        self._config[key] = value

    def set_output_dir(self, value):
        self.output_dir = Path(value)

    def set_subtitles_dir(self, value):
        self.subtitles_dir = Path(value)

    def save(self):
        pass


def load_stylesheet(theme):
    qss_path = ROOT / "src" / "gui_pyqt" / "styles" / f"{theme}.qss"
    if qss_path.exists():
        return qss_path.read_text(encoding="utf-8")
    return ""


def render_dialog(
    app,
    theme,
    output_name,
    *,
    cookie_source="browser",
    cookie_browser="Chrome",
    site_label="YouTube",
    site_cookies=None,
):
    app.setStyleSheet(load_stylesheet(theme))
    settings = PreviewSettings(
        theme=theme,
        site_cookies=site_cookies,
        cookie_source=cookie_source,
        cookie_browser=cookie_browser.lower(),
    )
    dialog = SettingsDialog(None, settings)
    dialog.tabs.setCurrentIndex(3)
    if cookie_source == "manual":
        dialog.cookie_source_combo.setCurrentText("手动粘贴 Cookie")
    else:
        dialog.cookie_source_combo.setCurrentText("自动读取浏览器 Cookie（推荐）")
        dialog.cookie_browser_combo.setCurrentText(cookie_browser)
    dialog.cookie_site_combo.setCurrentText(site_label)
    dialog.resize(680, 560)
    dialog.show()
    app.processEvents()
    pixmap = dialog.grab()
    output_path = OUTPUT_DIR / output_name
    if not pixmap.save(str(output_path)):
        raise RuntimeError(f"Failed to save {output_path}")
    dialog.close()
    dialog.deleteLater()


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    app = QApplication([])
    font = QFont("Microsoft YaHei UI", 10)
    if font.pointSize() <= 0:
        font.setPointSize(10)
    app.setFont(font)

    sample_youtube_cookie = (
        "VISITOR_INFO1_LIVE=demo; YSC=demo; SID=demo; HSID=demo; "
        "SAPISID=demo; LOGIN_INFO=demo"
    )
    sample_bilibili_cookie = "SESSDATA=demo; bili_jct=demo; DedeUserID=10001"
    for theme in ("normal", "warm", "forest"):
        render_dialog(
            app,
            theme,
            f"settings_cookie_youtube_{theme}.png",
            cookie_source="manual",
            site_label="YouTube",
            site_cookies={"youtube": "", "bilibili": ""},
        )
        render_dialog(
            app,
            theme,
            f"settings_cookie_bilibili_{theme}.png",
            cookie_source="manual",
            site_label="B站",
            site_cookies={"youtube": "", "bilibili": ""},
        )
        render_dialog(
            app,
            theme,
            f"settings_cookie_filled_{theme}.png",
            cookie_source="manual",
            site_label="YouTube",
            site_cookies={
                "youtube": sample_youtube_cookie,
                "bilibili": sample_bilibili_cookie,
            },
        )
        render_dialog(
            app,
            theme,
            f"settings_cookie_browser_{theme}.png",
            cookie_source="browser",
            cookie_browser="Chrome",
            site_cookies={"youtube": "", "bilibili": ""},
        )


if __name__ == "__main__":
    main()
