"""
Main application window for LingYi Notes v6 (PyQt6).
Single-column card-flow layout, warm soft theme.
No database dependency — pure file-system output.
"""

import os
import re
import time
import logging
import webbrowser
from pathlib import Path

from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QComboBox,
    QTextEdit,
    QProgressBar,
    QFrame,
    QFileDialog,
    QMessageBox,
    QCheckBox,
    QApplication,
    QProgressDialog,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from PyQt6.QtCore import Qt, QTimer, QObject, pyqtSignal
from PyQt6.QtGui import QTextCursor, QFont, QIcon

from src.config.settings import Settings
from src.summarizer.ai_summarizer import AISummarizer
from src.downloader.bili_downloader import BiliDownloader
from src.screenshot.video_screenshotter import VideoScreenshotter
from src.licensing.account_manager import AccountManager
from src.utils.logger import setup_logger

from src.gui_pyqt.controller import VideoProcessController
from src.gui_pyqt.workers import ProcessingWorker, WeChatScanWorker
from src.gui_pyqt.dialogs import AccountDialog, SettingsDialog, EpisodeSelectorDialog
from src.gui_pyqt.dialogs.account_dialog import AccountActionWorker


class _LogSignalBridge(QObject):
    """Bridge to safely forward log messages from any thread to the main thread."""

    log_received = pyqtSignal(str)


class UILogHandler(logging.Handler):
    """Forward Python logging records to the GUI log box (thread-safe via signal)."""

    def __init__(self, main_window):
        super().__init__(level=logging.INFO)
        self._bridge = _LogSignalBridge()
        self._bridge.log_received.connect(
            lambda msg: main_window.append_log(msg, from_logger=True)
        )

    def emit(self, record):
        try:
            msg = self.format(record)
            self._bridge.log_received.emit(msg)
        except Exception:
            pass


