#!/usr/bin/env python3
"""
LingYi Notes - PyQt6 Version Entry Point.

A modern application for:
- Downloading B-station video audio
- Selecting subtitle files (.srt, .txt, .vtt)
- Processing local video files
- Generating AI-powered summaries using DeepSeek API
- Saving structured Markdown notes

Version: 6.0 (PyQt6 Refactored)
"""

import sys
import logging
import threading
import traceback
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Remove local openai stub package if present
openai_stub_dir = project_root / "openai"
if openai_stub_dir.exists() and openai_stub_dir.is_dir():
    import shutil

    shutil.rmtree(openai_stub_dir, ignore_errors=True)


def _setup_exception_hooks():
    """Install global exception hooks to prevent silent crashes."""
    _logger = logging.getLogger("LingYiNotes")

    def _excepthook(exc_type, exc_value, exc_tb):
        """Handle uncaught exceptions in the main thread."""
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        _logger.error(f"Uncaught exception:\n{msg}")
        print(f"Uncaught exception:\n{msg}", file=sys.stderr)

    def _thread_excepthook(args):
        """Handle uncaught exceptions in worker threads."""
        if issubclass(args.exc_type, SystemExit):
            return
        msg = "".join(
            traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback
            )
        )
        _logger.error(f"Uncaught thread exception ({args.thread}):\n{msg}")
        print(f"Uncaught thread exception:\n{msg}", file=sys.stderr)

    sys.excepthook = _excepthook
    threading.excepthook = _thread_excepthook


def load_stylesheet(theme="normal"):
    """Load QSS stylesheet from file."""
    qss_path = project_root / "src" / "gui_pyqt" / "styles" / f"{theme}.qss"
    if qss_path.exists():
        return qss_path.read_text(encoding="utf-8")
    return ""


def main():
    """Application entry point."""
    _setup_exception_hooks()

    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtGui import QFont, QIcon

    try:
        app = QApplication(sys.argv)
        icon_path = project_root / "assets" / "app_icon.ico"
        if icon_path.exists():
            app.setWindowIcon(QIcon(str(icon_path)))

        # Set default font for better readability
        default_font = QFont()
        default_font.setFamily("Microsoft YaHei UI")
        default_font.setPointSize(10)
        app.setFont(default_font)

        # Apply QSS theme at application level
        from src.config.settings import Settings

        selected_theme = Settings().get("ui_theme", "normal")
        stylesheet = load_stylesheet(selected_theme)
        if not stylesheet:
            stylesheet = load_stylesheet("normal")
        if stylesheet:
            app.setStyleSheet(stylesheet)

        # Create main window
        from src.gui_pyqt.main_window import MainWindow

        window = MainWindow()
        window.show()
        sys.exit(app.exec())

    except Exception as e:
        try:
            QMessageBox.critical(None, "应用程序错误", f"发生未预期的错误:\n{e}")
        except Exception:
            print(f"Fatal error: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
