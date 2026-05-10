"""
Activation dialog for license management.
Clean, friendly layout.
"""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QFrame,
)
from PyQt6.QtCore import QThread, QTimer, pyqtSignal


class ActivationWorker(QThread):
    """Redeem code in the background so the dialog stays responsive."""

    activation_finished = pyqtSignal(bool, str, str)

    def __init__(self, license_manager, redeem_code: str):
        super().__init__()
        self.license_manager = license_manager
        self.redeem_code = redeem_code

    def run(self):
        result = self.license_manager.activate_with_result(self.redeem_code)
        self.activation_finished.emit(result.ok, result.message, result.error_code)


class ActivationDialog(QDialog):
    """Dialog for entering and activating license code."""

    CONTACT_GROUP = "479970475"

    def __init__(self, parent, license_manager, _unused_device_id=None):
        super().__init__(parent)
        self.license_manager = license_manager
        self.activation_success = False
        self._activation_worker = None

        self.setWindowTitle("软件激活")
        self.setModal(True)
        self.setMinimumSize(520, 320)
        self.resize(560, 360)

        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # Title
        title = QLabel("软件激活")
        title.setObjectName("appTitle")
        layout.addWidget(title)

        hint = QLabel("输入兑换码以解锁生成笔记功能")
        hint.setObjectName("hintLabel")
        layout.addWidget(hint)
        layout.addSpacing(4)

        # Content card
        card = QFrame()
        card.setObjectName("contentFrame")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        # Redeem code input
        card_layout.addWidget(QLabel("兑换码"))
        self.license_entry = QLineEdit()
        self.license_entry.setPlaceholderText("粘贴兑换码")
        self.license_entry.setMinimumHeight(40)
        card_layout.addWidget(self.license_entry)

        # Status label
        self.status_label = QLabel("")
        card_layout.addWidget(self.status_label)

        # Contact
        contact_hint = QLabel("没有兑换码？加入 QQ 群获取。")
        contact_hint.setObjectName("hintLabel")
        contact_hint.setWordWrap(True)
        card_layout.addWidget(contact_hint)

        contact_row = QHBoxLayout()
        contact_row.setSpacing(8)
        contact_row.addWidget(QLabel("QQ群号"))
        self.contact_group_entry = QLineEdit(self.CONTACT_GROUP)
        self.contact_group_entry.setReadOnly(True)
        self.contact_group_entry.setMinimumHeight(34)
        contact_row.addWidget(self.contact_group_entry, 1)

        copy_contact_btn = QPushButton("复制")
        copy_contact_btn.setObjectName("quickButton")
        copy_contact_btn.setMinimumWidth(72)
        copy_contact_btn.clicked.connect(self._copy_contact_group)
        contact_row.addWidget(copy_contact_btn)
        card_layout.addLayout(contact_row)

        card_layout.addStretch()
        layout.addWidget(card, 1)

        # Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("secondaryButton")
        close_btn.setMinimumWidth(96)
        close_btn.clicked.connect(self.reject)
        btn_layout.addWidget(close_btn)

        self.activate_btn = QPushButton("激活")
        self.activate_btn.setObjectName("primaryButton")
        self.activate_btn.setMinimumWidth(110)
        self.activate_btn.setMinimumHeight(40)
        self.activate_btn.clicked.connect(self._activate)
        btn_layout.addWidget(self.activate_btn)

        layout.addLayout(btn_layout)

    def _refresh_style(self, widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _copy_contact_group(self):
        from PyQt6.QtWidgets import QApplication

        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(self.CONTACT_GROUP)
        self.contact_group_entry.selectAll()

    def _activate(self):
        code = self.license_entry.text().strip()

        if not code:
            self.status_label.setText("请先输入兑换码")
            self.status_label.setObjectName("errorLabel")
            self._refresh_style(self.status_label)
            return

        self.status_label.setText("正在连接激活服务器...")
        self.status_label.setObjectName("hintLabel")
        self._refresh_style(self.status_label)
        self.license_entry.setEnabled(False)
        self.activate_btn.setEnabled(False)

        self._activation_worker = ActivationWorker(self.license_manager, code)
        self._activation_worker.activation_finished.connect(self._on_activation_finished)
        self._activation_worker.finished.connect(self._activation_worker.deleteLater)
        self._activation_worker.start()

    def _on_activation_finished(self, ok: bool, message: str, _error_code: str):
        self.license_entry.setEnabled(True)
        self.activate_btn.setEnabled(True)

        if ok:
            self.status_label.setText(message or "激活成功")
            self.status_label.setObjectName("successLabel")
            self._refresh_style(self.status_label)
            self.activation_success = True
            QTimer.singleShot(400, self.accept)
            return

        self.status_label.setText(message or "兑换码无效，请检查后重试")
        self.status_label.setObjectName("errorLabel")
        self._refresh_style(self.status_label)
