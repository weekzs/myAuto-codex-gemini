"""
Settings dialog for application configuration.
Warm, user-friendly layout with clear sections.
"""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QComboBox,
    QTextEdit,
    QTabWidget,
    QWidget,
    QRadioButton,
    QCheckBox,
    QFileDialog,
    QButtonGroup,
    QScrollArea,
    QFrame,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from pathlib import Path
from src.config.prompts import COMMON_PROMPTS
from src.config.settings import Settings


class SettingsDialog(QDialog):
    """Dialog for application settings."""

    settings_saved = pyqtSignal()
    THEME_LABELS = {
        "清爽蓝": "normal",
        "暖白灰": "warm",
        "森绿专业": "forest",
    }
    COOKIE_SITE_PRESETS = Settings.COOKIE_SITE_PRESETS
    COOKIE_SITE_LABELS = {
        preset["label"]: site_key
        for site_key, preset in COOKIE_SITE_PRESETS.items()
    }
    COOKIE_SOURCE_LABELS = {
        "自动读取浏览器 Cookie（推荐）": "browser",
        "手动粘贴 Cookie": "manual",
    }
    COOKIE_BROWSER_LABELS = {
        "Chrome": "chrome",
        "Edge": "edge",
        "Firefox": "firefox",
        "Brave": "brave",
        "Chromium": "chromium",
        "Vivaldi": "vivaldi",
        "Opera": "opera",
        "Safari": "safari",
        "Whale": "whale",
    }
    COMBO_ARROW_ICON = (
        Path(__file__).resolve().parents[1] / "styles" / "chevron-down.svg"
    )

    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self._cookie_site_values = {}
        self._current_cookie_site = None

        self.setWindowTitle("设置")
        self.setModal(True)
        self.setMinimumSize(640, 640)
        self.resize(700, 720)

        self._setup_ui()
        self._load_settings()

    def _style_combo_box(self, combo):
        """Use a stable popup font and explicit SVG arrow."""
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

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        # Title
        title = QLabel("应用设置")
        title.setObjectName("appTitle")
        layout.addWidget(title)

        hint = QLabel("配置 AI 服务、笔记风格、文件路径等参数")
        hint.setObjectName("hintLabel")
        layout.addWidget(hint)

        # Tab widget
        self.tabs = QTabWidget()
        self.tabs.addTab(self._create_api_tab(), "AI 服务")
        self.tabs.addTab(self._create_prompt_tab(), "笔记风格")
        self.tabs.addTab(self._create_path_tab(), "文件目录")
        self.tabs.addTab(self._create_download_auth_tab(), "下载认证")
        self.tabs.addTab(self._create_advanced_tab(), "高级选项")
        layout.addWidget(self.tabs, 1)

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("secondaryButton")
        cancel_btn.setMinimumWidth(100)
        cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(cancel_btn)

        save_btn = QPushButton("保存设置")
        save_btn.setObjectName("primaryButton")
        save_btn.setMinimumWidth(120)
        save_btn.setMinimumHeight(36)
        save_btn.clicked.connect(self._save_settings)
        btn_layout.addWidget(save_btn)

        layout.addLayout(btn_layout)

    # ── API Tab ─────────────────────────────────────────────

    def _create_api_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.api_key_entry = QLineEdit()
        self.api_key_entry.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_entry.setPlaceholderText("输入你的 API Key")
        self.api_key_entry.setMinimumHeight(32)
        form.addRow("API 密钥", self.api_key_entry)

        self.api_url_combo = QComboBox()
        self.api_url_combo.setEditable(True)
        self.api_url_combo.setMinimumHeight(32)
        self.api_url_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.api_url_combo.lineEdit().setPlaceholderText("如 https://api.deepseek.com")
        default_urls = [
            "https://api.deepseek.com",
            "https://api.openai.com/v1",
        ]
        api_history = self.settings.get("api_history", [])
        saved_urls = list(
            dict.fromkeys([h["url"] for h in api_history if h.get("url")])
        )
        all_urls = list(dict.fromkeys(saved_urls + default_urls))
        self.api_url_combo.addItems(all_urls)
        self.api_url_combo.currentTextChanged.connect(self._on_url_changed)
        self._style_combo_box(self.api_url_combo)
        form.addRow("API 地址", self.api_url_combo)

        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setMinimumHeight(32)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        default_models = [
            "deepseek-chat",
            "deepseek-reasoner",
            "gpt-4o-mini",
            "gpt-4o",
            "claude-opus-4-6",
            "claude-sonnet-4-6",
        ]
        saved_models = list(
            dict.fromkeys([h["model"] for h in api_history if h.get("model")])
        )
        all_models = list(dict.fromkeys(saved_models + default_models))
        self.model_combo.addItems(all_models)
        self._style_combo_box(self.model_combo)
        self.model_combo.setToolTip(
            "`deepseek-chat` 适合日常使用，`deepseek-reasoner` 更适合复杂推理。"
        )
        form.addRow("模型", self.model_combo)

        layout.addLayout(form)

        test_row = QHBoxLayout()
        test_row.addSpacing(2)
        test_btn = QPushButton("测试连接")
        test_btn.setObjectName("secondaryButton")
        test_btn.setMinimumWidth(110)
        test_btn.clicked.connect(self._test_api_connection)
        test_row.addWidget(test_btn)

        self.api_test_result_label = QLabel("")
        self.api_test_result_label.setObjectName("hintLabel")
        test_row.addWidget(self.api_test_result_label)
        test_row.addStretch()
        layout.addLayout(test_row)

        layout.addStretch()
        return widget

    # ── Prompt Tab ──────────────────────────────────────────

    def _create_prompt_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        layout.addWidget(QLabel("笔记详细度"))
        self.detail_group = QButtonGroup()

        self.detail_simple_radio = QRadioButton("简洁模式")
        self.detail_simple_radio.setToolTip("更快生成，聚焦核心内容，适合快速浏览。")
        self.detail_standard_radio = QRadioButton("标准模式")
        self.detail_standard_radio.setToolTip(
            "兼顾完整度和速度，保留必要背景、解释和复习结构。"
        )
        self.detail_detailed_radio = QRadioButton("详细模式")
        self.detail_detailed_radio.setToolTip("结构更完整，解释更充分，适合认真学习。")

        self.detail_group.addButton(self.detail_simple_radio, 0)
        self.detail_group.addButton(self.detail_standard_radio, 1)
        self.detail_group.addButton(self.detail_detailed_radio, 2)

        detail_row = QHBoxLayout()
        detail_row.addWidget(self.detail_simple_radio)
        detail_row.addWidget(self.detail_standard_radio)
        detail_row.addWidget(self.detail_detailed_radio)
        detail_row.addStretch()
        layout.addLayout(detail_row)

        self.detail_hint_label = QLabel("")
        self.detail_hint_label.setObjectName("hintLabel")
        layout.addWidget(self.detail_hint_label)
        self.detail_group.buttonClicked.connect(self._on_detail_level_changed)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("预设风格"))
        self.preset_combo = QComboBox()
        self.preset_combo.addItems(list(COMMON_PROMPTS.keys()))
        self.preset_combo.setMinimumWidth(280)
        self.preset_combo.setMinimumHeight(32)
        self._style_combo_box(self.preset_combo)
        preset_row.addWidget(self.preset_combo, 1)
        layout.addLayout(preset_row)

        self.include_solutions_check = QCheckBox("数学/解题视频生成完整解题过程")
        self.include_solutions_check.setToolTip(
            "开启后，AI 会尽量还原题目内容，并按步骤整理思路、推导、答案和易错点。"
        )
        layout.addWidget(self.include_solutions_check)

        layout.addWidget(QLabel("补充要求（可选）"))

        self.use_custom_only_check = QCheckBox("只用下方要求，忽略上方预设风格")
        self.use_custom_only_check.setToolTip(
            "适合你已经写好了明确要求，不想再叠加预设风格时使用。"
        )
        layout.addWidget(self.use_custom_only_check)

        self.custom_prompt_box = QTextEdit()
        self.custom_prompt_box.setMinimumHeight(72)
        self.custom_prompt_box.setMaximumHeight(110)
        self.custom_prompt_box.setPlaceholderText("在这里输入你的额外要求...")
        layout.addWidget(self.custom_prompt_box)

        compact_hint = QLabel("可直接选一个预设；有特殊需求时再补充说明。")
        compact_hint.setObjectName("hintLabel")
        layout.addWidget(compact_hint)

        layout.addStretch()
        return widget

    # ── Path Tab ────────────────────────────────────────────

    def _create_path_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        out_row = QHBoxLayout()
        self.output_dir_entry = QLineEdit()
        self.output_dir_entry.setMinimumHeight(32)
        out_row.addWidget(self.output_dir_entry)
        out_browse = QPushButton("浏览")
        out_browse.setObjectName("secondaryButton")
        out_browse.setMinimumWidth(80)
        out_browse.clicked.connect(self._browse_output_dir)
        out_row.addWidget(out_browse)
        form.addRow("笔记输出目录", out_row)

        sub_row = QHBoxLayout()
        self.subtitles_dir_entry = QLineEdit()
        self.subtitles_dir_entry.setMinimumHeight(32)
        sub_row.addWidget(self.subtitles_dir_entry)
        sub_browse = QPushButton("浏览")
        sub_browse.setObjectName("secondaryButton")
        sub_browse.setMinimumWidth(80)
        sub_browse.clicked.connect(self._browse_subtitles_dir)
        sub_row.addWidget(sub_browse)
        form.addRow("字幕目录", sub_row)

        wechat_row = QHBoxLayout()
        self.wechat_dir_entry = QLineEdit()
        self.wechat_dir_entry.setMinimumHeight(32)
        wechat_row.addWidget(self.wechat_dir_entry)
        wechat_browse = QPushButton("浏览")
        wechat_browse.setObjectName("secondaryButton")
        wechat_browse.setMinimumWidth(80)
        wechat_browse.clicked.connect(self._browse_wechat_dir)
        wechat_row.addWidget(wechat_browse)
        form.addRow("微信文件目录", wechat_row)

        layout.addLayout(form)

        self.wechat_auto_check = QCheckBox("自动总结微信新视频")
        self.wechat_auto_check.setToolTip(
            "开启后，主界面扫描到未处理过的新微信视频时会自动开始 ASR 和笔记生成。"
        )
        layout.addWidget(self.wechat_auto_check)

        path_hint = QLabel("图片目录会自动跟随笔记输出目录，无需单独设置。")
        path_hint.setObjectName("hintLabel")
        layout.addWidget(path_hint)

        layout.addStretch()
        return widget

    # ── Download Auth Tab ───────────────────────────────────

    def _create_download_auth_tab(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.cookie_source_combo = QComboBox()
        self.cookie_source_combo.addItems(list(self.COOKIE_SOURCE_LABELS.keys()))
        self.cookie_source_combo.setMinimumWidth(260)
        self.cookie_source_combo.setMinimumHeight(32)
        self._style_combo_box(self.cookie_source_combo)
        self.cookie_source_combo.currentTextChanged.connect(
            self._on_cookie_source_changed
        )
        form.addRow("认证方式", self.cookie_source_combo)

        self.cookie_browser_label = QLabel("浏览器")
        self.cookie_browser_combo = QComboBox()
        self.cookie_browser_combo.addItems(list(self.COOKIE_BROWSER_LABELS.keys()))
        self.cookie_browser_combo.setMinimumWidth(220)
        self.cookie_browser_combo.setMinimumHeight(32)
        self._style_combo_box(self.cookie_browser_combo)
        form.addRow(self.cookie_browser_label, self.cookie_browser_combo)

        self.cookie_site_label = QLabel("站点")
        self.cookie_site_combo = QComboBox()
        self.cookie_site_combo.addItems(list(self.COOKIE_SITE_LABELS.keys()))
        self.cookie_site_combo.setMinimumWidth(220)
        self.cookie_site_combo.setMinimumHeight(32)
        self._style_combo_box(self.cookie_site_combo)
        self.cookie_site_combo.currentTextChanged.connect(self._on_cookie_site_changed)
        form.addRow(self.cookie_site_label, self.cookie_site_combo)

        self.site_cookie_label = QLabel("Cookie")
        self.site_cookie_entry = QLineEdit()
        self.site_cookie_entry.setEchoMode(QLineEdit.EchoMode.Password)
        self.site_cookie_entry.setMinimumHeight(32)
        self.site_cookie_entry.setClearButtonEnabled(True)
        form.addRow(self.site_cookie_label, self.site_cookie_entry)

        self.show_site_cookie_label = QLabel("")
        self.show_site_cookie_check = QCheckBox("显示 Cookie")
        self.show_site_cookie_check.toggled.connect(
            self._on_show_site_cookie_toggled
        )
        form.addRow(self.show_site_cookie_label, self.show_site_cookie_check)

        layout.addLayout(form)

        hint = QLabel(
            ""
        )
        self.cookie_hint_label = hint
        self.cookie_hint_label.setObjectName("hintLabel")
        self.cookie_hint_label.setWordWrap(True)
        layout.addWidget(self.cookie_hint_label)

        layout.addStretch()
        return widget

    # ── Advanced Tab ────────────────────────────────────────

    def _create_advanced_tab(self):
        # Wrap in scroll area to prevent overflow on small screens
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        self.theme_combo = QComboBox()
        self.theme_combo.addItems(list(self.THEME_LABELS.keys()))
        self.theme_combo.setMaximumWidth(180)
        self.theme_combo.setMinimumHeight(32)
        self._style_combo_box(self.theme_combo)
        form.addRow("界面风格", self.theme_combo)

        self.concurrent_combo = QComboBox()
        self.concurrent_combo.addItems(["1", "2", "3", "4", "5"])
        self.concurrent_combo.setMaximumWidth(120)
        self.concurrent_combo.setMinimumHeight(32)
        self._style_combo_box(self.concurrent_combo)
        self.concurrent_combo.setToolTip("低配电脑建议选择 1-2。")
        form.addRow("AI 并发数", self.concurrent_combo)

        max_tokens_row = QHBoxLayout()
        self.max_tokens_input = QLineEdit()
        self.max_tokens_input.setPlaceholderText("留空或填 0 = 自动")
        self.max_tokens_input.setMinimumWidth(160)
        self.max_tokens_input.setMinimumHeight(32)
        max_tokens_row.addWidget(self.max_tokens_input)
        max_tokens_row.addStretch()
        self.max_tokens_input.setToolTip(
            "默认建议留空，程序会根据模型和内容长度自动估算更稳的输出预算。"
        )
        form.addRow("最大输出 Tokens", max_tokens_row)

        self.continuation_rounds_combo = QComboBox()
        self.continuation_rounds_combo.addItems(["0", "1", "2", "3"])
        self.continuation_rounds_combo.setMaximumWidth(120)
        self.continuation_rounds_combo.setMinimumHeight(32)
        self._style_combo_box(self.continuation_rounds_combo)
        self.continuation_rounds_combo.setToolTip("建议 1-2 次，过多会变慢。")
        form.addRow("自动续写轮次", self.continuation_rounds_combo)

        self.video_quality_combo = QComboBox()
        self.video_quality_combo.addItems(["480p", "720p", "1080p"])
        self.video_quality_combo.setMaximumWidth(160)
        self.video_quality_combo.setMinimumHeight(32)
        self._style_combo_box(self.video_quality_combo)
        form.addRow("截图视频画质", self.video_quality_combo)

        self.screenshot_count_combo = QComboBox()
        self.screenshot_count_combo.addItems(["few", "auto", "many"])
        self.screenshot_count_combo.setMaximumWidth(160)
        self.screenshot_count_combo.setMinimumHeight(32)
        self._style_combo_box(self.screenshot_count_combo)
        self.screenshot_count_combo.setToolTip(
            "few: 3-6 张，auto: 6-12 张，many: 10-15 张。"
        )
        form.addRow("图文笔记截图数量", self.screenshot_count_combo)

        layout.addLayout(form)

        self.auto_optimize_check = QCheckBox("智能自动优化长内容")
        self.auto_optimize_check.setToolTip(
            "根据字幕长度和详细模式自动调整分段大小、Tokens 预算和续写策略。"
        )
        layout.addWidget(self.auto_optimize_check)

        self.auto_chunk_check = QCheckBox("长内容自动分段总结")
        self.auto_chunk_check.setToolTip(
            "超长字幕会先分段生成局部笔记，再自动汇总，降低报错和截断概率。"
        )
        layout.addWidget(self.auto_chunk_check)

        self.auto_continue_check = QCheckBox("检测截断后自动续写")
        self.auto_continue_check.setToolTip(
            "当模型输出看起来没写完时，自动补发续写请求。"
        )
        layout.addWidget(self.auto_continue_check)

        self.save_chunk_check = QCheckBox("保存分段中间笔记")
        self.save_chunk_check.setToolTip(
            "保存每个分段的局部摘要，适合超长课程做细节复查。"
        )
        layout.addWidget(self.save_chunk_check)

        self.enable_timestamps_check = QCheckBox("在笔记中添加视频跳转链接")
        self.enable_timestamps_check.setToolTip(
            "开启后章节标题会附带视频时间点，方便回看原视频。"
        )
        layout.addWidget(self.enable_timestamps_check)

        layout.addStretch()
        scroll.setWidget(widget)
        return scroll

    def _load_settings(self):
        # API tab
        self.api_key_entry.setText(self.settings.api_key)
        self.api_url_combo.setCurrentText(self.settings.api_base_url)
        self.model_combo.setCurrentText(self.settings.model)

        # Prompt tab
        if self.settings.note_detail_level == "detailed":
            self.detail_detailed_radio.setChecked(True)
        elif self.settings.note_detail_level == "simple":
            self.detail_simple_radio.setChecked(True)
        else:
            self.detail_standard_radio.setChecked(True)
        self._on_detail_level_changed()

        saved_preset = self.settings.get("preset_prompt_key", "详细笔记（推荐）")
        if saved_preset in COMMON_PROMPTS:
            self.preset_combo.setCurrentText(saved_preset)
        else:
            self.preset_combo.setCurrentText("详细笔记（推荐）")

        self.custom_prompt_box.setPlainText(self.settings.get("extra_requirement", ""))
        self.use_custom_only_check.setChecked(
            self.settings.get("use_custom_only", False)
        )
        self.include_solutions_check.setChecked(
            self.settings.get("note_include_solutions", True)
        )

        # Path tab
        self.output_dir_entry.setText(str(self.settings.output_dir))
        self.subtitles_dir_entry.setText(str(self.settings.subtitles_dir))
        wechat_dir = self.settings.get("wechat_files_dir", "")
        self.wechat_dir_entry.setText(str(wechat_dir or ""))
        self.wechat_auto_check.setChecked(
            self.settings.get("wechat_auto_summarize", False)
        )

        # Download auth tab
        self._cookie_site_values = self._normalized_site_cookie_values(
            self.settings.get("yt_dlp_site_cookies", {})
        )
        source_value = str(
            self.settings.get("yt_dlp_cookie_source", "browser") or "browser"
        ).strip()
        source_label = next(
            (
                label
                for label, value in self.COOKIE_SOURCE_LABELS.items()
                if value == source_value
            ),
            "自动读取浏览器 Cookie（推荐）",
        )
        self.cookie_source_combo.blockSignals(True)
        self.cookie_source_combo.setCurrentText(source_label)
        self.cookie_source_combo.blockSignals(False)

        browser_value = str(
            self.settings.get("yt_dlp_cookie_browser", "chrome") or "chrome"
        ).strip().lower()
        browser_label = next(
            (
                label
                for label, value in self.COOKIE_BROWSER_LABELS.items()
                if value == browser_value
            ),
            "Chrome",
        )
        self.cookie_browser_combo.setCurrentText(browser_label)

        default_site_label = self.COOKIE_SITE_PRESETS["youtube"]["label"]
        self.cookie_site_combo.blockSignals(True)
        self.cookie_site_combo.setCurrentText(default_site_label)
        self.cookie_site_combo.blockSignals(False)
        self._current_cookie_site = "youtube"
        self._load_cookie_site("youtube")
        self._on_cookie_source_changed()

        # Advanced tab
        current_theme = self.settings.get("ui_theme", "normal")
        theme_label = next(
            (
                label
                for label, value in self.THEME_LABELS.items()
                if value == current_theme
            ),
            "清爽蓝",
        )
        self.theme_combo.setCurrentText(theme_label)
        self.concurrent_combo.setCurrentText(
            str(self.settings.get("max_concurrent_ai", 2))
        )
        saved_tokens = int(self.settings.get("max_tokens", 0) or 0)
        self.max_tokens_input.setText("" if saved_tokens <= 0 else str(saved_tokens))
        self.auto_optimize_check.setChecked(
            self.settings.get("auto_optimize_long_content", True)
        )
        self.auto_chunk_check.setChecked(self.settings.get("auto_chunk_summary", True))
        self.auto_continue_check.setChecked(
            self.settings.get("auto_continue_summary", True)
        )
        self.continuation_rounds_combo.setCurrentText(
            str(self.settings.get("continuation_rounds", 2))
        )
        self.save_chunk_check.setChecked(
            self.settings.get("save_chunk_summaries", False)
        )
        self.video_quality_combo.setCurrentText(self.settings.video_quality)
        self.screenshot_count_combo.setCurrentText(
            self.settings.get("screenshot_count", "auto")
        )
        self.enable_timestamps_check.setChecked(
            self.settings.get("enable_video_timestamps", False)
        )

    def _on_detail_level_changed(self, *_args):
        if self.detail_detailed_radio.isChecked():
            self.detail_hint_label.setText("详细模式：内容更完整，适合认真学习")
            self.detail_hint_label.setObjectName("successLabel")
        elif self.detail_simple_radio.isChecked():
            self.detail_hint_label.setText("简洁模式：更快生成，适合快速浏览")
            self.detail_hint_label.setObjectName("successLabel")
        else:
            self.detail_hint_label.setText("标准模式：完整但不冗长，适合大多数视频")
            self.detail_hint_label.setObjectName("successLabel")
        self._refresh_style(self.detail_hint_label)

    def _on_url_changed(self, url):
        """URL 切换时，自动联动对应的模型"""
        if not url:
            return
        api_history = self.settings.get("api_history", [])
        # 查找该 URL 对应的模型
        matched = next((h for h in api_history if h.get("url") == url), None)
        if matched and matched.get("model"):
            self.model_combo.setCurrentText(matched["model"])

    def _normalized_site_cookie_values(self, values):
        values = values if isinstance(values, dict) else {}
        return {
            site_key: str(values.get(site_key, "") or "")
            for site_key in self.COOKIE_SITE_PRESETS
        }

    def _selected_cookie_site(self):
        return self.COOKIE_SITE_LABELS.get(
            self.cookie_site_combo.currentText(), "youtube"
        )

    def _selected_cookie_source(self):
        return self.COOKIE_SOURCE_LABELS.get(
            self.cookie_source_combo.currentText(), "browser"
        )

    def _selected_cookie_browser(self):
        return self.COOKIE_BROWSER_LABELS.get(
            self.cookie_browser_combo.currentText(), "chrome"
        )

    def _store_current_cookie_site(self):
        if self._current_cookie_site:
            self._cookie_site_values[self._current_cookie_site] = (
                self.site_cookie_entry.text().strip()
            )

    def _load_cookie_site(self, site_key: str):
        preset = self.COOKIE_SITE_PRESETS.get(site_key, {})
        self.site_cookie_entry.setPlaceholderText(
            preset.get("placeholder", "粘贴 Request Headers 中的 Cookie")
        )
        self.site_cookie_entry.setText(self._cookie_site_values.get(site_key, ""))
        self._update_cookie_hint()

    def _on_cookie_site_changed(self, *_args):
        self._store_current_cookie_site()
        self._current_cookie_site = self._selected_cookie_site()
        self._load_cookie_site(self._current_cookie_site)

    def _on_cookie_source_changed(self, *_args):
        is_browser = self._selected_cookie_source() == "browser"
        browser_widgets = [self.cookie_browser_label, self.cookie_browser_combo]
        manual_widgets = [
            self.cookie_site_label,
            self.cookie_site_combo,
            self.site_cookie_label,
            self.site_cookie_entry,
            self.show_site_cookie_label,
            self.show_site_cookie_check,
        ]
        for widget in browser_widgets:
            widget.setVisible(is_browser)
        for widget in manual_widgets:
            widget.setVisible(not is_browser)
        self._update_cookie_hint()

    def _update_cookie_hint(self):
        if self._selected_cookie_source() == "browser":
            self.cookie_hint_label.setText(
                "推荐：程序会让 yt-dlp 直接读取所选浏览器的 Cookie，不在本软件里保存 Cookie 内容。"
                "请先在该浏览器登录 B站 / YouTube；如果提示浏览器 Cookie 数据库被占用，"
                "请先关闭浏览器后重试。"
            )
            return

        site_key = self._current_cookie_site or self._selected_cookie_site()
        preset = self.COOKIE_SITE_PRESETS.get(site_key, {})
        self.cookie_hint_label.setText(
            "兜底方式：手动粘贴的 Cookie 会保存到本地配置文件，请只在自动读取失败时使用。"
            + preset.get("hint", "")
        )

    def _on_show_site_cookie_toggled(self, checked: bool):
        self.site_cookie_entry.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )

    def _browse_output_dir(self):
        path = QFileDialog.getExistingDirectory(
            self, "选择笔记输出目录", str(self.settings.output_dir)
        )
        if path:
            self.output_dir_entry.setText(path)

    def _browse_subtitles_dir(self):
        path = QFileDialog.getExistingDirectory(
            self, "选择字幕目录", str(self.settings.subtitles_dir)
        )
        if path:
            self.subtitles_dir_entry.setText(path)

    def _browse_wechat_dir(self):
        start_dir = self.settings.get("wechat_files_dir", "") or str(
            Path.home() / "Documents"
        )
        path = QFileDialog.getExistingDirectory(
            self, "选择微信文件目录", str(start_dir)
        )
        if path:
            self.wechat_dir_entry.setText(path)

    def _test_api_connection(self):
        from src.summarizer.ai_summarizer import AISummarizer
        from src.gui_pyqt.workers import APITestWorker

        old_key = self.settings.api_key
        old_url = self.settings.api_base_url
        old_model = self.settings.model

        self.settings.api_key = self.api_key_entry.text().strip()
        self.settings.api_base_url = self.api_url_combo.currentText().strip()
        self.settings.model = self.model_combo.currentText()

        if not self.settings.api_key:
            self._show_test_result("请先填写 API 密钥", False)
            return
        if not self.settings.api_base_url:
            self._show_test_result("请先填写 API 地址", False)
            return

        self.api_test_result_label.setText("测试中...")
        self.api_test_result_label.setObjectName("hintLabel")
        self._refresh_style(self.api_test_result_label)

        summarizer = AISummarizer(self.settings)
        self.test_worker = APITestWorker(summarizer)
        self.test_worker.success.connect(self._on_api_test_result)
        self.test_worker.test_done.connect(
            lambda: self._restore_api_settings(old_key, old_url, old_model)
        )
        self.test_worker.start()

    def _show_test_result(self, text, success):
        self.api_test_result_label.setText(text)
        self.api_test_result_label.setObjectName(
            "successLabel" if success else "errorLabel"
        )
        self._refresh_style(self.api_test_result_label)

    def _on_api_test_result(self, success):
        if success:
            self._show_test_result("连接成功", True)
        else:
            self._show_test_result("连接失败，请检查配置", False)

    def _restore_api_settings(self, old_key, old_url, old_model):
        self.settings.api_key = old_key
        self.settings.api_base_url = old_url
        self.settings.model = old_model

    def _refresh_style(self, widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _save_settings(self):
        # API
        api_url = self.api_url_combo.currentText().strip()
        api_model = self.model_combo.currentText().strip()

        self.settings.api_key = self.api_key_entry.text().strip()
        self.settings.api_base_url = api_url
        self.settings.model = api_model

        # 保存到历史记录
        if api_url and api_model:
            api_history = self.settings.get("api_history", [])
            # 检查是否已存在相同配置
            existing = next(
                (
                    h
                    for h in api_history
                    if h.get("url") == api_url and h.get("model") == api_model
                ),
                None,
            )
            if not existing:
                api_history.insert(0, {"url": api_url, "model": api_model})
                # 限制历史记录数量
                api_history = api_history[:10]
                self.settings.set("api_history", api_history)

        # Prompt
        if self.detail_detailed_radio.isChecked():
            self.settings.note_detail_level = "detailed"
        elif self.detail_simple_radio.isChecked():
            self.settings.note_detail_level = "simple"
        else:
            self.settings.note_detail_level = "standard"
        preset_key = self.preset_combo.currentText()
        self.settings.set("preset_prompt_key", preset_key)

        extra = self.custom_prompt_box.toPlainText().strip()
        self.settings.set("extra_requirement", extra)
        self.settings.set("use_custom_only", self.use_custom_only_check.isChecked())
        self.settings.set(
            "note_include_solutions", self.include_solutions_check.isChecked()
        )

        preset_content = COMMON_PROMPTS.get(preset_key, "")
        if extra and preset_content:
            final = preset_content + f"\n\n额外要求：{extra}"
        elif extra:
            final = extra
        else:
            final = preset_content
        self.settings.set("custom_prompt", final)

        # Paths
        self.settings.set_output_dir(self.output_dir_entry.text().strip())
        self.settings.set_subtitles_dir(self.subtitles_dir_entry.text().strip())
        self.settings.set_wechat_files_dir(self.wechat_dir_entry.text().strip())
        self.settings.wechat_auto_summarize = self.wechat_auto_check.isChecked()

        # Download auth
        self._store_current_cookie_site()
        self.settings.set("yt_dlp_cookie_source", self._selected_cookie_source())
        self.settings.set("yt_dlp_cookie_browser", self._selected_cookie_browser())
        self.settings.set(
            "yt_dlp_site_cookies",
            self._normalized_site_cookie_values(self._cookie_site_values),
        )

        # Advanced
        self.settings.set(
            "ui_theme", self.THEME_LABELS.get(self.theme_combo.currentText(), "normal")
        )
        self.settings.set("max_concurrent_ai", int(self.concurrent_combo.currentText()))
        try:
            raw_tokens = self.max_tokens_input.text().strip()
            if raw_tokens == "":
                tokens_val = 0
            else:
                tokens_val = int(raw_tokens)
            if 0 < tokens_val < 1000:
                tokens_val = 1000
            self.settings.set("max_tokens", tokens_val)
        except ValueError:
            self.settings.set("max_tokens", 0)
        self.settings.set(
            "auto_optimize_long_content", self.auto_optimize_check.isChecked()
        )
        self.settings.set("auto_chunk_summary", self.auto_chunk_check.isChecked())
        self.settings.set("auto_continue_summary", self.auto_continue_check.isChecked())
        self.settings.set(
            "continuation_rounds", int(self.continuation_rounds_combo.currentText())
        )
        self.settings.set("save_chunk_summaries", self.save_chunk_check.isChecked())
        self.settings.video_quality = self.video_quality_combo.currentText()
        self.settings.set("screenshot_count", self.screenshot_count_combo.currentText())
        self.settings.set(
            "enable_video_timestamps", self.enable_timestamps_check.isChecked()
        )
        self.settings.image_storage_mode = "beside_markdown"

        self.settings.save()
        self.settings_saved.emit()
        self.accept()
