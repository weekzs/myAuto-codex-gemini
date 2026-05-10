"""Unified maintenance frontend for LingYi Notes."""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import subprocess
import sys
import webbrowser
import zipfile
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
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
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)


ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
ENV_EXAMPLE_PATH = ROOT_DIR / ".env.example"
DATA_ACTIVATION_DIR = ROOT_DIR / "data" / "activation"
DEFAULT_EXPORT_DIR = DATA_ACTIVATION_DIR / "exports"
DEFAULT_DB_PATH = DATA_ACTIVATION_DIR / "activation_codes.sqlite3"
DEFAULT_PRIVATE_KEY_PATH = DATA_ACTIVATION_DIR / "secure" / "activation_private.pem"
DEFAULT_PUBLIC_KEY_PATH = DATA_ACTIVATION_DIR / "secure" / "activation_public.pem"
DEPLOY_DOC = ROOT_DIR / "docs" / "在线账号服务部署文档.md"
ACCOUNT_WORKER_DIR = ROOT_DIR / "deploy" / "cloudflare" / "account-worker"
ADMIN_PAGES_DIR = ROOT_DIR / "deploy" / "cloudflare" / "admin-pages"


ENV_FIELDS: tuple[tuple[str, str, str, str], ...] = (
    ("DEEPSEEK_API_KEY", "AI API Key", "", "桌面端生成笔记使用的 AI Key。"),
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
    ("LINGYI_CLOUDFLARE_PAGES_PROJECT", "Pages 项目", "lingyi-admin", "后台页面 Pages 项目名。"),
    ("LINGYI_CLOUDFLARE_D1_DATABASE_NAME", "D1 数据库名", "lingyi-account", "Cloudflare D1 数据库名。"),
    ("LINGYI_CLOUDFLARE_D1_DATABASE_ID", "D1 Database ID", "", "创建 D1 后填入 wrangler.toml。"),
    ("LINGYI_CODE_HASH_PEPPER", "兑换码 Pepper", "", "正式值请用 wrangler secret put 写入 Cloudflare。"),
    ("SESSION_SECRET", "Session Secret", "", "正式值请用 wrangler secret put SESSION_SECRET 写入 Cloudflare。"),
    ("LINGYI_ACCOUNT_SERVICE_HOST", "旧本地服务地址", "127.0.0.1", "仅调试旧 FastAPI 回退服务时使用。"),
    ("LINGYI_ACCOUNT_SERVICE_PORT", "旧本地服务端口", "18743", "仅调试旧 FastAPI 回退服务时使用。"),
    ("LINGYI_ACTIVATION_DB", "旧 SQLite 数据库", "data/activation/activation_codes.sqlite3", "旧本地服务回退路径。"),
    ("LINGYI_ACTIVATION_EXPORT_DIR", "旧 CSV 导出目录", "data/activation/exports", "旧本地服务回退路径。"),
    (
        "LINGYI_ACTIVATION_PRIVATE_KEY_FILE",
        "旧服务私钥",
        "data/activation/secure/activation_private.pem",
        "旧激活服务回退路径，Cloudflare 新方案不需要。",
    ),
    ("LINGYI_ASR_USE_CACHE", "ASR 使用缓存", "1", "1 表示复用本地转写缓存。"),
    ("LINGYI_ASR_REQUEST_TIMEOUT", "ASR 请求超时", "15", "普通 ASR 请求超时秒数。"),
    ("LINGYI_ASR_UPLOAD_TIMEOUT", "ASR 上传超时", "30", "上传视频片段超时秒数。"),
    ("LINGYI_ASR_POLL_INTERVAL", "ASR 轮询间隔", "1", "查询转写结果的轮询间隔秒数。"),
    ("LINGYI_ASR_MAX_WAIT_SECONDS", "ASR 最大等待", "600", "等待单次转写完成的最长秒数，长视频可调大。"),
    ("LINGYI_BUILD_PROTECT", "打包保护方式", "pyarmor", "none 为普通打包，pyarmor 为预留加固选项。"),
    ("LINGYI_BUILD_VERSION", "打包版本", "6.1.0", "Windows 打包时使用的软件版本号。"),
)

