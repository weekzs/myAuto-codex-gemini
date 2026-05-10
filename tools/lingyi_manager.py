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
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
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


ENV_FIELDS = (
    ("DEEPSEEK_API_KEY", "AI API Key", ""),
    ("DEEPSEEK_BASE_URL", "AI 接口地址", "https://api.deepseek.com"),
    ("DEEPSEEK_MODEL", "AI 模型", "deepseek-chat"),
    (
        "LINGYI_ACCOUNT_API_BASE_URL",
        "客户端账号接口",
        "http://127.0.0.1:18743/api/v1/account",
    ),
    ("LINGYI_ACCOUNT_SERVICE_PORT", "本地账号服务端口", "18743"),
    ("LINGYI_CODE_HASH_PEPPER", "兑换码哈希 Pepper", ""),
    ("LINGYI_ADMIN_API_KEY", "后台管理 API Key", ""),
    ("LINGYI_COOKIE_SECURE", "Cookie Secure", "0"),
)


MANAGER_QSS = """
QMainWindow {
    background-color: #f4f7fb;
}

QFrame#managerCard {
    background-color: #ffffff;
    border: 1px solid #dbe2ea;
    border-radius: 8px;
}

QLabel#managerTitle {
    font-size: 24px;
    font-weight: 800;
    color: #111827;
}

QLabel#managerSubtitle,
QLabel#managerHint {
    color: #667085;
}

QLabel#managerSection {
    font-size: 15px;
    font-weight: 800;
    color: #172033;
}

QPlainTextEdit#managerLog {
    background-color: #0f172a;
    color: #dbeafe;
    border: 1px solid #1f2a44;
    border-radius: 8px;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
}
"""


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _strip_env_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value.replace("\\n", "\n")


