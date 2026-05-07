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
    QTextEdit,
    QLineEdit,
    QFrame,
)
from PyQt6.QtCore import Qt, QTimer


class ActivationDialog(QDialog):
    """Dialog for entering and activating license code."""

    def __init__(self, parent, license_manager, machine_id):
        super().__init__(parent)
        self.license_manager = license_manager
        self.machine_id = machine_id
        self.activation_success = False

        self.setWindowTitle("软件激活")
        self.setModal(True)
        self.setMinimumSize(620, 440)
        self.resize(640, 460)

        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # Title
        title = QLabel("软件激活")
        title.setObjectName("appTitle")
        layout.addWidget(title)

        hint = QLabel("输入授权码以解锁全部功能")
        hint.setObjectName("hintLabel")
        layout.addWidget(hint)
        layout.addSpacing(4)

        # Content card
        card = QFrame()
        card.setObjectName("contentFrame")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        # Product ID
        pid_label = QLabel("产品ID")
        card_layout.addWidget(pid_label)
        pid_value = QLabel(self.license_manager.get_product_id())
        pid_value.setObjectName("modelInfo")
        card_layout.addWidget(pid_value)

        # Machine ID
        card_layout.addSpacing(4)
        card_layout.addWidget(QLabel("机器码"))
        self.machine_id_box = QTextEdit()
        self.machine_id_box.setPlainText(self.machine_id)
        self.machine_id_box.setReadOnly(True)
        self.machine_id_box.setMaximumHeight(60)
        card_layout.addWidget(self.machine_id_box)

        # Copy machine ID button
        copy_row = QHBoxLayout()
        copy_btn = QPushButton("复制机器码")
        copy_btn.setObjectName("quickButton")
        copy_btn.setMinimumWidth(100)
        copy_btn.clicked.connect(self._copy_machine_id)
        copy_row.addWidget(copy_btn)
        copy_row.addStretch()
        card_layout.addLayout(copy_row)

        # License code input
        card_layout.addSpacing(4)
        card_layout.addWidget(QLabel("授权码"))
        self.license_entry = QLineEdit()
        self.license_entry.setPlaceholderText("粘贴授权码")
        self.license_entry.setMinimumHeight(40)
        card_layout.addWidget(self.license_entry)

        # Status label
        self.status_label = QLabel("")
        card_layout.addWidget(self.status_label)

        # Hint
        contact_hint = QLabel(
            "没有授权码？请联系开发者获取：\n微信：15558211176\nQQ：2164138542"
        )
        contact_hint.setObjectName("hintLabel")
        contact_hint.setWordWrap(True)
        card_layout.addWidget(contact_hint)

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

        activate_btn = QPushButton("激活")
        activate_btn.setObjectName("primaryButton")
        activate_btn.setMinimumWidth(110)
        activate_btn.setMinimumHeight(40)
        activate_btn.clicked.connect(self._activate)
        btn_layout.addWidget(activate_btn)

        layout.addLayout(btn_layout)

    def _copy_machine_id(self):
        from PyQt6.QtWidgets import QApplication

        clipboard = QApplication.clipboard()
        if clipboard:
            clipboard.setText(self.machine_id)

    def _refresh_style(self, widget):
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _activate(self):
        code = self.license_entry.text().strip()

        if not code:
            self.status_label.setText("请先输入授权码")
            self.status_label.setObjectName("errorLabel")
            self._refresh_style(self.status_label)
            return

        if self.license_manager.activate(code):
            self.status_label.setText("激活成功")
            self.status_label.setObjectName("successLabel")
            self._refresh_style(self.status_label)
            self.activation_success = True
            QTimer.singleShot(400, self.accept)
        else:
            self.status_label.setText("授权码无效，请检查后重试")
            self.status_label.setObjectName("errorLabel")
            self._refresh_style(self.status_label)
