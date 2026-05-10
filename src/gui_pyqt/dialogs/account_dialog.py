"""Account login and redeem-code registration dialog."""

from __future__ import annotations

from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


class AccountActionWorker(QThread):
    finished_with_result = pyqtSignal(bool, str, str)

    def __init__(self, account_manager, action: str, payload: dict | None = None):
        super().__init__()
        self.account_manager = account_manager
        self.action = action
        self.payload = dict(payload or {})

    def run(self):
        if self.action == "register":
            result = self.account_manager.register_with_result(
                self.payload.get("username", ""),
                self.payload.get("password", ""),
                self.payload.get("redeem_code", ""),
            )
        elif self.action == "verify":
            result = self.account_manager.verify_session_with_result()
        elif self.action == "logout":
            result = self.account_manager.logout_with_result()
        else:
            result = self.account_manager.login_with_result(
                self.payload.get("username", ""),
                self.payload.get("password", ""),
            )
        self.finished_with_result.emit(result.ok, result.message, result.error_code)


class AccountDialog(QDialog):
    CONTACT_GROUP = "479970475"

    def __init__(self, parent, account_manager, initial_mode: str = "login"):
        super().__init__(parent)
        self.account_manager = account_manager
        self.account_success = False
        self._worker: AccountActionWorker | None = None

        self.setWindowTitle("账号登录")
        self.setModal(True)
        self.setMinimumSize(740, 500)
        self.resize(780, 540)

        self._setup_ui()
        if initial_mode == "register":
            self._show_register()
        else:
            self._show_login()

    def _setup_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(0)

        shell = QFrame()
        shell.setObjectName("accountDialogCard")
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)

        shell_layout.addWidget(self._build_brand_panel())
        shell_layout.addWidget(self._build_form_panel(), 1)
        root.addWidget(shell)

    def _build_brand_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("accountBrandPanel")
        panel.setMinimumWidth(250)
        panel.setMaximumWidth(270)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(28, 30, 24, 28)
        layout.setSpacing(18)

        title = QLabel("凌一笔记")
        title.setObjectName("accountBrandTitle")
        layout.addWidget(title)

        subtitle = QLabel("登录账号后使用生成笔记功能")
        subtitle.setObjectName("accountBrandSubtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        features = [
            "未登录也能进入主界面",
            "开始生成前联网校验账号",
            "同账号新设备登录会让旧会话失效",
        ]
        for text in features:
            item = QLabel(f"• {text}")
            item.setObjectName("accountBrandItem")
            item.setWordWrap(True)
            layout.addWidget(item)

        layout.addStretch(1)

        contact_hint = QLabel("兑换码咨询 QQ 群")
        contact_hint.setObjectName("accountBrandContact")
        layout.addWidget(contact_hint)

        group_row = QHBoxLayout()
        group_row.setContentsMargins(0, 0, 0, 0)
        group_row.setSpacing(8)

        self.contact_group_entry = QLineEdit(self.CONTACT_GROUP)
        self.contact_group_entry.setObjectName("copyableContact")
        self.contact_group_entry.setReadOnly(True)
        self.contact_group_entry.setCursorPosition(0)
        self.contact_group_entry.setMinimumHeight(34)
        group_row.addWidget(self.contact_group_entry, 1)

        copy_btn = QPushButton("复制")
        copy_btn.setObjectName("quickButton")
        copy_btn.setMinimumWidth(66)
        copy_btn.clicked.connect(self._copy_contact_group)
        group_row.addWidget(copy_btn)
        layout.addLayout(group_row)

        return panel

    def _build_form_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("accountFormPanel")

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(32, 30, 32, 28)
        layout.setSpacing(16)

        self.form_title = QLabel("欢迎回来")
        self.form_title.setObjectName("accountDialogTitle")
        layout.addWidget(self.form_title)

        self.hint_label = QLabel("输入账号和密码继续使用。")
        self.hint_label.setObjectName("accountDialogSubtitle")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        mode_bar = QFrame()
        mode_bar.setObjectName("accountModeBar")
        mode_layout = QHBoxLayout(mode_bar)
        mode_layout.setContentsMargins(4, 4, 4, 4)
        mode_layout.setSpacing(4)

        self.login_tab_btn = QPushButton("登录")
        self.login_tab_btn.setObjectName("accountModeTab")
        self.login_tab_btn.setCheckable(True)
        self.login_tab_btn.clicked.connect(self._show_login)
        mode_layout.addWidget(self.login_tab_btn)

        self.register_tab_btn = QPushButton("兑换码注册")
        self.register_tab_btn.setObjectName("accountModeTab")
        self.register_tab_btn.setCheckable(True)
        self.register_tab_btn.clicked.connect(self._show_register)
        mode_layout.addWidget(self.register_tab_btn)
        layout.addWidget(mode_bar)

        self.stack = QStackedWidget()
        self.login_page = self._build_login_page()
        self.register_page = self._build_register_page()
        self.stack.addWidget(self.login_page)
        self.stack.addWidget(self.register_page)
        layout.addWidget(self.stack, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setMinimumHeight(28)
        layout.addWidget(self.status_label)

        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(10)

        self.close_btn = QPushButton("取消")
        self.close_btn.setObjectName("secondaryButton")
        self.close_btn.setMinimumHeight(42)
        self.close_btn.clicked.connect(self.reject)
        button_row.addWidget(self.close_btn)

        self.submit_btn = QPushButton("登录")
        self.submit_btn.setObjectName("primaryButton")
        self.submit_btn.setMinimumHeight(42)
        self.submit_btn.clicked.connect(self._submit)
        button_row.addWidget(self.submit_btn, 2)
        layout.addLayout(button_row)

        return panel

    def _build_login_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(12)

        self.login_username = self._new_line_edit("请输入账号")
        self.login_username.setText(self.account_manager.get_username())
        self._add_field(layout, "账号", self.login_username)

        self.login_password = self._new_line_edit("请输入密码", password=True)
        self.login_password.returnPressed.connect(self._submit)
        self._add_field(layout, "密码", self.login_password)

        tip = QLabel("登录状态会保存在本机；每次开始生成前都会联网校验账号状态。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        link_row = QHBoxLayout()
        link_row.addStretch(1)
        switch_btn = QPushButton("没有账号？用兑换码注册")
        switch_btn.setObjectName("linkButton")
        switch_btn.clicked.connect(self._show_register)
        link_row.addWidget(switch_btn)
        layout.addLayout(link_row)

        layout.addStretch(1)
        return page

    def _build_register_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.setSpacing(12)

        fields = QGridLayout()
        fields.setContentsMargins(0, 0, 0, 0)
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(10)

        self.register_username = self._new_line_edit("3-40 个字符，建议使用手机号或英文账号")
        self.register_password = self._new_line_edit("至少 6 位", password=True)
        self.register_code = self._new_line_edit("粘贴兑换码")
        self.register_code.returnPressed.connect(self._submit)

        self._add_grid_field(fields, 0, "账号", self.register_username)
        self._add_grid_field(fields, 1, "密码", self.register_password)
        self._add_grid_field(fields, 2, "兑换码", self.register_code)
        layout.addLayout(fields)

        tip = QLabel("注册成功后会自动登录，并继续本次生成操作。兑换码只用于开通账号，不会保存在本机。")
        tip.setObjectName("hintLabel")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        link_row = QHBoxLayout()
        link_row.addStretch(1)
        switch_btn = QPushButton("已有账号？去登录")
        switch_btn.setObjectName("linkButton")
        switch_btn.clicked.connect(self._show_login)
        link_row.addWidget(switch_btn)
        layout.addLayout(link_row)

        layout.addStretch(1)
        return page

    def _new_line_edit(self, placeholder: str, password: bool = False) -> QLineEdit:
        edit = QLineEdit()
        edit.setObjectName("authField")
        edit.setPlaceholderText(placeholder)
        edit.setMinimumHeight(42)
        edit.setClearButtonEnabled(True)
        if password:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        return edit

    def _add_field(self, layout: QVBoxLayout, label_text: str, widget: QLineEdit):
        label = QLabel(label_text)
        label.setObjectName("accountFieldLabel")
        layout.addWidget(label)
        layout.addWidget(widget)

    def _add_grid_field(self, layout: QGridLayout, row: int, label_text: str, widget: QLineEdit):
        label = QLabel(label_text)
        label.setObjectName("accountFieldLabel")
        label.setMinimumWidth(58)
        layout.addWidget(label, row, 0)
        layout.addWidget(widget, row, 1)
        layout.setColumnStretch(1, 1)

    def _show_login(self):
        self.stack.setCurrentWidget(self.login_page)
        self.form_title.setText("欢迎回来")
        self.hint_label.setText("输入账号和密码继续使用。")
        self.submit_btn.setText("登录")
        self.status_label.setText("")
        self.status_label.setObjectName("hintLabel")
        self._refresh_style(self.status_label)
        self.login_tab_btn.setChecked(True)
        self.register_tab_btn.setChecked(False)
        if self.login_username.text().strip():
            self.login_password.setFocus()
        else:
            self.login_username.setFocus()

    def _show_register(self):
        self.stack.setCurrentWidget(self.register_page)
        self.form_title.setText("兑换码注册")
        self.hint_label.setText("填写账号、密码和兑换码，开通后自动登录。")
        self.submit_btn.setText("注册并登录")
        self.status_label.setText("")
        self.status_label.setObjectName("hintLabel")
        self._refresh_style(self.status_label)
        self.login_tab_btn.setChecked(False)
        self.register_tab_btn.setChecked(True)
        self.register_username.setFocus()

    def _copy_contact_group(self):
        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(self.CONTACT_GROUP)
        self.contact_group_entry.setFocus()
        self.contact_group_entry.selectAll()
        self.status_label.setText("QQ群号已复制。")
        self.status_label.setObjectName("successLabel")
        self._refresh_style(self.status_label)

    def _refresh_style(self, widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _set_busy(self, busy: bool):
        self.submit_btn.setEnabled(not busy)
        self.close_btn.setEnabled(not busy)
        self.login_tab_btn.setEnabled(not busy)
        self.register_tab_btn.setEnabled(not busy)
        for widget in (
            self.login_username,
            self.login_password,
            self.register_username,
            self.register_password,
            self.register_code,
        ):
            widget.setEnabled(not busy)

    def _submit(self):
        if self.stack.currentWidget() == self.register_page:
            username = self.register_username.text().strip()
            password = self.register_password.text()
            redeem_code = self.register_code.text().strip()
            if not username or not password or not redeem_code:
                self._show_error("请填写账号、密码和兑换码。")
                return
            payload = {"username": username, "password": password, "redeem_code": redeem_code}
            action = "register"
            status = "正在注册账号..."
        else:
            username = self.login_username.text().strip()
            password = self.login_password.text()
            if not username or not password:
                self._show_error("请填写账号和密码。")
                return
            payload = {"username": username, "password": password}
            action = "login"
            status = "正在登录..."

        self.status_label.setText(status)
        self.status_label.setObjectName("hintLabel")
        self._refresh_style(self.status_label)
        self._set_busy(True)
        self._worker = AccountActionWorker(self.account_manager, action, payload)
        self._worker.finished_with_result.connect(self._on_action_finished)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()

    def _show_error(self, message: str):
        self.status_label.setText(message)
        self.status_label.setObjectName("errorLabel")
        self._refresh_style(self.status_label)

    def _on_action_finished(self, ok: bool, message: str, _error_code: str):
        self._set_busy(False)
        if ok:
            self.status_label.setText(message or "登录成功。")
            self.status_label.setObjectName("successLabel")
            self._refresh_style(self.status_label)
            self.account_success = True
            QTimer.singleShot(350, self.accept)
            return

        self._show_error(message or "操作失败，请稍后重试。")