ENV_FIELD_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("桌面 AI 配置", ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL")),
    ("Cloudflare 正式账号服务", (
        "LINGYI_PUBLIC_DOMAIN",
        "LINGYI_ACCOUNT_API_BASE_URL",
        "CLOUDFLARE_ACCOUNT_ID",
        "LINGYI_CLOUDFLARE_WORKER_NAME",
        "LINGYI_CLOUDFLARE_PAGES_PROJECT",
        "LINGYI_CLOUDFLARE_D1_DATABASE_NAME",
        "LINGYI_CLOUDFLARE_D1_DATABASE_ID",
    )),
    ("Secrets 名称记录", ("LINGYI_CODE_HASH_PEPPER", "SESSION_SECRET")),
    ("旧本地服务回退", (
        "LINGYI_ACCOUNT_SERVICE_HOST",
        "LINGYI_ACCOUNT_SERVICE_PORT",
        "LINGYI_ACTIVATION_DB",
        "LINGYI_ACTIVATION_EXPORT_DIR",
        "LINGYI_ACTIVATION_PRIVATE_KEY_FILE",
    )),
    ("ASR 转写", (
        "LINGYI_ASR_USE_CACHE",
        "LINGYI_ASR_REQUEST_TIMEOUT",
        "LINGYI_ASR_UPLOAD_TIMEOUT",
        "LINGYI_ASR_POLL_INTERVAL",
        "LINGYI_ASR_MAX_WAIT_SECONDS",
    )),
    ("Windows 打包", ("LINGYI_BUILD_PROTECT", "LINGYI_BUILD_VERSION")),
)

ENV_FIELD_LABELS = {key: label for key, label, _default, _help in ENV_FIELDS}
ENV_FIELD_DEFAULTS = {key: default for key, _label, default, _help in ENV_FIELDS}
ENV_FIELD_HELP = {key: help_text for key, _label, _default, help_text in ENV_FIELDS}


MANAGER_QSS = """
QMainWindow {
    background-color: #f4f7fb;
}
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
    font-size: 18px;
    font-weight: 900;
}
QLabel#fieldLabel {
    color: #25324a;
    font-weight: 800;
}
QPushButton {
    min-height: 36px;
    border-radius: 6px;
    padding: 0 14px;
    font-weight: 800;
}
QPushButton#primaryButton {
    color: white;
    background-color: #2563eb;
    border: 1px solid #2563eb;
}
QPushButton#secondaryButton {
    color: #20304a;
    background-color: #f8fafc;
    border: 1px solid #c7d3e2;
}
QLineEdit, QComboBox, QSpinBox {
    min-height: 34px;
    border: 1px solid #c7d3e2;
    border-radius: 6px;
    padding: 3px 8px;
    background-color: #ffffff;
    color: #102033;
}
QPlainTextEdit#managerLog {
    background-color: #111827;
    color: #dbeafe;
    border: 0;
    border-radius: 8px;
    padding: 10px;
    font-family: Consolas, "Microsoft YaHei";
}
QTabWidget::pane {
    border: 1px solid #d9e2ef;
    border-radius: 8px;
    background: #ffffff;
}
QTabBar::tab {
    padding: 9px 18px;
    border: 1px solid #d9e2ef;
    border-bottom: none;
    background: #f8fafc;
    color: #20304a;
    margin-right: 2px;
}
QTabBar::tab:selected {
    color: #1d4ed8;
    background: #ffffff;
}
"""


def _strip_env_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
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
        ("Cloudflare 部署信息", (
            "CLOUDFLARE_ACCOUNT_ID",
            "LINGYI_CLOUDFLARE_WORKER_NAME",
            "LINGYI_CLOUDFLARE_PAGES_PROJECT",
            "LINGYI_CLOUDFLARE_D1_DATABASE_NAME",
            "LINGYI_CLOUDFLARE_D1_DATABASE_ID",
        )),
        ("Workers Secrets 对应项", ("LINGYI_CODE_HASH_PEPPER", "SESSION_SECRET")),
        ("本地 Python 账号服务回退配置", (
            "LINGYI_ACCOUNT_SERVICE_HOST",
            "LINGYI_ACCOUNT_SERVICE_PORT",
            "LINGYI_ACTIVATION_DB",
            "LINGYI_ACTIVATION_EXPORT_DIR",
            "LINGYI_ACTIVATION_PRIVATE_KEY_FILE",
        )),
        ("ASR", (
            "LINGYI_ASR_USE_CACHE",
            "LINGYI_ASR_REQUEST_TIMEOUT",
            "LINGYI_ASR_UPLOAD_TIMEOUT",
            "LINGYI_ASR_POLL_INTERVAL",
            "LINGYI_ASR_MAX_WAIT_SECONDS",
        )),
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
    extra = sorted(key for key in values if key and key not in known)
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