def read_env_file(path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key:
            values[key] = _strip_env_quotes(value)
    return values


def format_env_value(value: str) -> str:
    value = str(value or "")
    if value == "":
        return ""
    needs_quotes = any(ch.isspace() for ch in value) or any(ch in value for ch in '#"\'')
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return f'"{value}"' if needs_quotes else value


def write_env_file(values: dict[str, str], path: Path = ENV_PATH) -> None:
    known_keys = {key for key, _label, _default in ENV_FIELDS}
    lines = [
        "# LingYi Notes environment",
        "# This file is local-only. Do not publish it or put it in client packages.",
        "",
        "# Desktop AI settings",
    ]
    for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL"):
        lines.append(f"{key}={format_env_value(values.get(key, ''))}")

    lines.extend(["", "# Account service and client settings"])
    for key in (
        "LINGYI_ACCOUNT_API_BASE_URL",
        "LINGYI_ACCOUNT_SERVICE_PORT",
        "LINGYI_CODE_HASH_PEPPER",
        "LINGYI_ADMIN_API_KEY",
        "LINGYI_COOKIE_SECURE",
    ):
        lines.append(f"{key}={format_env_value(values.get(key, ''))}")
    extra_keys = sorted(k for k in values if k and k not in known_keys)
    if extra_keys:
        lines.extend(["", "# Other existing values"])
        for key in extra_keys:
            lines.append(f"{key}={format_env_value(values.get(key, ''))}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def merged_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    env.update(read_env_file())
    if extra:
        env.update({k: str(v) for k, v in extra.items()})
    env.setdefault("PYTHONUTF8", "1")
    return env


def service_port(values: dict[str, str] | None = None) -> str:
    values = values or read_env_file()
    port = str(values.get("LINGYI_ACCOUNT_SERVICE_PORT", "") or "18743").strip()
    return port if port.isdigit() else "18743"


def open_path(path: Path) -> None:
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
        self.version = version.strip() or "6.4.1"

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
            if not (ROOT_DIR / "main_pyqt.py").exists():
                raise RuntimeError("main_pyqt.py not found")
            if not spec.exists():
                raise RuntimeError("build_exe.spec not found")

            if build_root.exists():
                shutil.rmtree(build_root)
            if dist_dir.exists():
                shutil.rmtree(dist_dir)
            dist_root.mkdir(parents=True, exist_ok=True)

            command = [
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
            ]
            code = self._run_process(command, env)
            if code != 0:
                self.finished_with_result.emit(code)
                return

            exe_path = dist_dir / "LingYiNotes.exe"
            if not exe_path.exists():
                raise RuntimeError(f"Build output missing: {exe_path}")

            for subdir in (
                "data",
                "data/audio",
                "data/subtitles",
                "data/summaries",
                "data/cache",
                "data/asr_cache",
                "data/video",
                "data/images",
                "logs",
            ):
                (dist_dir / subdir).mkdir(parents=True, exist_ok=True)

            if zip_file.exists():
                zip_file.unlink()
            self.output.emit(f"Creating zip: {zip_file}")
            with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as archive:
                for file_path in dist_dir.rglob("*"):
                    if file_path.is_file():
                        archive.write(file_path, file_path.relative_to(dist_root))

            self.output.emit("[OK] Build completed.")
            self.output.emit(f"Output directory: {dist_dir}")
            self.output.emit(f"Release zip: {zip_file}")
            code = 0
        except Exception as exc:
            self.output.emit(f"[ERROR] {exc}")
            code = 1

        self.output.emit(f"=== exit code: {code} ===\n")
        self.finished_with_result.emit(code)


class LingYiManagerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("凌一笔记管理工具")
        self.setMinimumSize(980, 720)
        self._worker: QThread | None = None
        self.env_edits: dict[str, QLineEdit | QComboBox] = {}

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        header = self._build_header()
        layout.addWidget(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_service_tab(), "账号服务")
        self.tabs.addTab(self._build_codes_tab(), "兑换码")
        self.tabs.addTab(self._build_build_tab(), "打包")
        self.tabs.addTab(self._build_env_tab(), ".env 设置")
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
        text.addWidget(title)

        subtitle = QLabel("集中管理 .env、账号服务、私钥、兑换码 CSV 和 Windows 打包。")
        subtitle.setObjectName("managerSubtitle")
        text.addWidget(subtitle)
        layout.addLayout(text, 1)

        open_env = QPushButton("打开 .env")
        open_env.setObjectName("secondaryButton")
        open_env.clicked.connect(lambda: self._open_file_or_parent(ENV_PATH))
        layout.addWidget(open_env)

        open_data = QPushButton("打开数据目录")
        open_data.setObjectName("secondaryButton")
        open_data.clicked.connect(lambda: open_path(DATA_ACTIVATION_DIR))
        layout.addWidget(open_data)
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

    def _build_service_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)
        layout.setSpacing(12)

        key_card, key_layout = self._new_card("服务私钥", "第一次部署前生成一次。私钥只放在账号服务机器，不要打进客户端。")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self.private_key_edit = QLineEdit(str(DEFAULT_PRIVATE_KEY_PATH))
        self.public_key_edit = QLineEdit(str(DEFAULT_PUBLIC_KEY_PATH))
        form.addRow("私钥文件", self._with_browse(self.private_key_edit, save=True))
        form.addRow("公钥文件", self._with_browse(self.public_key_edit, save=True))
        key_layout.addLayout(form)

        key_actions = QHBoxLayout()
        self.force_key_check = QCheckBox("覆盖已有文件")
        key_actions.addWidget(self.force_key_check)
        key_actions.addStretch()
        gen_key_btn = QPushButton("生成服务私钥")
        gen_key_btn.setObjectName("primaryButton")
        gen_key_btn.clicked.connect(self.generate_service_key)
        key_actions.addWidget(gen_key_btn)
        key_layout.addLayout(key_actions)
        layout.addWidget(key_card)

        service_card, service_layout = self._new_card("Docker 账号服务", "端口默认 18743，宝塔和 frp 反代到这个本地服务。")
        service_actions = QGridLayout()
        service_actions.setHorizontalSpacing(10)
        service_actions.setVerticalSpacing(10)
        for idx, (text, slot, primary) in enumerate(
            (
                ("启动/更新服务", self.start_service, True),
                ("停止服务", self.stop_service, False),
                ("健康检查", self.check_health, False),
                ("打开后台注册", lambda: self.open_admin("register"), False),
                ("打开后台登录", lambda: self.open_admin("login"), False),
                ("打开管理首页", lambda: self.open_admin(""), False),
            )
        ):
            button = QPushButton(text)
            button.setObjectName("primaryButton" if primary else "secondaryButton")
            button.clicked.connect(slot)
            service_actions.addWidget(button, idx // 3, idx % 3)
        service_layout.addLayout(service_actions)
        layout.addWidget(service_card)

        layout.addStretch()
        return page

    def _build_codes_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)

        card, card_layout = self._new_card("生成兑换码 CSV", "填写多少数量，CSV 就导出多少行。数据库只保存哈希，原始兑换码只在 CSV 里。")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.code_count = QSpinBox()
        self.code_count.setRange(1, 100000)
        self.code_count.setValue(10)
        form.addRow("生成数量", self.code_count)

        self.code_prefix = QLineEdit("LYN")
        form.addRow("前缀", self.code_prefix)

        self.code_db = QLineEdit(str(DEFAULT_DB_PATH))
        form.addRow("数据库", self._with_browse(self.code_db, save=True))

        default_csv = DEFAULT_EXPORT_DIR / f"redeem_codes_{_dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        self.code_csv = QLineEdit(str(default_csv))
        form.addRow("CSV 输出", self._with_browse(self.code_csv, save=True))

        card_layout.addLayout(form)

        actions = QHBoxLayout()
        actions.addStretch()
        open_exports = QPushButton("打开导出目录")
        open_exports.setObjectName("secondaryButton")
        open_exports.clicked.connect(lambda: open_path(DEFAULT_EXPORT_DIR))
        actions.addWidget(open_exports)

        generate = QPushButton("生成 CSV")
        generate.setObjectName("primaryButton")
        generate.clicked.connect(self.generate_codes)
        actions.addWidget(generate)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _build_build_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)

        card, card_layout = self._new_card("Windows 打包", "使用 build_exe.spec 打包，不复制 tools、tests 和服务端管理文件。")
        form = QFormLayout()
        self.version_edit = QLineEdit("6.4.1")
        form.addRow("版本号", self.version_edit)
        card_layout.addLayout(form)

        actions = QHBoxLayout()
        actions.addStretch()
        open_dist = QPushButton("打开 dist")
        open_dist.setObjectName("secondaryButton")
        open_dist.clicked.connect(lambda: open_path(ROOT_DIR / "dist"))
        actions.addWidget(open_dist)

        build = QPushButton("开始打包")
        build.setObjectName("primaryButton")
        build.clicked.connect(self.build_exe)
        actions.addWidget(build)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _build_env_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)

        card, card_layout = self._new_card(".env 设置", "这里保存本机运行和账号服务需要的配置。.env 已被 git 忽略，不会进入发布包。")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        for key, label, _default in ENV_FIELDS:
            if key == "LINGYI_COOKIE_SECURE":
                combo = QComboBox()
                combo.addItem("0 - 本地 HTTP / 内网穿透调试", "0")
                combo.addItem("1 - HTTPS 域名部署", "1")
                self.env_edits[key] = combo
                form.addRow(label, combo)
            else:
                edit = QLineEdit()
                if key in ("DEEPSEEK_API_KEY", "LINGYI_CODE_HASH_PEPPER", "LINGYI_ADMIN_API_KEY"):
                    edit.setEchoMode(QLineEdit.EchoMode.Password)
                self.env_edits[key] = edit
                form.addRow(label, edit)
        card_layout.addLayout(form)

        actions = QHBoxLayout()
        reload_btn = QPushButton("重新读取")
        reload_btn.setObjectName("secondaryButton")
        reload_btn.clicked.connect(self.reload_env)
        actions.addWidget(reload_btn)
        actions.addStretch()

        save_btn = QPushButton("保存 .env")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self.save_env)
        actions.addWidget(save_btn)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _build_tools_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 12, 8, 8)

        card, card_layout = self._new_card("诊断工具", "这些是低频维护操作，放在这里避免散落成多个 bat。")
        actions = QGridLayout()
        for idx, (text, slot) in enumerate(
            (
                ("显示机器码", self.show_machine_id),
                ("复制账号接口地址", self.copy_account_api),
                ("打开项目目录", lambda: open_path(ROOT_DIR)),
                ("打开文档目录", lambda: open_path(ROOT_DIR / "docs")),
            )
        ):
            button = QPushButton(text)
            button.setObjectName("secondaryButton")
            button.clicked.connect(slot)
            actions.addWidget(button, idx // 2, idx % 2)
        card_layout.addLayout(actions)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _with_browse(self, edit: QLineEdit, save: bool = False) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(edit, 1)
        button = QPushButton("浏览")
        button.setObjectName("secondaryButton")

        def browse():
            start = str(Path(edit.text() or ".").parent)
            if save:
                path, _ = QFileDialog.getSaveFileName(self, "选择文件", start)
            else:
                path, _ = QFileDialog.getOpenFileName(self, "选择文件", start)
            if path:
                edit.setText(path)

        button.clicked.connect(browse)
        layout.addWidget(button)
        return row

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
        for key, _label, default in ENV_FIELDS:
            value = values.get(key, default)
            widget = self.env_edits.get(key)
            if isinstance(widget, QComboBox):
                idx = widget.findData(value)
                widget.setCurrentIndex(max(idx, 0))
            elif isinstance(widget, QLineEdit):
                widget.setText(value)
        self.append_log(f"[INFO] Loaded .env from {ENV_PATH}")

    def collect_env_values(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for key, _label, default in ENV_FIELDS:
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

    def generate_service_key(self):
        command = [
            sys.executable,
            "tools/activation_admin.py",
            "write-keypair",
            "--private-output",
            self.private_key_edit.text().strip() or str(DEFAULT_PRIVATE_KEY_PATH),
            "--public-output",
            self.public_key_edit.text().strip() or str(DEFAULT_PUBLIC_KEY_PATH),
        ]
        if self.force_key_check.isChecked():
            command.append("--force")
        self.run_process("Generate service key", command)

    def start_service(self):
        values = read_env_file()
        values.update(self.collect_env_values())
        write_env_file(values)
        env = merged_env(values)
        self.run_process("Docker compose up", ["docker", "compose", "up", "-d", "--build"], env)

    def stop_service(self):
        self.run_process("Docker compose down", ["docker", "compose", "down"], merged_env())

    def check_health(self):
        port = service_port(self.collect_env_values())
        url = f"http://127.0.0.1:{port}/healthz"
        command = [
            sys.executable,
            "-c",
            (
                "import urllib.request; "
                f"print(urllib.request.urlopen({url!r}, timeout=5).read().decode('utf-8'))"
            ),
        ]
        self.run_process("Health check", command)

    def open_admin(self, page: str):
        port = service_port(self.collect_env_values())
        suffix = f"/{page}" if page else ""
        webbrowser.open(f"http://127.0.0.1:{port}/admin{suffix}")

    def generate_codes(self):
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
        self.run_process("Generate redeem code CSV", command, merged_env(self.collect_env_values()))

    def build_exe(self):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "正在执行", "请等待当前任务完成。")
            return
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
        url = values.get("LINGYI_ACCOUNT_API_BASE_URL") or "http://127.0.0.1:18743/api/v1/account"
        QApplication.clipboard().setText(url)
        self.append_log(f"[OK] Account API URL copied: {url}")


def ensure_env_example():
    if ENV_EXAMPLE_PATH.exists():
        return
    defaults = {key: default for key, _label, default in ENV_FIELDS}
    write_env_file(defaults, ENV_EXAMPLE_PATH)


def main() -> int:
    ensure_env_example()
    app = QApplication(sys.argv)
    qss = _read_text(ROOT_DIR / "src" / "gui_pyqt" / "styles" / "normal.qss")
    app.setStyleSheet(qss + "\n" + MANAGER_QSS)
    window = LingYiManagerWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
