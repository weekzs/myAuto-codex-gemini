"""LingYi Notes maintenance frontend.

The desktop app now uses Cloudflare Pages + Workers + D1 for account service.
This tool intentionally contains no local FastAPI, Docker, frp, or SQLite
account-service fallback.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import webbrowser
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
ENV_EXAMPLE_PATH = ROOT_DIR / ".env.example"
DEPLOY_DOC = ROOT_DIR / "docs" / "在线账号服务部署文档.md"
ACCOUNT_WORKER_DIR = ROOT_DIR / "deploy" / "cloudflare" / "account-worker"
ADMIN_PAGES_DIR = ROOT_DIR / "deploy" / "cloudflare" / "admin-pages"


ENV_FIELDS: tuple[tuple[str, str, str, str], ...] = (
    ("DEEPSEEK_API_KEY", "AI API Key", "", "桌面端生成笔记使用的 API Key。"),
    ("DEEPSEEK_BASE_URL", "AI 接口地址", "https://api.deepseek.com", "OpenAI 兼容接口地址。"),
    ("DEEPSEEK_MODEL", "AI 模型", "deepseek-chat", "生成笔记使用的模型名。"),
    ("LINGYI_PUBLIC_DOMAIN", "公网域名", "weekzs.xyz", "Cloudflare 上绑定的正式域名。"),
    (
        "LINGYI_ACCOUNT_API_BASE_URL",
        "桌面端账号接口",
        "https://weekzs.xyz/api/v1/account",
        "客户端登录、注册和会话校验的接口根地址。",
    ),
    ("CLOUDFLARE_ACCOUNT_ID", "Cloudflare Account ID", "", "Wrangler 部署时可使用的账号 ID。"),
    ("LINGYI_CLOUDFLARE_WORKER_NAME", "Worker 名称", "lingyi-account-api", "账号 API Worker 名称。"),
    ("LINGYI_CLOUDFLARE_PAGES_PROJECT", "Pages 项目", "lingyi-admin", "后台页面 Pages 项目名称。"),
    ("LINGYI_CLOUDFLARE_D1_DATABASE_NAME", "D1 数据库名", "lingyi-account", "Cloudflare D1 数据库名。"),
    ("LINGYI_CLOUDFLARE_D1_DATABASE_ID", "D1 Database ID", "", "创建 D1 后填入 wrangler.toml。"),
    ("LINGYI_CODE_HASH_PEPPER", "兑换码 Pepper", "", "正式值请用 wrangler secret put 写入 Cloudflare。"),
    ("SESSION_SECRET", "Session Secret", "", "正式值请用 wrangler secret put SESSION_SECRET 写入 Cloudflare。"),
    ("LINGYI_ASR_USE_CACHE", "ASR 使用缓存", "1", "1 表示复用本地转写缓存。"),
    ("LINGYI_ASR_REQUEST_TIMEOUT", "ASR 请求超时", "15", "普通 ASR 请求超时秒数。"),
    ("LINGYI_ASR_UPLOAD_TIMEOUT", "ASR 上传超时", "30", "上传视频片段超时秒数。"),
    ("LINGYI_ASR_POLL_INTERVAL", "ASR 轮询间隔", "1", "查询转写结果的轮询间隔秒数。"),
    ("LINGYI_ASR_MAX_WAIT_SECONDS", "ASR 最大等待秒数", "600", "等待单次转写完成的最长秒数，长视频可调大。"),
    ("LINGYI_BUILD_PROTECT", "打包保护方式", "pyarmor", "none 为普通打包，pyarmor 为预留加固选项。"),
    ("LINGYI_BUILD_VERSION", "打包版本", "6.1.0", "Windows 打包时使用的软件版本号。"),
)

ENV_FIELD_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("桌面 AI 配置", ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL")),
    (
        "Cloudflare 账号服务",
        (
            "LINGYI_PUBLIC_DOMAIN",
            "LINGYI_ACCOUNT_API_BASE_URL",
            "CLOUDFLARE_ACCOUNT_ID",
            "LINGYI_CLOUDFLARE_WORKER_NAME",
            "LINGYI_CLOUDFLARE_PAGES_PROJECT",
            "LINGYI_CLOUDFLARE_D1_DATABASE_NAME",
            "LINGYI_CLOUDFLARE_D1_DATABASE_ID",
        ),
    ),
    ("Workers Secrets 名称记录", ("LINGYI_CODE_HASH_PEPPER", "SESSION_SECRET")),
    (
        "ASR 转写",
        (
            "LINGYI_ASR_USE_CACHE",
            "LINGYI_ASR_REQUEST_TIMEOUT",
            "LINGYI_ASR_UPLOAD_TIMEOUT",
            "LINGYI_ASR_POLL_INTERVAL",
            "LINGYI_ASR_MAX_WAIT_SECONDS",
        ),
    ),
    ("Windows 打包", ("LINGYI_BUILD_PROTECT", "LINGYI_BUILD_VERSION")),
)

ENV_FIELD_LABELS = {key: label for key, label, _default, _help in ENV_FIELDS}
ENV_FIELD_DEFAULTS = {key: default for key, _label, default, _help in ENV_FIELDS}
ENV_FIELD_HELP = {key: help_text for key, _label, _default, help_text in ENV_FIELDS}


MANAGER_QSS = """
QMainWindow { background-color: #f4f7fb; }
QFrame#managerCard, QGroupBox {
    background-color: #ffffff;
    border: 1px solid #d9e2ef;
    border-radius: 8px;
}
QGroupBox {
    margin-top: 18px;
    padding: 16px 12px 12px 12px;
    font-weight: 800;
    color: #102033;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 6px;
}
QLabel#managerTitle {
    color: #102033;
    font-size: 24px;
    font-weight: 900;
}
QLabel#managerSubtitle, QLabel#managerHint, QLabel#fieldHelp {
    color: #667085;
}
QLabel#managerSection {
    color: #102033;
    font-size: 16px;
    font-weight: 900;
}
QLabel#fieldLabel {
    color: #25324a;
    font-weight: 800;
}
QLineEdit, QComboBox {
    min-height: 34px;
    border: 1px solid #c7d3e2;
    border-radius: 6px;
    padding: 4px 10px;
    background: #ffffff;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #2563eb;
}
QPushButton {
    min-height: 36px;
    border-radius: 6px;
    padding: 0 14px;
    font-weight: 800;
    color: #20304a;
    background: #f8fafc;
    border: 1px solid #c7d3e2;
}
QPushButton:hover { background: #eef4ff; }
QPushButton#primaryButton {
    color: #ffffff;
    background: #2563eb;
    border-color: #2563eb;
}
QPushButton#primaryButton:hover { background: #1d4ed8; }
QPlainTextEdit#managerLog {
    color: #dbeafe;
    background: #101827;
    border: 0;
    border-radius: 8px;
    padding: 10px;
    font-family: Consolas, "Microsoft YaHei";
}
"""


def _strip_env_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def read_env_file(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = _strip_env_quotes(value)
    return values


def format_env_value(value: str) -> str:
    value = str(value or "")
    if value == "":
        return ""
    if any(ch.isspace() for ch in value) or "#" in value:
        return '"' + value.replace('"', '\\"') + '"'
    return value


def write_env_file(values: dict[str, str], path: Path = ENV_PATH) -> None:
    known = {key for key, _label, _default, _help in ENV_FIELDS}
    sections = [
        ("桌面端 AI 设置", ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL")),
        ("公网域名与桌面端账号接口", ("LINGYI_PUBLIC_DOMAIN", "LINGYI_ACCOUNT_API_BASE_URL")),
        (
            "Cloudflare 部署信息",
            (
                "CLOUDFLARE_ACCOUNT_ID",
                "LINGYI_CLOUDFLARE_WORKER_NAME",
                "LINGYI_CLOUDFLARE_PAGES_PROJECT",
                "LINGYI_CLOUDFLARE_D1_DATABASE_NAME",
                "LINGYI_CLOUDFLARE_D1_DATABASE_ID",
            ),
        ),
        ("Workers Secrets 名称记录", ("LINGYI_CODE_HASH_PEPPER", "SESSION_SECRET")),
        (
            "ASR",
            (
                "LINGYI_ASR_USE_CACHE",
                "LINGYI_ASR_REQUEST_TIMEOUT",
                "LINGYI_ASR_UPLOAD_TIMEOUT",
                "LINGYI_ASR_POLL_INTERVAL",
                "LINGYI_ASR_MAX_WAIT_SECONDS",
            ),
        ),
        ("Windows 打包", ("LINGYI_BUILD_PROTECT", "LINGYI_BUILD_VERSION")),
    ]
    lines = [
        "# 凌一笔记本机环境",
        "# This file is local-only. Do not publish it or put it in client packages.",
    ]
    for title, keys in sections:
        lines.extend(["", f"# {title}"])
        for key in keys:
            lines.append(f"{key}={format_env_value(values.get(key, ''))}")
    legacy_keys = {
        "LINGYI_ACCOUNT_SERVICE_HOST",
        "LINGYI_ACCOUNT_SERVICE_PORT",
        "LINGYI_ACTIVATION_DB",
        "LINGYI_ACTIVATION_EXPORT_DIR",
        "LINGYI_ACTIVATION_PRIVATE_KEY_FILE",
        "LINGYI_ACTIVATION_API_URL",
        "LINGYI_ACTIVATION_PUBLIC_KEY_PEM",
    }
    extra = sorted(key for key in values if key and key not in known and key not in legacy_keys)
    if extra:
        lines.extend(["", "# 其他保留项"])
        for key in extra:
            lines.append(f"{key}={format_env_value(values.get(key, ''))}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def merged_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update(read_env_file())
    if extra:
        env.update({key: str(value) for key, value in extra.items()})
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def open_path(path: Path) -> None:
    if path.exists() and path.is_file():
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    path.mkdir(parents=True, exist_ok=True)
    os.startfile(str(path))  # type: ignore[attr-defined]


@dataclass
class CommandSpec:
    title: str
    command: list[str]
    cwd: Path = ROOT_DIR
    env: dict[str, str] | None = None


class ProcessWorker(QThread):
    output = pyqtSignal(str)
    finished_with_result = pyqtSignal(int)

    def __init__(self, spec: CommandSpec):
        super().__init__()
        self.spec = spec

    def run(self):
        self.output.emit(f"\n=== {self.spec.title} ===")
        self.output.emit(" ".join(self.spec.command))
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            process = subprocess.Popen(
                self.spec.command,
                cwd=str(self.spec.cwd),
                env=self.spec.env or merged_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            assert process.stdout is not None
            for line in process.stdout:
                self.output.emit(line.rstrip())
            code = process.wait()
            self.output.emit(f"[EXIT] {code}")
            self.finished_with_result.emit(code)
        except Exception as exc:
            self.output.emit(f"[ERROR] {exc}")
            self.finished_with_result.emit(1)


class BuildWorker(QThread):
    output = pyqtSignal(str)
    finished_with_result = pyqtSignal(int)

    def __init__(self, version: str):
        super().__init__()
        self.version = version.strip() or "6.1.0"

    def run(self):
        try:
            env = merged_env({"LINGYI_BUILD_VERSION": self.version})
            command = [sys.executable, "-m", "PyInstaller", "--clean", "-y", "build_exe.spec"]
            self.output.emit(" ".join(command))
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            process = subprocess.Popen(
                command,
                cwd=str(ROOT_DIR),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            assert process.stdout is not None
            for line in process.stdout:
                self.output.emit(line.rstrip())
            code = process.wait()
            if code != 0:
                self.finished_with_result.emit(code)
                return
            dist_dir = ROOT_DIR / "dist" / "LingYiNotes"
            if dist_dir.exists():
                zip_path = ROOT_DIR / "dist" / f"LingYiNotes-{self.version}.zip"
                if zip_path.exists():
                    zip_path.unlink()
                with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
                    for file in dist_dir.rglob("*"):
                        if file.is_file():
                            archive.write(file, file.relative_to(dist_dir.parent))
                self.output.emit(f"[OK] Zip package: {zip_path}")
            self.finished_with_result.emit(0)
        except Exception as exc:
            self.output.emit(f"[ERROR] {exc}")
            self.finished_with_result.emit(1)


class ManagerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("凌一笔记管理工具")
        self.resize(1080, 760)
        self._worker: QThread | None = None
        self.env_edits: dict[str, QLineEdit | QComboBox] = {}

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(12)
        layout.addWidget(self._build_header())

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_cloudflare_tab(), "账号服务")
        self.tabs.addTab(self._build_env_tab(), ".env 设置")
        self.tabs.addTab(self._build_build_tab(), "打包")
        self.tabs.addTab(self._build_tools_tab(), "工具")
        layout.addWidget(self.tabs, 1)

        self.log_box = QPlainTextEdit()
        self.log_box.setObjectName("managerLog")
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(2000)
        self.log_box.setPlaceholderText("操作日志会显示在这里。")
        layout.addWidget(self.log_box, 1)

        self.reload_env()

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("managerCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(18, 14, 18, 14)
        text = QVBoxLayout()
        title = QLabel("凌一笔记管理工具")
        title.setObjectName("managerTitle")
        subtitle = QLabel("集中管理 Cloudflare 账号服务、.env、后台入口和 Windows 打包。")
        subtitle.setObjectName("managerSubtitle")
        text.addWidget(title)
        text.addWidget(subtitle)
        layout.addLayout(text, 1)
        for label, slot in (
            ("打开 .env", lambda: self._open_file_or_parent(ENV_PATH)),
            ("打开部署文档", lambda: self._open_file_or_parent(DEPLOY_DOC)),
        ):
            button = QPushButton(label)
            button.setObjectName("secondaryButton")
            button.clicked.connect(slot)
            layout.addWidget(button)
        return frame

    def _new_card(self, title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("managerCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("managerSection")
        layout.addWidget(label)
        if hint:
            hint_label = QLabel(hint)
            hint_label.setObjectName("managerHint")
            hint_label.setWordWrap(True)
            layout.addWidget(hint_label)
        return card, layout

    def _button(self, text: str, slot, primary: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("primaryButton" if primary else "secondaryButton")
        button.clicked.connect(slot)
        return button

    def _build_cloudflare_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(12)

        card, card_layout = self._new_card(
            "Cloudflare 账号服务",
            "正式方案为 Pages 后台 + Workers API + D1 数据库。后台生成兑换码，桌面端只访问账号 API。",
        )
        actions = QGridLayout()
        actions.setHorizontalSpacing(10)
        actions.setVerticalSpacing(10)
        buttons = (
            ("打开后台", lambda: self.open_public_admin(""), True),
            ("后台注册", lambda: self.open_public_admin("register"), False),
            ("后台登录", lambda: self.open_public_admin("login"), False),
            ("Worker 健康检查", self.check_cloudflare_health, False),
            ("复制账号接口", self.copy_account_api, False),
            ("复制 Secrets 命令", self.copy_secret_commands, False),
            ("打开 Worker 目录", lambda: open_path(ACCOUNT_WORKER_DIR), False),
            ("打开 Pages 目录", lambda: open_path(ADMIN_PAGES_DIR), False),
            ("一键部署 Cloudflare", self.run_cloudflare_deploy, True),
        )
        for idx, (text, slot, primary) in enumerate(buttons):
            actions.addWidget(self._button(text, slot, primary), idx // 3, idx % 3)
        card_layout.addLayout(actions)
        layout.addWidget(card)

        code_card, code_layout = self._new_card(
            "兑换码管理",
            "兑换码生成、CSV 下载、作废和用户禁用都在 Cloudflare 后台完成。本机不再保存 SQLite 或私钥。",
        )
        code_actions = QHBoxLayout()
        code_actions.addWidget(self._button("打开兑换码后台", lambda: self.open_public_admin(""), True))
        code_actions.addWidget(self._button("打开使用说明", lambda: self._open_file_or_parent(ROOT_DIR / "docs" / "管理前端使用说明.md")))
        code_actions.addStretch()
        code_layout.addLayout(code_actions)
        layout.addWidget(code_card)
        layout.addStretch()
        return page

    def _build_env_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        card, card_layout = self._new_card(
            ".env 设置",
            "本机配置集中保存在 .env。正式密钥仍应通过 wrangler secret put 写入 Cloudflare，不要提交到仓库。",
        )
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll_content = QWidget()
        scroll_layout = QVBoxLayout(scroll_content)
        scroll_layout.setContentsMargins(0, 0, 0, 0)
        scroll_layout.setSpacing(10)
        for group_title, keys in ENV_FIELD_GROUPS:
            group = QGroupBox(group_title)
            form = QFormLayout(group)
            form.setFormAlignment(form.formAlignment())
            form.setHorizontalSpacing(16)
            form.setVerticalSpacing(10)
            for key in keys:
                label_box = QWidget()
                label_layout = QVBoxLayout(label_box)
                label_layout.setContentsMargins(0, 0, 0, 0)
                label_layout.setSpacing(2)
                label = QLabel(ENV_FIELD_LABELS[key])
                label.setObjectName("fieldLabel")
                help_label = QLabel(ENV_FIELD_HELP[key])
                help_label.setObjectName("fieldHelp")
                help_label.setWordWrap(True)
                label_layout.addWidget(label)
                label_layout.addWidget(help_label)
                if key == "LINGYI_BUILD_PROTECT":
                    widget = QComboBox()
                    widget.addItem("pyarmor - 预留加固选项", "pyarmor")
                    widget.addItem("none - 普通打包", "none")
                elif key == "LINGYI_ASR_USE_CACHE":
                    widget = QComboBox()
                    widget.addItem("1 - 使用缓存", "1")
                    widget.addItem("0 - 关闭缓存", "0")
                else:
                    widget = QLineEdit()
                    widget.setPlaceholderText(ENV_FIELD_DEFAULTS[key] or "留空")
                    if key in ("DEEPSEEK_API_KEY", "LINGYI_CODE_HASH_PEPPER", "SESSION_SECRET"):
                        widget.setEchoMode(QLineEdit.EchoMode.Password)
                widget.setToolTip(f"默认值：{ENV_FIELD_DEFAULTS[key] or '留空'}")
                self.env_edits[key] = widget
                form.addRow(label_box, widget)
            scroll_layout.addWidget(group)
        scroll_layout.addStretch()
        scroll.setWidget(scroll_content)
        card_layout.addWidget(scroll, 1)
        actions = QHBoxLayout()
        actions.addWidget(self._button("重新读取", self.reload_env))
        actions.addStretch()
        actions.addWidget(self._button("保存 .env", self.save_env, True))
        card_layout.addLayout(actions)
        layout.addWidget(card, 1)
        return page

    def _build_build_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        card, card_layout = self._new_card(
            "Windows 打包",
            "普通打包使用 PyInstaller。正式发包前确认账号接口已指向 https://weekzs.xyz/api/v1/account。",
        )
        form = QFormLayout()
        self.version_edit = QLineEdit(read_env_file().get("LINGYI_BUILD_VERSION", "6.1.0"))
        form.addRow("版本号", self.version_edit)
        self.protect_combo = QComboBox()
        self.protect_combo.addItem("PyArmor 加固提示", "pyarmor")
        self.protect_combo.addItem("普通打包", "none")
        form.addRow("保护方式", self.protect_combo)
        card_layout.addLayout(form)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(self._button("打开 dist", lambda: open_path(ROOT_DIR / "dist")))
        actions.addWidget(self._button("开始打包", self.build_exe, True))
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _build_tools_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        card, card_layout = self._new_card("工具", "低频维护操作集中放在这里，避免散落成太多 bat 文件。")
        actions = QGridLayout()
        for idx, (text, slot) in enumerate(
            (
                ("打开项目目录", lambda: open_path(ROOT_DIR)),
                ("打开文档目录", lambda: open_path(ROOT_DIR / "docs")),
                ("打开 .env.example", lambda: self._open_file_or_parent(ENV_EXAMPLE_PATH)),
                ("打开账号部署文档", lambda: self._open_file_or_parent(DEPLOY_DOC)),
                ("复制 Cloudflare 部署命令", self.copy_deploy_commands),
                ("打开 Cloudflare 控制台", lambda: webbrowser.open("https://dash.cloudflare.com/")),
            )
        ):
            actions.addWidget(self._button(text, slot), idx // 2, idx % 2)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _open_file_or_parent(self, path: Path):
        if path.exists():
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            open_path(path.parent)

    def append_log(self, text: str):
        self.log_box.appendPlainText(text)
        self.log_box.verticalScrollBar().setValue(self.log_box.verticalScrollBar().maximum())

    def set_busy(self, busy: bool):
        self.tabs.setEnabled(not busy)

    def run_process(
        self,
        title: str,
        command: list[str],
        env: dict[str, str] | None = None,
        cwd: Path = ROOT_DIR,
    ):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "正在执行", "请等待当前任务完成。")
            return
        self.set_busy(True)
        worker = ProcessWorker(CommandSpec(title, command, cwd, env or merged_env()))
        worker.output.connect(self.append_log)
        worker.finished_with_result.connect(lambda _code: self.set_busy(False))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def reload_env(self):
        values = read_env_file()
        for key, _label, default, _help in ENV_FIELDS:
            value = values.get(key, default)
            widget = self.env_edits.get(key)
            if isinstance(widget, QComboBox):
                idx = widget.findData(value)
                widget.setCurrentIndex(idx if idx >= 0 else 0)
            elif isinstance(widget, QLineEdit):
                widget.setText(value)
        self.append_log(f"[INFO] Loaded .env from {ENV_PATH}")

    def collect_env_values(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for key, _label, default, _help in ENV_FIELDS:
            widget = self.env_edits.get(key)
            if isinstance(widget, QComboBox):
                values[key] = str(widget.currentData() or default)
            elif isinstance(widget, QLineEdit):
                values[key] = widget.text().strip()
            else:
                values[key] = default
        return values

    def save_env(self):
        values = read_env_file()
        values.update(self.collect_env_values())
        write_env_file(values)
        self.append_log(f"[OK] Saved .env: {ENV_PATH}")

    def public_domain(self) -> str:
        values = self.collect_env_values()
        domain = values.get("LINGYI_PUBLIC_DOMAIN") or "weekzs.xyz"
        return domain.removeprefix("https://").removeprefix("http://").strip("/")

    def open_public_admin(self, page: str):
        suffix = f"/{page}" if page else ""
        webbrowser.open(f"https://{self.public_domain()}/admin{suffix}")

    def check_cloudflare_health(self):
        url = f"https://{self.public_domain()}/healthz"
        command = [
            sys.executable,
            "-c",
            f"import urllib.request; print('Checking {url}'); print(urllib.request.urlopen({url!r}, timeout=10).read().decode('utf-8'))",
        ]
        self.run_process("Cloudflare health check", command)

    def run_cloudflare_deploy(self):
        script = ROOT_DIR / "deploy" / "cloudflare" / "deploy-cloudflare.bat"
        self.run_process("Cloudflare deploy", ["cmd", "/c", str(script)], merged_env(self.collect_env_values()))

    def build_exe(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "正在执行", "请等待当前任务完成。")
            return
        if str(self.protect_combo.currentData() or "") == "pyarmor":
            self.append_log("[INFO] PyArmor 是预留加固选项；当前按钮执行 PyInstaller 打包。")
        self.set_busy(True)
        worker = BuildWorker(self.version_edit.text())
        worker.output.connect(self.append_log)
        worker.finished_with_result.connect(lambda _code: self.set_busy(False))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _copy_text(self, text: str, label: str):
        QApplication.clipboard().setText(text)
        self.append_log(f"[OK] Copied {label}")

    def account_api(self) -> str:
        values = self.collect_env_values()
        return values.get("LINGYI_ACCOUNT_API_BASE_URL") or "https://weekzs.xyz/api/v1/account"

    def copy_account_api(self):
        self._copy_text(self.account_api(), "account API URL")

    def copy_secret_commands(self):
        commands = "\n".join(
            (
                "wrangler secret put LINGYI_CODE_HASH_PEPPER",
                "wrangler secret put SESSION_SECRET",
            )
        )
        self._copy_text(commands, "Cloudflare secret commands")

    def copy_deploy_commands(self):
        commands = "\n".join(
            (
                "cd deploy/cloudflare/account-worker",
                "npm install",
                "npm run typecheck",
                "npm run d1:migrate",
                "npm run deploy",
                "cd ../admin-pages",
                "npm install",
                "npm run deploy",
            )
        )
        self._copy_text(commands, "Cloudflare deploy commands")


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(MANAGER_QSS)
    window = ManagerWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