def service_port(values: dict[str, str] | None = None) -> str:
    values = values or read_env_file()
    port = str(values.get("LINGYI_ACCOUNT_SERVICE_PORT", "") or "18743").strip()
    return port if port.isdigit() else "18743"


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
                cwd=str(ROOT_DIR),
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
        except Exception as exc:
            self.output.emit(f"[ERROR] {exc}")
            code = 1
        self.output.emit(f"=== exit code: {code} ===\n")
        self.finished_with_result.emit(code)


class BuildWorker(QThread):
    output = pyqtSignal(str)
    finished_with_result = pyqtSignal(int)

    def __init__(self, version: str):
        super().__init__()
        self.version = version.strip() or "6.1.0"

    def _run_process(self, command: list[str], env: dict[str, str]) -> int:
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
        return process.wait()

    def run(self):
        self.output.emit(f"\n=== Build LingYi Notes v{self.version} ===")
        spec = ROOT_DIR / "build_exe.spec"
        dist_root = ROOT_DIR / "dist"
        build_root = ROOT_DIR / "build"
        dist_dir = dist_root / "LingYiNotes"
        timestamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_file = dist_root / f"LingYiNotes_v{self.version}_{timestamp}.zip"
        env = merged_env()
        try:
            if not spec.exists():
                raise RuntimeError("build_exe.spec not found")
            if build_root.exists():
                shutil.rmtree(build_root)
            if dist_dir.exists():
                shutil.rmtree(dist_dir)
            dist_root.mkdir(parents=True, exist_ok=True)
            code = self._run_process(
                [
                    sys.executable,
                    "-m",
                    "PyInstaller",
                    str(spec),
                    "--clean",
                    "--noconfirm",
                    "--distpath",
                    str(dist_root),
                    "--workpath",
                    str(build_root),
                ],
                env,
            )
            if code != 0:
                self.finished_with_result.emit(code)
                return
            if not (dist_dir / "LingYiNotes.exe").exists():
                raise RuntimeError("Build output missing: LingYiNotes.exe")
            for subdir in ("data", "data/cache", "data/summaries"):
                (dist_dir / subdir).mkdir(parents=True, exist_ok=True)
            readme = dist_dir / "README.txt"
            readme.write_text(
                "凌一笔记\n\n启动 LingYiNotes.exe 即可使用。\n不要把 .env、兑换码 CSV 或内部工具放入客户端发布包。\n",
                encoding="utf-8",
            )
            if zip_file.exists():
                zip_file.unlink()
            with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as zf:
                for file in dist_dir.rglob("*"):
                    if file.is_file():
                        zf.write(file, file.relative_to(dist_root))
            self.output.emit(f"[OK] Build output: {dist_dir}")
            self.output.emit(f"[OK] Zip package : {zip_file}")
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
        self.tabs.addTab(self._build_cloudflare_tab(), "Cloudflare")
        self.tabs.addTab(self._build_codes_tab(), "兑换码")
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
        subtitle = QLabel("集中管理 Cloudflare 账号服务、.env、兑换码入口和 Windows 打包。")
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
            "正式方案为 Pages 后台 + Workers API + D1 数据库。Docker、frp、宝塔和 Tunnel 不再是默认流程。",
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
            ("一键执行部署脚本", self.run_cloudflare_deploy, True),
        )
        for idx, (text, slot, primary) in enumerate(buttons):
            actions.addWidget(self._button(text, slot, primary), idx // 3, idx % 3)
        card_layout.addLayout(actions)
        layout.addWidget(card)

        legacy, legacy_layout = self._new_card(
            "旧本地服务回退",
            "仅用于调试旧 FastAPI 服务。Cloudflare 正式部署不需要本地电脑长期在线。",
        )
        legacy_actions = QGridLayout()
        for idx, (text, slot) in enumerate(
            (
                ("启动旧本地服务", self.start_legacy_service),
                ("检查旧本地服务", self.check_legacy_health),
                ("打开旧本地后台", lambda: self.open_legacy_admin("")),
                ("生成旧服务私钥", self.generate_service_key),
            )
        ):
            legacy_actions.addWidget(self._button(text, slot), idx // 2, idx % 2)
        legacy_layout.addLayout(legacy_actions)
        layout.addWidget(legacy)
        layout.addStretch()
        return page

    def _build_codes_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(12)

        cloud, cloud_layout = self._new_card(
            "Cloudflare 后台生成兑换码",
            "推荐在 https://weekzs.xyz/admin 生成。输入多少数量，浏览器下载的 CSV 就有多少个原始兑换码；D1 只保存哈希。",
        )
        actions = QHBoxLayout()
        actions.addWidget(self._button("打开 Cloudflare 后台", lambda: self.open_public_admin(""), True))
        actions.addWidget(self._button("打开部署文档", lambda: self._open_file_or_parent(DEPLOY_DOC)))
        actions.addStretch()
        cloud_layout.addLayout(actions)
        layout.addWidget(cloud)

        legacy, legacy_layout = self._new_card(
            "旧本地 CSV 生成",
            "仅用于旧 Python FastAPI 回退服务。Cloudflare 版本不使用本地 SQLite 生成正式兑换码。",
        )
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.code_count = QSpinBox()
        self.code_count.setRange(1, 100000)
        self.code_count.setValue(10)
        form.addRow("生成数量", self.code_count)
        self.code_prefix = QLineEdit("LYN")
        form.addRow("前缀", self.code_prefix)
        self.code_db = QLineEdit(str(DEFAULT_DB_PATH))
        form.addRow("旧 SQLite", self._with_browse(self.code_db, save=True))
        default_csv = DEFAULT_EXPORT_DIR / f"redeem_codes_{_dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self.code_csv = QLineEdit(str(default_csv))
        form.addRow("CSV 输出", self._with_browse(self.code_csv, save=True))
        legacy_layout.addLayout(form)
        legacy_actions = QHBoxLayout()
        legacy_actions.addStretch()
        legacy_actions.addWidget(self._button("打开导出目录", lambda: open_path(DEFAULT_EXPORT_DIR)))
        legacy_actions.addWidget(self._button("生成旧 CSV", self.generate_legacy_codes, True))
        legacy_layout.addLayout(legacy_actions)
        layout.addWidget(legacy)
        layout.addStretch()
        return page

    def _build_env_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        card, card_layout = self._new_card(
            ".env 设置",
            "本机配置集中保存在 .env。正式 Cloudflare 密钥仍应通过 wrangler secret put 写入，不要提交到仓库。",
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
            form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
            form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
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
                ("显示并复制机器码", self.show_machine_id),
                ("打开项目目录", lambda: open_path(ROOT_DIR)),
                ("打开文档目录", lambda: open_path(ROOT_DIR / "docs")),
                ("打开 .env.example", lambda: self._open_file_or_parent(ENV_EXAMPLE_PATH)),
                ("打开账号部署文档", lambda: self._open_file_or_parent(DEPLOY_DOC)),
                ("复制 Cloudflare 部署命令", self.copy_deploy_commands),
            )
        ):
            actions.addWidget(self._button(text, slot), idx // 2, idx % 2)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _with_browse(self, edit: QLineEdit, save: bool = False) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(edit, 1)
        button = QPushButton("浏览")
        button.setObjectName("secondaryButton")

        def browse():
            if save:
                selected, _ = QFileDialog.getSaveFileName(self, "选择文件", edit.text())
            else:
                selected, _ = QFileDialog.getOpenFileName(self, "选择文件", edit.text())
            if selected:
                edit.setText(selected)

        button.clicked.connect(browse)
        layout.addWidget(button)
        return widget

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

    def run_process(self, title: str, command: list[str], env: dict[str, str] | None = None):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "正在执行", "请等待当前任务完成。")
            return
        self.set_busy(True)
        worker = ProcessWorker(CommandSpec(title, command, env or merged_env()))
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

    def open_legacy_admin(self, page: str):
        values = self.collect_env_values()
        host = values.get("LINGYI_ACCOUNT_SERVICE_HOST") or "127.0.0.1"
        port = service_port(values)
        suffix = f"/{page}" if page else ""
        webbrowser.open(f"http://{host}:{port}/admin{suffix}")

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

    def start_legacy_service(self):
        values = read_env_file()
        values.update(self.collect_env_values())
        write_env_file(values)
        env = merged_env(values)
        host = values.get("LINGYI_ACCOUNT_SERVICE_HOST", "127.0.0.1") or "127.0.0.1"
        port = values.get("LINGYI_ACCOUNT_SERVICE_PORT", "18743") or "18743"
        command = [
            sys.executable,
            "-m",
            "uvicorn",
            "src.licensing.activation_server:create_app",
            "--factory",
            "--host",
            host,
            "--port",
            port,
        ]
        creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        try:
            subprocess.Popen(command, cwd=str(ROOT_DIR), env=env, creationflags=creationflags)
            self.append_log(f"[OK] Legacy local service started: http://{host}:{port}")
        except Exception as exc:
            self.append_log(f"[ERROR] Failed to start legacy service: {exc}")

    def check_legacy_health(self):
        values = self.collect_env_values()
        host = values.get("LINGYI_ACCOUNT_SERVICE_HOST", "127.0.0.1") or "127.0.0.1"
        port = service_port(values)
        url = f"http://{host}:{port}/healthz"
        command = [
            sys.executable,
            "-c",
            f"import urllib.request; print('Checking {url}'); print(urllib.request.urlopen({url!r}, timeout=5).read().decode('utf-8'))",
        ]
        self.run_process("Legacy health check", command)

    def generate_service_key(self):
        command = [
            sys.executable,
            "tools/activation_admin.py",
            "write-keypair",
            "--private-output",
            str(DEFAULT_PRIVATE_KEY_PATH),
            "--public-output",
            str(DEFAULT_PUBLIC_KEY_PATH),
        ]
        self.run_process("Generate legacy keypair", command)

    def generate_legacy_codes(self):
        DEFAULT_EXPORT_DIR.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            "tools/activation_admin.py",
            "generate-codes",
            "--db",
            self.code_db.text().strip() or str(DEFAULT_DB_PATH),
            "--count",
            str(self.code_count.value()),
            "--prefix",
            self.code_prefix.text().strip() or "LYN",
            "--output",
            self.code_csv.text().strip(),
        ]
        self.run_process("Generate legacy redeem code CSV", command, merged_env(self.collect_env_values()))

    def build_exe(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "正在执行", "请等待当前任务完成。")
            return
        if str(self.protect_combo.currentData() or "") == "pyarmor":
            self.append_log("[INFO] PyArmor 加固请按 docs/打包加密发布说明.md 配置；当前按钮执行 PyInstaller 打包。")
        self.set_busy(True)
        worker = BuildWorker(self.version_edit.text())
        worker.output.connect(self.append_log)
        worker.finished_with_result.connect(lambda _code: self.set_busy(False))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def show_machine_id(self):
        try:
            from src.utils.machine_id import get_machine_id

            machine_id = get_machine_id()
            QApplication.clipboard().setText(machine_id)
            self.append_log(f"[OK] Machine ID copied: {machine_id}")
            QMessageBox.information(self, "机器码", f"{machine_id}\n\n已复制到剪贴板。")
        except Exception as exc:
            self.append_log(f"[ERROR] Failed to get machine ID: {exc}")

    def copy_account_api(self):
        values = self.collect_env_values()
        url = values.get("LINGYI_ACCOUNT_API_BASE_URL") or "https://weekzs.xyz/api/v1/account"
        QApplication.clipboard().setText(url)
        self.append_log(f"[OK] Account API URL copied: {url}")

    def copy_secret_commands(self):
        commands = "\n".join(
            (
                "cd deploy\\cloudflare\\account-worker",
                "wrangler secret put LINGYI_CODE_HASH_PEPPER",
                "wrangler secret put SESSION_SECRET",
            )
        )
        QApplication.clipboard().setText(commands)
        self.append_log("[OK] Worker secret commands copied.")

    def copy_deploy_commands(self):
        commands = "\n".join(
            (
                "cd deploy\\cloudflare\\account-worker",
                "npm install",
                "npm run d1:migrate",
                "npm run deploy",
                "cd ..\\admin-pages",
                "npm install",
                "npm run deploy",
            )
        )
        QApplication.clipboard().setText(commands)
        self.append_log("[OK] Cloudflare deploy commands copied.")


def ensure_env_example():
    if ENV_EXAMPLE_PATH.exists():
        return
    defaults = {key: default for key, _label, default, _help in ENV_FIELDS}
    write_env_file(defaults, ENV_EXAMPLE_PATH)


def main() -> int:
    ensure_env_example()
    app = QApplication(sys.argv)
    app.setStyleSheet(MANAGER_QSS)
    window = ManagerWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