class MainWindow(QMainWindow):
    """Main application window — single-column card-flow layout."""

    COMBO_ARROW_ICON = Path(__file__).resolve().parent / "styles" / "chevron-down.svg"
    APP_ICON = Path(__file__).resolve().parents[2] / "assets" / "app_icon.ico"

    # Source mode constants
    MODE_BILI = 0
    MODE_WECHAT = 1
    MODE_SUBTITLE = 2
    MODE_VIDEO = 3
    OUTPUT_FORMAT_LABELS = {
        "Markdown": "markdown",
        "HTML": "html",
        "Markdown + HTML": "both",
    }
    THEME_LABELS = {
        "清爽蓝": "normal",
        "暖白灰": "warm",
        "森绿专业": "forest",
    }
    ONLINE_URL_PLACEHOLDER = "粘贴 B站 / YouTube 视频链接"
    ONLINE_COOKIE_HINT = (
        "需要登录态或遇到风控、解析失败时，可到 设置 -> 下载认证，"
        "使用自动读取浏览器 Cookie；自动读取失败时再切换到手动粘贴。"
    )

    # Signals for cross-thread probe callbacks
    _probe_result_signal = pyqtSignal(list, str)
    _probe_error_signal = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        # ── Core services ─────
        self.settings = Settings()
        self.logger = setup_logger(self.settings.logs_dir)
        self.account_manager = AccountManager(self.settings)
        self.summarizer = AISummarizer(self.settings)
        self.downloader = BiliDownloader(
            output_dir=str(self.settings.audio_dir),
            ffmpeg_path=self._resolve_ffmpeg(),
            settings=self.settings,
        )
        self.screenshotter = VideoScreenshotter(ffmpeg_path=self._resolve_ffmpeg())

        # ── Controller (MVC) ─────
        self.controller = VideoProcessController(
            self.settings,
            self.summarizer,
            self.downloader,
            self.screenshotter,
        )
        self.controller.progress_updated.connect(self._on_progress_updated)
        self.controller.log_message.connect(lambda msg: self.append_log(msg))
        self.controller.processing_started.connect(self._on_processing_started)
        self.controller.processing_finished.connect(self._on_processing_finished)
        self.controller.processing_stopped.connect(
            self._on_processing_stopped_with_results
        )
        self.controller.processing_error.connect(self._on_processing_error)

        # ── State ─────
        self.subtitle_files = []
        self.video_files = []
        self.wechat_videos = []
        self.last_output_files = []
        self.is_processing = False
        self._worker = None
        self._wechat_scan_worker = None
        self._active_wechat_signatures = set()
        self._last_log_text = None
        self._last_log_ts = 0.0
        self._current_mode = self.MODE_BILI
        self._selected_episode_indices = []  # 用户自选的集数列表（1-based index）
        self._probe_cache = None  # 缓存最近一次探测结果 {url, info}
        self._stop_requested = False

        # ── Build UI ─────
        self._setup_window()
        self._build_ui()
        self._refresh_runtime_labels()
        self._attach_gui_log_handler()
        self._refresh_source_mode()

        if not self.account_manager.is_logged_in():
            self.append_log("当前未登录，点击【开始生成】时会提示登录账号。")

        # ── Cross-thread probe signals ─────
        self._probe_result_signal.connect(self._on_probe_result)
        self._probe_error_signal.connect(self._on_probe_error)

    # ================================================================
    #  Window lifecycle
    # ================================================================

    def closeEvent(self, event):
        """Ensure worker thread is stopped before the window is destroyed."""
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(5000)
        if self._wechat_scan_worker and self._wechat_scan_worker.isRunning():
            self._wechat_scan_worker.requestInterruption()
            self._wechat_scan_worker.wait(1500)
        event.accept()

    # ================================================================
    #  Window setup
    # ================================================================

    def _setup_window(self):
        self.setWindowTitle(f"{Settings.APP_NAME} v{Settings.APP_VERSION}")
        if self.APP_ICON.exists():
            self.setWindowIcon(QIcon(str(self.APP_ICON)))
        self.setMinimumSize(980, 780)
        self.resize(1120, 860)
        screen = QApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            self.move(
                max(0, (g.width() - self.width()) // 2),
                max(0, (g.height() - self.height()) // 2),
            )

    def _style_combo_box(self, combo):
        """Use a stable font and SVG arrow for combo boxes."""
        popup_font = QFont()
        popup_font.setFamily("Microsoft YaHei UI")
        popup_font.setPointSize(10)

        combo.setFont(popup_font)
        if combo.view():
            combo.view().setFont(popup_font)

        if combo.isEditable() and combo.lineEdit():
            combo.lineEdit().setFont(popup_font)

        arrow_path = self.COMBO_ARROW_ICON.as_posix()
        combo.setStyleSheet(
            f"""
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 28px;
                border-left: 1px solid #ecf0f1;
            }}
            QComboBox::down-arrow {{
                image: url({arrow_path});
                width: 12px;
                height: 12px;
            }}
            QComboBox QAbstractItemView {{
                font-family: 'Microsoft YaHei UI';
                font-size: 14px;
            }}
            """
        )

    def _resolve_ffmpeg(self):
        p = self.settings.get("ffmpeg_path", "")
        if p and Path(p).exists():
            return p
        local = self.settings.base_dir / "ffmpeg.exe"
        return str(local) if local.exists() else ""

    def _attach_gui_log_handler(self):
        try:
            lg = logging.getLogger("LingYiNotes")
            if any(isinstance(h, UILogHandler) for h in lg.handlers):
                return
            h = UILogHandler(self)
            h.setFormatter(logging.Formatter("%(message)s"))
            lg.addHandler(h)
        except Exception:
            pass

    # ================================================================
    #  Build UI
    # ================================================================

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        # Scroll area for the entire content
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        scroll_content = QWidget()
        self.root_layout = QVBoxLayout(scroll_content)
        self.root_layout.setContentsMargins(28, 22, 28, 22)
        self.root_layout.setSpacing(14)

        self._build_header()

        # Single-column flow — no sidebar
        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(14)
        self._build_input_area()
        self._build_options()
        self._build_action_buttons()
        self._build_progress()
        self._build_log_area()
        self._build_footer()

        self.root_layout.addLayout(self.main_layout, 1)

        scroll.setWidget(scroll_content)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    # ── Header ──────────────────────────────────────────────

    def _build_header(self):
        card = QFrame()
        card.setObjectName("headerCard")
        outer_layout = QVBoxLayout(card)
        outer_layout.setContentsMargins(20, 14, 20, 12)
        outer_layout.setSpacing(10)

        # Top row: title + account/settings
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        # Left: title + subtitle
        left = QVBoxLayout()
        left.setSpacing(2)

        title = QLabel(f"{Settings.APP_NAME}")
        title.setObjectName("appTitle")
        left.addWidget(title)

        subtitle = QLabel(f"v{Settings.APP_VERSION}  ·  AI 视频笔记助手")
        subtitle.setObjectName("appSubtitle")
        left.addWidget(subtitle)

        top_row.addLayout(left)
        top_row.addStretch()

        # Right: status badge + buttons
        right = QHBoxLayout()
        right.setSpacing(8)

        self.account_badge = QLabel()
        self.account_btn = QPushButton("登录")
        self.account_btn.setObjectName("headerButton")
        self.account_btn.clicked.connect(self._on_account_button_clicked)
        self._update_account_badge()
        right.addWidget(self.account_badge)

        right.addWidget(self.account_btn)

        settings_btn = QPushButton("设置")
        settings_btn.setObjectName("headerButton")
        settings_btn.clicked.connect(self._open_settings)
        right.addWidget(settings_btn)

        top_row.addLayout(right)
        outer_layout.addLayout(top_row)

        # Bottom row: source mode tab buttons (replaces sidebar)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)

        self.mode_buttons = []
        modes = [
            ("\U0001F517 在线链接", "粘贴 B站 / YouTube 视频链接，自动获取内容并生成笔记"),
            ("\U0001F4F1 微信视频", "扫描微信文件目录里的本地视频，调用 ASR 并生成笔记"),
            ("\U0001F4C4 本地字幕", "选择本地字幕文件(.srt/.txt/.vtt)"),
            ("\U0001F3AC 本地视频", "选择本地视频文件，自动转写并生成笔记"),
        ]
        for i, (text, tooltip) in enumerate(modes):
            btn = QPushButton(text)
            btn.setObjectName("segmentedButton")
            btn.setCheckable(True)
            btn.setToolTip(tooltip)
            btn.clicked.connect(lambda checked, idx=i: self._on_mode_changed(idx))
            mode_row.addWidget(btn)
            self.mode_buttons.append(btn)

        self.mode_buttons[0].setChecked(True)
        mode_row.addStretch()

        outer_layout.addLayout(mode_row)
        self.root_layout.addWidget(card)

    # ── Input area ──────────────────────────────────────────

    def _build_input_area(self):
        card = QFrame()
        card.setObjectName("inputCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # ── Online URL input ──
        self.bili_widget = QWidget()
        bili_layout = QVBoxLayout(self.bili_widget)
        bili_layout.setContentsMargins(0, 0, 0, 0)
        bili_layout.setSpacing(6)

        self.online_url_label = QLabel("在线视频链接")
        self.online_url_label.setObjectName("sectionTitle")
        bili_layout.addWidget(self.online_url_label)

        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        self.url_entry = QLineEdit()
        self.url_entry.setPlaceholderText(self.ONLINE_URL_PLACEHOLDER)
        self.url_entry.setMinimumHeight(38)
        url_row.addWidget(self.url_entry, 1)

        paste_btn = QPushButton("粘贴")
        paste_btn.setObjectName("quickButton")
        paste_btn.setMinimumWidth(60)
        paste_btn.clicked.connect(self._paste_url)
        url_row.addWidget(paste_btn)

        scope_label = QLabel("处理范围：")
        scope_label.setObjectName("hintLabel")
        url_row.addWidget(scope_label)

        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["仅当前单集", "智能识别", "全部分集", "自定义选集"])
        self.scope_combo.setMinimumHeight(38)
        self.scope_combo.setMaximumWidth(150)
        self._style_combo_box(self.scope_combo)
        self.scope_combo.currentTextChanged.connect(self._on_scope_changed)
        url_row.addWidget(self.scope_combo)

        bili_layout.addLayout(url_row)

        self.episode_select_widget = QWidget()
        episode_select_layout = QHBoxLayout(self.episode_select_widget)
        episode_select_layout.setContentsMargins(0, 0, 0, 0)
        episode_select_layout.setSpacing(6)

        self.select_episodes_btn = QPushButton("选择分集")
        self.select_episodes_btn.setObjectName("quickButton")
        self.select_episodes_btn.setMinimumWidth(80)
        self.select_episodes_btn.clicked.connect(self._on_select_episodes)
        episode_select_layout.addWidget(self.select_episodes_btn)

        self.selected_episodes_label = QLabel("")
        self.selected_episodes_label.setObjectName("hintLabel")
        episode_select_layout.addWidget(self.selected_episodes_label)

        episode_select_layout.addStretch()
        self.episode_select_widget.setVisible(False)
        bili_layout.addWidget(self.episode_select_widget)

        self.online_cookie_hint_label = QLabel("")
        self.online_cookie_hint_label.setObjectName("hintLabel")
        self.online_cookie_hint_label.setWordWrap(True)
        bili_layout.addWidget(self.online_cookie_hint_label)
        self.online_cookie_hint_label.setText(self.ONLINE_COOKIE_HINT)

        layout.addWidget(self.bili_widget)

        # ── WeChat local video scanner ──
        self.wechat_widget = QWidget()
        wechat_layout = QVBoxLayout(self.wechat_widget)
        wechat_layout.setContentsMargins(0, 0, 0, 0)
        wechat_layout.setSpacing(10)

        wechat_header = QHBoxLayout()
        wechat_title = QLabel("微信视频")
        wechat_title.setObjectName("sectionTitle")
        wechat_header.addWidget(wechat_title)
        wechat_header.addStretch()

        self.wechat_auto_check = QCheckBox("自动总结新视频")
        self.wechat_auto_check.setChecked(self.settings.wechat_auto_summarize)
        self.wechat_auto_check.toggled.connect(self._on_wechat_auto_changed)
        wechat_header.addWidget(self.wechat_auto_check)

        wechat_header.addWidget(QLabel("日期:"))
        self.wechat_date_combo = QComboBox()
        self.wechat_date_combo.addItems(["不限", "今天", "近3天", "近7天", "近30天"])
        self._style_combo_box(self.wechat_date_combo)
        wechat_header.addWidget(self.wechat_date_combo)

        wechat_header.addWidget(QLabel("条数:"))
        self.wechat_limit_input = QLineEdit()
        self.wechat_limit_input.setFixedWidth(50)
        self.wechat_limit_input.setMinimumHeight(28)
        self.wechat_limit_input.setPlaceholderText("10")
        self.wechat_limit_input.setText(str(self.settings.wechat_scan_limit))
        self.wechat_limit_input.setToolTip("输入扫描视频条数，如 10、50、200")
        wechat_header.addWidget(self.wechat_limit_input)

        self.scan_wechat_btn = QPushButton("扫描视频")
        self.scan_wechat_btn.setObjectName("quickButton")
        self.scan_wechat_btn.clicked.connect(self._scan_wechat_videos)
        wechat_header.addWidget(self.scan_wechat_btn)

        settings_btn = QPushButton("设置目录")
        settings_btn.setObjectName("quickButton")
        settings_btn.clicked.connect(self._open_settings)
        wechat_header.addWidget(settings_btn)
        wechat_layout.addLayout(wechat_header)

        self.wechat_path_label = QLabel("")
        self.wechat_path_label.setObjectName("hintLabel")
        self.wechat_path_label.setWordWrap(True)
        wechat_layout.addWidget(self.wechat_path_label)

        self.wechat_table = QTableWidget(0, 5)
        self.wechat_table.setObjectName("wechatVideoTable")
        self.wechat_table.setHorizontalHeaderLabels(
            ["选择", "大小", "修改时间", "文件名", "路径"]
        )
        self.wechat_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.wechat_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.wechat_table.verticalHeader().setVisible(False)
        header = self.wechat_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.wechat_table.setMinimumHeight(220)
        wechat_layout.addWidget(self.wechat_table)

        wechat_actions = QHBoxLayout()
        select_new_btn = QPushButton("选择新视频")
        select_new_btn.setObjectName("quickButton")
        select_new_btn.clicked.connect(self._select_new_wechat_videos)
        wechat_actions.addWidget(select_new_btn)
        clear_btn = QPushButton("取消选择")
        clear_btn.setObjectName("quickButton")
        clear_btn.clicked.connect(self._clear_wechat_selection)
        wechat_actions.addWidget(clear_btn)
        wechat_actions.addStretch()
        self.wechat_count_label = QLabel("未扫描")
        self.wechat_count_label.setObjectName("hintLabel")
        wechat_actions.addWidget(self.wechat_count_label)
        wechat_layout.addLayout(wechat_actions)

        layout.addWidget(self.wechat_widget)

        # ── Subtitle file input ──
        self.subtitle_widget = QWidget()
        sub_layout = QVBoxLayout(self.subtitle_widget)
        sub_layout.setContentsMargins(0, 0, 0, 0)
        sub_layout.setSpacing(6)

        sub_label = QLabel("本地字幕文件")
        sub_label.setObjectName("sectionTitle")
        sub_layout.addWidget(sub_label)

        sub_row = QHBoxLayout()
        self.subtitle_file_label = QLabel("未选择字幕文件")
        self.subtitle_file_label.setObjectName("hintLabel")
        self.subtitle_file_label.setWordWrap(True)
        sub_row.addWidget(self.subtitle_file_label, 1)

        sub_browse_btn = QPushButton("选择字幕")
        sub_browse_btn.setMinimumWidth(90)
        sub_browse_btn.clicked.connect(self._browse_subtitle_files)
        sub_row.addWidget(sub_browse_btn)
        sub_layout.addLayout(sub_row)

        sub_hint = QLabel("本地字幕模式只生成纯文本笔记；图文截图请使用视频模式")
        sub_hint.setObjectName("hintLabel")
        sub_layout.addWidget(sub_hint)

        layout.addWidget(self.subtitle_widget)

        # ── Video file input ──
        self.video_widget = QWidget()
        vid_layout = QVBoxLayout(self.video_widget)
        vid_layout.setContentsMargins(0, 0, 0, 0)
        vid_layout.setSpacing(6)

        vid_label = QLabel("本地视频文件")
        vid_label.setObjectName("sectionTitle")
        vid_layout.addWidget(vid_label)

        vid_row = QHBoxLayout()
        self.video_file_label = QLabel("未选择视频文件")
        self.video_file_label.setObjectName("hintLabel")
        self.video_file_label.setWordWrap(True)
        vid_row.addWidget(self.video_file_label, 1)

        vid_browse_btn = QPushButton("选择视频")
        vid_browse_btn.setMinimumWidth(90)
        vid_browse_btn.clicked.connect(self._browse_video_files)
        vid_row.addWidget(vid_browse_btn)
        vid_layout.addLayout(vid_row)

        layout.addWidget(self.video_widget)

        self.main_layout.addWidget(card)

    # ── Options ─────────────────────────────────────────────

    def _build_options(self):
        card = QFrame()
        card.setObjectName("optionsCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(16)

        self.image_notes_check = QCheckBox("生成图文笔记（需要视频截图）")
        self.image_notes_check.setToolTip(
            "开启后会生成 SRT 时间轴并截取关键画面；默认关闭以减少冗余"
        )
        self.image_notes_check.setChecked(self.settings.enable_image_notes)
        self.image_notes_check.toggled.connect(self._on_image_notes_changed)
        layout.addWidget(self.image_notes_check)

        output_label = QLabel("输出格式")
        output_label.setObjectName("hintLabel")
        layout.addWidget(output_label)

        self.output_format_combo = QComboBox()
        self.output_format_combo.addItems(list(self.OUTPUT_FORMAT_LABELS.keys()))
        self.output_format_combo.setMaximumWidth(180)
        self.output_format_combo.setMinimumHeight(32)
        current_format = self.settings.output_format
        current_label = next(
            (
                label
                for label, value in self.OUTPUT_FORMAT_LABELS.items()
                if value == current_format
            ),
            "Markdown + HTML",
        )
        self.output_format_combo.setCurrentText(current_label)
        self._style_combo_box(self.output_format_combo)
        self.output_format_combo.currentTextChanged.connect(
            self._on_output_format_changed
        )
        layout.addWidget(self.output_format_combo)

        layout.addStretch()

        # Model info
        self.model_label = QLabel()
        self.model_label.setObjectName("modelInfo")
        layout.addWidget(self.model_label)

        self.main_layout.addWidget(card)

    def _on_output_format_changed(self, label):
        self.settings.output_format = self.OUTPUT_FORMAT_LABELS.get(label, "both")
        self.settings.save()
        self._refresh_runtime_labels()

    def _on_image_notes_changed(self, checked):
        self.settings.enable_image_notes = bool(checked)
        self.settings.save()

    # ── Action buttons ──────────────────────────────────────

    def _build_action_buttons(self):
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch()

        self.start_btn = QPushButton("开始生成")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.setMinimumHeight(40)
        self.start_btn.clicked.connect(self._on_start)
        row.addWidget(self.start_btn)

        self.stop_btn = QPushButton("停止")
        self.stop_btn.setObjectName("dangerButton")
        self.stop_btn.setVisible(True)
        self.stop_btn.setEnabled(False)
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.clicked.connect(self._on_stop)
        row.addWidget(self.stop_btn)

        row.addStretch()
        self.main_layout.addLayout(row)

    # ── Progress ────────────────────────────────────────────

    def _build_progress(self):
        card = QFrame()
        card.setObjectName("progressCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(6)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        layout.addWidget(self.progress_bar)

        self.progress_label = QLabel("等待开始")
        self.progress_label.setObjectName("hintLabel")
        layout.addWidget(self.progress_label)

        self.main_layout.addWidget(card)

    # ── Log area ────────────────────────────────────────────

    def _build_log_area(self):
        card = QFrame()
        card.setObjectName("logCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(6)

        header_row = QHBoxLayout()
        log_title = QLabel("运行日志")
        log_title.setObjectName("sectionTitle")
        header_row.addWidget(log_title)
        header_row.addStretch()

        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("quickButton")
        clear_btn.clicked.connect(lambda: self.log_box.clear())
        header_row.addWidget(clear_btn)
        layout.addLayout(header_row)

        self.log_box = QTextEdit()
        self.log_box.setObjectName("logBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(100)
        self.log_box.setMaximumHeight(150)
        layout.addWidget(self.log_box)

        self.main_layout.addWidget(card)

    # ── Footer ──────────────────────────────────────────────

    def _build_footer(self):
        card = QFrame()
        card.setObjectName("quickBar")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(8)

        open_output_btn = QPushButton("打开笔记目录")
        open_output_btn.setObjectName("quickButton")
        open_output_btn.clicked.connect(self._open_output_dir)
        layout.addWidget(open_output_btn)

        layout.addStretch()

        self.file_count_label = QLabel()
        self.file_count_label.setObjectName("fileCountLabel")
        layout.addWidget(self.file_count_label)

        self.main_layout.addWidget(card)

    # ================================================================
    #  Mode switching
    # ================================================================

    def _on_mode_changed(self, idx):
        self._current_mode = idx
        for i, btn in enumerate(self.mode_buttons):
            btn.setChecked(i == idx)
        self._refresh_source_mode()

    def _refresh_source_mode(self):
        self.bili_widget.setVisible(self._current_mode == self.MODE_BILI)
        self.wechat_widget.setVisible(self._current_mode == self.MODE_WECHAT)
        self.subtitle_widget.setVisible(self._current_mode == self.MODE_SUBTITLE)
        self.video_widget.setVisible(self._current_mode == self.MODE_VIDEO)
        if self._current_mode == self.MODE_WECHAT:
            self._refresh_wechat_controls()

    # ================================================================
    #  WeChat video scanner
    # ================================================================

    def _refresh_wechat_controls(self):
        wechat_dir = self.settings.get("wechat_files_dir", "")
        if wechat_dir:
            self.wechat_path_label.setText(f"当前目录：{wechat_dir}")
        else:
            self.wechat_path_label.setText(
                "还没有设置微信文件目录。请先点击“设置目录”，选择微信保存视频所在的文件夹。"
            )
        self.wechat_auto_check.blockSignals(True)
        self.wechat_auto_check.setChecked(self.settings.wechat_auto_summarize)
        self.wechat_auto_check.blockSignals(False)

    def _on_wechat_auto_changed(self, checked):
        self.settings.wechat_auto_summarize = bool(checked)
        self.settings.save()

    def _get_wechat_scan_limit(self) -> int:
        """Read and validate the scan limit from the editable input."""
        raw = self.wechat_limit_input.text().strip()
        try:
            val = int(raw)
            return max(1, min(val, 9999))
        except ValueError:
            return 10

    def _get_wechat_date_cutoff(self) -> float:
        """Return a UNIX timestamp cutoff based on the date filter combo."""
        import time as _time
        label = self.wechat_date_combo.currentText()
        now = _time.time()
        if label == "今天":
            return now - 86400
        if label == "近3天":
            return now - 86400 * 3
        if label == "近7天":
            return now - 86400 * 7
        if label == "近30天":
            return now - 86400 * 30
        return 0.0  # 不限

    def _scan_wechat_videos(self):
        self._refresh_wechat_controls()
        wechat_dir = self.settings.get("wechat_files_dir", "")
        if not wechat_dir:
            self.wechat_table.setRowCount(0)
            self.wechat_count_label.setText("请先设置微信文件目录")
            return
        if self._wechat_scan_worker and self._wechat_scan_worker.isRunning():
            self.wechat_count_label.setText("正在扫描中，请稍候...")
            self.append_log("扫描正在进行中，请等待完成后再点击。")
            return

        limit = self._get_wechat_scan_limit()
        self.settings.wechat_scan_limit = limit
        self.settings.save()

        self.scan_wechat_btn.setEnabled(False)
        self.wechat_count_label.setText("正在扫描...")
        # Show busy progress bar during scan
        self.progress_bar.setRange(0, 0)  # indeterminate / busy animation
        self.progress_label.setText("正在扫描微信视频...")
        self._wechat_scan_worker = WeChatScanWorker(wechat_dir, limit=limit)
        self._wechat_scan_worker.scan_done.connect(self._on_wechat_scan_done)
        self._wechat_scan_worker.progress.connect(self._on_wechat_scan_progress)
        self._wechat_scan_worker.error.connect(self._on_wechat_scan_error)
        self._wechat_scan_worker.finished.connect(self._on_wechat_scan_finished)
        self._wechat_scan_worker.start()

    def _on_wechat_scan_progress(self, found_count, current_path):
        self.wechat_count_label.setText(f"正在扫描... 已发现 {found_count} 个视频")
        self.progress_label.setText(f"正在扫描... 已发现 {found_count} 个视频")

    def _on_wechat_scan_finished(self):
        self.scan_wechat_btn.setEnabled(True)
        # Restore progress bar to normal state
        self.progress_bar.setRange(0, 1000)
        self.progress_bar.setValue(0)
        self.progress_label.setText("扫描完成")
        if self._wechat_scan_worker:
            self._wechat_scan_worker.deleteLater()
            self._wechat_scan_worker = None

    def _on_wechat_scan_error(self, message):
        self.wechat_count_label.setText("扫描失败")
        self.progress_label.setText("扫描失败")
        QMessageBox.warning(self, "扫描失败", message)

    def _on_wechat_scan_done(self, items):
        # Apply date filter client-side
        date_cutoff = self._get_wechat_date_cutoff()
        if date_cutoff > 0:
            items = [item for item in (items or []) if item.modified_ts >= date_cutoff]

        self.wechat_videos = list(items or [])
        processed = self.settings.get_wechat_processed_files()
        self.wechat_table.setRowCount(len(self.wechat_videos))

        auto_summarize = self.settings.wechat_auto_summarize
        import time as _time
        today_cutoff = _time.time() - 86400  # 24 hours ago

        for row, item in enumerate(self.wechat_videos):
            is_new = item.signature not in processed
            check_item = QTableWidgetItem("新" if is_new else "")
            check_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            # Auto-check today's new videos when auto-summarize is enabled
            auto_check = (
                auto_summarize
                and is_new
                and item.modified_ts >= today_cutoff
            )
            check_item.setCheckState(
                Qt.CheckState.Checked if auto_check else Qt.CheckState.Unchecked
            )
            check_item.setData(Qt.ItemDataRole.UserRole, item.signature)
            check_item.setData(Qt.ItemDataRole.UserRole + 1, str(item.path))

            # Truncate filename (e.g., abcdef123.mp4 -> abcdef12...mp4)
            name_text = item.name
            if len(name_text) > 15:
                stem = Path(item.name).stem
                ext = Path(item.name).suffix
                if len(stem) > 8:
                    name_text = f"{stem[:8]}...{ext}"

            name_item = QTableWidgetItem(name_text)
            name_item.setToolTip(item.name)

            # Use only last two levels for path display
            path_parts = list(item.path.parts)
            display_path = "/".join(path_parts[-3:]) if len(path_parts) >= 3 else str(item.path)
            path_item = QTableWidgetItem(display_path)
            path_item.setToolTip(str(item.path))

            self.wechat_table.setItem(row, 0, check_item)
            self.wechat_table.setItem(row, 1, QTableWidgetItem(self._format_file_size(item.size)))
            self.wechat_table.setItem(row, 2, QTableWidgetItem(self._format_timestamp(item.modified_ts)))
            self.wechat_table.setItem(row, 3, name_item)
            self.wechat_table.setItem(row, 4, path_item)

        new_count = sum(1 for item in self.wechat_videos if item.signature not in processed)
        today_new = sum(
            1 for item in self.wechat_videos
            if item.signature not in processed and item.modified_ts >= today_cutoff
        )
        self.wechat_count_label.setText(
            f"共 {len(self.wechat_videos)} 个视频，{new_count} 个未处理"
            + (f"，今天 {today_new} 个" if today_new else "")
        )

        # Auto-summarize: auto-start processing today's new videos
        if (
            auto_summarize
            and today_new > 0
            and not self.is_processing
        ):
            self.append_log(f"自动总结：发现 {today_new} 个今天的新视频，开始处理...")
            QTimer.singleShot(250, self._start_selected_wechat_videos)

    def _select_new_wechat_videos(self):
        processed = self.settings.get_wechat_processed_files()
        for row, item in enumerate(self.wechat_videos):
            check_item = self.wechat_table.item(row, 0)
            if check_item:
                check_item.setCheckState(
                    Qt.CheckState.Checked
                    if item.signature not in processed
                    else Qt.CheckState.Unchecked
                )

    def _clear_wechat_selection(self):
        for row in range(self.wechat_table.rowCount()):
            item = self.wechat_table.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Unchecked)

    def _selected_wechat_video_paths(self):
        paths = []
        signatures = set()
        for row in range(self.wechat_table.rowCount()):
            check_item = self.wechat_table.item(row, 0)
            if not check_item or check_item.checkState() != Qt.CheckState.Checked:
                continue
            path = check_item.data(Qt.ItemDataRole.UserRole + 1)
            signature = check_item.data(Qt.ItemDataRole.UserRole)
            if path:
                paths.append(Path(path))
            if signature:
                signatures.add(str(signature))
        return paths, signatures

    def _start_selected_wechat_videos(self):
        if self._current_mode != self.MODE_WECHAT:
            return
        self._on_start()

    @staticmethod
    def _format_file_size(size):
        size = float(size or 0)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024 or unit == "GB":
                return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
            size /= 1024

    @staticmethod
    def _format_timestamp(ts):
        try:
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts)))
        except Exception:
            return ""

    # ================================================================
    #  Runtime labels
    # ================================================================

    def _refresh_runtime_labels(self):
        model = self.settings.model or "未配置"
        self.model_label.setText(f"当前模型: {model}")

        # Count generated note stems across Markdown and HTML outputs.
        out = Path(self.settings.output_dir)
        count = 0
        if out.exists():
            note_stems = {
                f.with_suffix("").name
                for pattern in ("*.md", "*.html")
                for f in out.glob(pattern)
            }
            count = len(note_stems)
        self.file_count_label.setText(f"已生成 {count} 份笔记")

    def _update_account_badge(self):
        if self.account_manager.is_logged_in():
            username = self.account_manager.get_username()
            self.account_badge.setText(f"已登录 {username}" if username else "已登录")
            self.account_badge.setObjectName("activatedBadge")
            self.account_btn.setText("账号")
        else:
            self.account_badge.setText("未登录")
            self.account_badge.setObjectName("notActivatedBadge")
            self.account_btn.setText("登录")
        self.account_badge.style().unpolish(self.account_badge)
        self.account_badge.style().polish(self.account_badge)

    # ================================================================
    #  Account
    # ================================================================

    def check_license_on_start(self) -> bool:
        """Compatibility hook: the app now always opens the main window."""
        return True

    def _open_account_dialog(self, initial_mode: str = "login"):
        dlg = AccountDialog(self, self.account_manager, initial_mode=initial_mode)
        dlg.exec()
        self._update_account_badge()
        return self.account_manager.is_logged_in()

    def _on_account_button_clicked(self):
        if not self.account_manager.is_logged_in():
            self._open_account_dialog("login")
            return

        username = self.account_manager.get_username() or "当前账号"
        dlg = QMessageBox(self)
        dlg.setWindowTitle("账号")
        dlg.setIcon(QMessageBox.Icon.Information)
        dlg.setText(f"已登录：{username}")
        dlg.setInformativeText("开始生成前会自动联网校验账号状态。")
        logout_btn = dlg.addButton("退出登录", QMessageBox.ButtonRole.DestructiveRole)
        relogin_btn = dlg.addButton("重新登录", QMessageBox.ButtonRole.AcceptRole)
        dlg.addButton("关闭", QMessageBox.ButtonRole.RejectRole)
        dlg.exec()

        clicked = dlg.clickedButton()
        if clicked == logout_btn:
            self._run_account_action("logout", "正在退出登录...")
            self._update_account_badge()
        elif clicked == relogin_btn:
            self.account_manager.clear_session()
            self._update_account_badge()
            self._open_account_dialog("login")

    def _run_account_action(self, action: str, message: str):
        progress = QProgressDialog(message, None, 0, 0, self)
        progress.setWindowTitle("账号")
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setCancelButton(None)
        progress.setMinimumDuration(0)
        result_box = {"ok": False, "message": "", "error_code": ""}
        worker = AccountActionWorker(self.account_manager, action)

        def _finished(ok: bool, finished_message: str, error_code: str):
            result_box.update({"ok": ok, "message": finished_message, "error_code": error_code})
            progress.close()

        worker.finished_with_result.connect(_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()
        progress.exec()
        worker.wait(1000)
        return result_box

    def _verify_saved_account_session(self):
        result_box = self._run_account_action("verify", "正在校验账号状态...")
        self._update_account_badge()
        return result_box

    def _ensure_account_for_generation(self) -> bool:
        if self.account_manager.has_saved_session():
            result = self._verify_saved_account_session()
            if result["ok"]:
                return True
            if result["error_code"] in ("network_error", "server_error", "missing_url", "account_error"):
                QMessageBox.warning(self, "账号校验失败", result["message"] or "账号服务暂时不可用，请稍后重试。")
                return False
            self.append_log(result["message"] or "登录状态已失效，请重新登录。")

        logged_in = self._open_account_dialog("login")
        if logged_in:
            self.append_log("账号已登录，继续生成任务。")
        return logged_in

    # ================================================================
    #  Settings
    # ================================================================

    def _open_settings(self):
        dlg = SettingsDialog(self, self.settings)
        dlg.settings_saved.connect(self._on_settings_saved)
        dlg.exec()

    def _on_settings_saved(self):
        # Rebuild services with new settings
        self.summarizer = AISummarizer(self.settings)
        self.downloader = BiliDownloader(
            output_dir=str(self.settings.audio_dir),
            ffmpeg_path=self._resolve_ffmpeg(),
            settings=self.settings,
        )
        self.screenshotter = VideoScreenshotter(ffmpeg_path=self._resolve_ffmpeg())
        self.controller.summarizer = self.summarizer
        self.controller.downloader = self.downloader
        self.controller.screenshotter = self.screenshotter
        self.controller.transcript_service = self.controller._create_transcript_service()
        self.image_notes_check.setChecked(self.settings.enable_image_notes)
        self._refresh_wechat_controls()
        self._apply_theme(self.settings.get("ui_theme", "normal"))
        self._refresh_runtime_labels()
        self.append_log("设置已更新")

    def _apply_theme(self, theme_name: str):
        qss_path = Path(__file__).resolve().parent / "styles" / f"{theme_name}.qss"
        if not qss_path.exists():
            qss_path = Path(__file__).resolve().parent / "styles" / "normal.qss"
        app = QApplication.instance()
        if app and qss_path.exists():
            app.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    # ================================================================
    #  File browsing
    # ================================================================

    def _paste_url(self):
        clipboard = QApplication.clipboard()
        text = clipboard.text().strip() if clipboard else ""
        if text:
            self.url_entry.setText(text)

    def _on_scope_changed(self, scope_text):
        """当处理范围切换时，控制'选择分集'按钮的显示"""
        is_custom = scope_text == "自定义选集"
        self.episode_select_widget.setVisible(is_custom)
        if not is_custom:
            # 切换走时清空已选分集
            self._selected_episode_indices = []
            self.selected_episodes_label.setText("")

    def _on_select_episodes(self):
        """弹出分集选择对话框，先探测列表信息"""
        url = self.url_entry.text().strip()
        if not url:
            QMessageBox.warning(self, "提示", "请先输入在线视频链接")
            return

        self.select_episodes_btn.setEnabled(False)
        self.select_episodes_btn.setText("探测中...")
        self.append_log("正在探测分集/列表信息，请稍候...")

        import threading

        def _probe():
            try:
                clean_url = self.downloader.normalize_bilibili_url(
                    url, keep_page=False
                )
                probe = self.downloader.extract_info(clean_url, noplaylist=False)
                entries = probe.get("entries", [])
                playlist_title = probe.get("playlist_title", "合集")
                # 通过Qt信号回到主线程
                self._probe_result_signal.emit(entries, playlist_title)
            except Exception as e:
                self._probe_error_signal.emit(str(e))

        threading.Thread(target=_probe, daemon=True).start()

    def _on_probe_result(self, entries, playlist_title):
        """探测结果回调（主线程）"""
        self.select_episodes_btn.setEnabled(True)
        self.select_episodes_btn.setText("选择分集")

        if not entries:
            QMessageBox.warning(self, "提示", "未检测到分集/列表信息，该链接可能是单个视频")
            return

        # 弹出分集选择对话框
        dlg = EpisodeSelectorDialog(
            self,
            entries=entries,
            playlist_title=playlist_title,
            preselected=getattr(self, "_selected_episode_indices", []),
        )
        if dlg.exec():
            self._selected_episode_indices = dlg.get_selected_indices()
            count = len(self._selected_episode_indices)
            if count == 0:
                self.selected_episodes_label.setText("未选择任何分集")
            else:
                indices_str = ",".join(str(i) for i in self._selected_episode_indices)
                self.selected_episodes_label.setText(f"已选 {count} 集: {indices_str}")

    def _on_probe_error(self, error_msg):
        """探测失败回调（主线程）"""
        self.select_episodes_btn.setEnabled(True)
        self.select_episodes_btn.setText("选择分集")
        QMessageBox.critical(self, "探测失败", f"无法获取分集/列表信息:\n{error_msg}")
        self.append_log(f"探测失败: {error_msg}")

    def _format_file_list(self, files, max_display=3):
        """Format file list for display, truncating if too many."""
        names = [Path(f).name for f in files]
        if len(names) <= max_display:
            return f"已选择 {len(files)} 个文件: {', '.join(names)}"
        shown = ", ".join(names[:max_display])
        return f"已选择 {len(files)} 个文件: {shown} 等"

    def _browse_subtitle_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择字幕文件",
            str(self.settings.subtitles_dir),
            "字幕文件 (*.srt *.txt *.vtt);;所有文件 (*)",
        )
        if files:
            self.subtitle_files = [Path(f) for f in files]
            self.subtitle_file_label.setText(self._format_file_list(files))
            self.subtitle_file_label.setObjectName("fileCountLabel")
            self.subtitle_file_label.style().unpolish(self.subtitle_file_label)
            self.subtitle_file_label.style().polish(self.subtitle_file_label)

    def _browse_video_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "选择视频文件",
            str(self.settings.video_dir),
            "视频文件 (*.mp4 *.mkv *.avi *.flv *.mov *.wmv);;所有文件 (*)",
        )
        if files:
            self.video_files = [Path(f) for f in files]
            self.video_file_label.setText(self._format_file_list(files))
            self.video_file_label.setObjectName("fileCountLabel")
            self.video_file_label.style().unpolish(self.video_file_label)
            self.video_file_label.style().polish(self.video_file_label)

    # ================================================================
    #  Open directories
    # ================================================================

    def _open_output_dir(self):
        self._open_directory(self.settings.output_dir)

    def _open_subtitles_dir(self):
        self._open_directory(self.settings.subtitles_dir)

    def _open_directory(self, path):
        try:
            p = str(path)
            if os.name == "nt":
                os.startfile(p)
            else:
                webbrowser.open(f"file://{p}")
        except Exception as e:
            QMessageBox.critical(self, "打开失败", str(e))

    # ================================================================
    #  Processing
    # ================================================================

    def _cleanup_worker(self):
        """Safely clean up the previous worker thread before starting a new one."""
        if self._worker is not None:
            if self._worker.isRunning():
                self._worker.stop()
                self._worker.wait(3000)  # Wait up to 3 seconds
            self._worker.deleteLater()
            self._worker = None

    def _on_start(self):
        if not self._ensure_account_for_generation():
            return

        # Validate settings
        errors = self.settings.validate()
        if errors:
            QMessageBox.warning(self, "配置不完整", "\n".join(errors))
            return

        # Clean up any previous worker before creating a new one
        self._cleanup_worker()

        enable_images = self.image_notes_check.isChecked()
        self._active_wechat_signatures = set()

        if self._current_mode == self.MODE_BILI:
            url = self.url_entry.text().strip()
            if not url:
                QMessageBox.warning(self, "提示", "请输入在线视频链接")
                return
            scope = self.scope_combo.currentText()

            if scope == "自定义选集":
                selected = getattr(self, "_selected_episode_indices", [])
                if not selected:
                    QMessageBox.warning(
                        self, "提示", "请先点击【选择分集】选择要处理的分集"
                    )
                    return
                self._worker = ProcessingWorker(
                    self.controller,
                    "bili_url",
                    url=url,
                    scope=scope,
                    enable_images=enable_images,
                    episode_indices=selected,
                )
            else:
                self._worker = ProcessingWorker(
                    self.controller,
                    "bili_url",
                    url=url,
                    scope=scope,
                    enable_images=enable_images,
                )

        elif self._current_mode == self.MODE_WECHAT:
            paths, signatures = self._selected_wechat_video_paths()
            if not paths:
                QMessageBox.warning(self, "提示", "请先扫描并勾选微信视频文件")
                return
            self._active_wechat_signatures = set(signatures)
            self._worker = ProcessingWorker(
                self.controller,
                "video_files",
                video_files=paths,
                enable_images=enable_images,
            )

        elif self._current_mode == self.MODE_SUBTITLE:
            if not self.subtitle_files:
                QMessageBox.warning(self, "提示", "请先选择字幕文件")
                return

            self._worker = ProcessingWorker(
                self.controller,
                "subtitle_files",
                subtitle_files=self.subtitle_files,
            )

        elif self._current_mode == self.MODE_VIDEO:
            if not self.video_files:
                QMessageBox.warning(self, "提示", "请先选择视频文件")
                return
            self._worker = ProcessingWorker(
                self.controller,
                "video_files",
                video_files=self.video_files,
                enable_images=enable_images,
            )

        self._worker.error.connect(self._on_processing_error)
        self._worker.stopped.connect(self._on_processing_stopped)
        self._worker.finished.connect(self._cleanup_worker)
        self._worker.start()

    def _on_stop(self):
        if self._worker and self._worker.isRunning():
            self._stop_requested = True
            self.append_log("正在强制终止任务...")
            self.stop_btn.setEnabled(False)
            self._worker.stop()
            self._on_processing_stopped()
        else:
            self.append_log("没有正在运行的任务")

    def _on_processing_stopped(self):
        """Handle when processing is stopped by user (no results)."""
        self.is_processing = False
        self.start_btn.setEnabled(True)
        self.start_btn.setText("开始处理")
        self.stop_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_label.setText("已停止")
        self._active_wechat_signatures = set()
        if self._stop_requested:
            self.append_log("任务已强制停止")
            self._stop_requested = False

    def _on_processing_stopped_with_results(self, outputs):
        """Handle when processing is stopped by user."""
        self.is_processing = False
        self.start_btn.setEnabled(True)
        self.start_btn.setText("开始处理")
        self.stop_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.progress_label.setText("已停止")
        self._active_wechat_signatures = set()
        self._refresh_runtime_labels()
        if self._stop_requested:
            self.append_log("任务已强制停止")
            self._stop_requested = False

    # ================================================================
    #  Processing callbacks
    # ================================================================

    def _on_processing_started(self):
        self.is_processing = True
        self.start_btn.setEnabled(False)
        self.start_btn.setText("处理中...")
        self.stop_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_label.setText("处理中...")

    def _on_processing_finished(self, outputs):
        self.is_processing = False
        self.start_btn.setEnabled(True)
        self.start_btn.setText("开始处理")
        self.stop_btn.setEnabled(False)
        self.progress_bar.setValue(1000)
        self.progress_label.setText("处理完成")
        self.last_output_files = outputs
        self._refresh_runtime_labels()
        if self._active_wechat_signatures and outputs:
            self.settings.mark_wechat_processed(self._active_wechat_signatures)
            self.settings.save()
            self._active_wechat_signatures = set()

        # Show completion message
        count = len(outputs)
        if count > 0:
            output_paths = self._collect_output_paths(outputs)
            first_output = output_paths[0] if output_paths else None
            html_outputs = [p for p in output_paths if p.suffix.lower() == ".html"]
            msg = f"成功生成 {count} 份笔记"
            if output_paths:
                names = "\n".join(f"  {p.name}" for p in output_paths[:4])
                if len(output_paths) > 4:
                    names += f"\n  等 {len(output_paths)} 个文件"
                msg += f"\n\n最新文件:\n{names}"

            dlg = QMessageBox(self)
            dlg.setWindowTitle("处理完成")
            dlg.setIcon(QMessageBox.Icon.Information)
            dlg.setText(msg)
            dlg.addButton("确定", QMessageBox.ButtonRole.AcceptRole)
            open_html_btn = None
            if html_outputs:
                open_html_btn = dlg.addButton(
                    "打开HTML", QMessageBox.ButtonRole.ActionRole
                )
            dlg.exec()
            if open_html_btn is not None and dlg.clickedButton() == open_html_btn:
                self._open_file(html_outputs[0])

    def _on_processing_error(self, error_msg):
        self.is_processing = False
        self.start_btn.setEnabled(True)
        self.start_btn.setText("开始处理")
        self.stop_btn.setEnabled(False)
        self.progress_label.setText("处理出错")
        self._active_wechat_signatures = set()
        self.append_log(f"错误: {error_msg}")
        QMessageBox.critical(self, "处理出错", error_msg)

    def _on_progress_updated(self, ratio, text):
        self.progress_bar.setValue(int(ratio * 1000))
        self.progress_label.setText(text)

    # ================================================================
    #  Logging
    # ================================================================

    def append_log(self, text, from_logger=False):
        now = time.time()
        # Deduplicate rapid identical messages
        if text == self._last_log_text and (now - self._last_log_ts) < 0.5:
            return
        self._last_log_text = text
        self._last_log_ts = now

        timestamp = time.strftime("%H:%M:%S")
        self.log_box.append(f"[{timestamp}] {text}")
        self.log_box.moveCursor(QTextCursor.MoveOperation.End)

    def _collect_output_paths(self, outputs):
        paths = []
        for item in outputs or []:
            if not item:
                continue
            item_paths = []
            if len(item) >= 4 and item[3]:
                item_paths = item[3]
            elif item[0]:
                item_paths = [item[0]]
            for path in item_paths:
                if path:
                    paths.append(Path(path))
        return paths

    def _open_file(self, path):
        try:
            p = Path(path)
            if os.name == "nt":
                os.startfile(str(p))
            else:
                webbrowser.open(p.resolve().as_uri())
        except Exception as e:
            QMessageBox.critical(self, "打开失败", str(e))
