#!/usr/bin/env python3
"""
授权码生成器 GUI - 开发者工具 v3.0 (PyQt6)
用于为用户生成机器特定的授权码

使用方法：
    python tools/license_generator_gui.py
"""

import sys
import hmac
import hashlib

from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QLineEdit,
    QTextEdit,
    QFrame,
    QMessageBox,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

# IMPORTANT: 必须与 src/licensing/license_manager.py 中的密钥保持一致
SECRET_KEY = "myAuto-license-secret-key-2024-lingyi"

# ── 产品配置 ──
PRODUCT_BASE = "myAuto-notes"
DEFAULT_VERSION = "v6.0"
PRODUCT_ID = f"{PRODUCT_BASE}-{DEFAULT_VERSION}"


def generate_license(machine_id: str, product_id: str) -> str:
    """生成 HMAC-SHA256 授权码"""
    message = f"{machine_id}:{product_id}"
    signature = hmac.new(
        SECRET_KEY.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{machine_id}:{product_id}:{signature}"


class LicenseGeneratorApp(QMainWindow):
    """授权码生成器 GUI 应用 (PyQt6)"""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"凌一开发 - 授权管理控制台 ({DEFAULT_VERSION})")
        self.setFixedSize(800, 560)
        self._center_window()
        self._build_ui()

    def _center_window(self):
        screen = QApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            self.move(
                max(0, (g.width() - self.width()) // 2),
                max(0, (g.height() - self.height()) // 2),
            )

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Header ──
        header = QFrame()
        header.setStyleSheet(
            "background-color: #ffffff; border-bottom: 1px solid #e2e8f0;"
        )
        header.setFixedHeight(70)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(30, 0, 30, 0)

        title = QLabel("🔑 授权码生成器")
        title.setFont(QFont("Microsoft YaHei UI", 18, QFont.Weight.Bold))
        title.setStyleSheet("color: #1a202c; border: none;")
        header_layout.addWidget(title)

        version_label = QLabel(f" {DEFAULT_VERSION}")
        version_label.setFont(QFont("Consolas", 11))
        version_label.setStyleSheet(
            "color: #718096; background-color: #edf2f7; "
            "border-radius: 4px; padding: 2px 8px; border: none;"
        )
        header_layout.addWidget(version_label)
        header_layout.addStretch()
        layout.addWidget(header)

        # ── Main Content ──
        content = QWidget()
        content.setStyleSheet("background-color: #f0f2f5;")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 20, 30, 20)
        content_layout.setSpacing(16)

        # ── Input Card ──
        input_card = QFrame()
        input_card.setStyleSheet(
            "QFrame { background-color: #ffffff; border-radius: 10px; border: 1px solid #e2e8f0; }"
        )
        input_layout = QVBoxLayout(input_card)
        input_layout.setContentsMargins(20, 16, 20, 16)
        input_layout.setSpacing(10)

        step1 = QLabel("1️⃣ 输入机器码")
        step1.setFont(QFont("Microsoft YaHei UI", 14, QFont.Weight.Bold))
        step1.setStyleSheet("color: #2d3748; border: none;")
        input_layout.addWidget(step1)

        info = QLabel(f"当前产品版本: {PRODUCT_ID}")
        info.setFont(QFont("Microsoft YaHei UI", 11))
        info.setStyleSheet("color: #4a5568; border: none;")
        input_layout.addWidget(info)

        entry_row = QHBoxLayout()
        self.machine_id_entry = QLineEdit()
        self.machine_id_entry.setPlaceholderText("请粘贴用户提供的 64 位机器码...")
        self.machine_id_entry.setMinimumHeight(42)
        self.machine_id_entry.setFont(QFont("Consolas", 12))
        self.machine_id_entry.setStyleSheet(
            "border: 1px solid #e2e8f0; border-radius: 6px; padding: 6px 10px; background: #f7fafc;"
        )
        entry_row.addWidget(self.machine_id_entry)

        paste_btn = QPushButton("📋 粘贴")
        paste_btn.setMinimumHeight(42)
        paste_btn.setMinimumWidth(80)
        paste_btn.setStyleSheet(
            "QPushButton { background-color: #edf2f7; color: #2d3748; border: 1px solid #e2e8f0; "
            "border-radius: 6px; padding: 6px 12px; }"
            "QPushButton:hover { background-color: #e2e8f0; }"
        )
        paste_btn.clicked.connect(self._paste_machine_id)
        entry_row.addWidget(paste_btn)
        input_layout.addLayout(entry_row)

        content_layout.addWidget(input_card)

        # ── Generate Button ──
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        generate_btn = QPushButton("🚀 生成授权码")
        generate_btn.setMinimumHeight(48)
        generate_btn.setMinimumWidth(200)
        generate_btn.setFont(QFont("Microsoft YaHei UI", 13, QFont.Weight.Bold))
        generate_btn.setStyleSheet(
            "QPushButton { background-color: #3182ce; color: #ffffff; border: none; "
            "border-radius: 24px; padding: 8px 24px; }"
            "QPushButton:hover { background-color: #2b6cb0; }"
        )
        generate_btn.clicked.connect(self._generate_license)
        btn_row.addWidget(generate_btn)
        btn_row.addStretch()
        content_layout.addLayout(btn_row)

        # ── Output Card ──
        output_card = QFrame()
        output_card.setStyleSheet(
            "QFrame { background-color: #ffffff; border-radius: 10px; border: 1px solid #e2e8f0; }"
        )
        output_layout = QVBoxLayout(output_card)
        output_layout.setContentsMargins(20, 16, 20, 16)
        output_layout.setSpacing(10)

        step2 = QLabel("2️⃣ 生成结果")
        step2.setFont(QFont("Microsoft YaHei UI", 14, QFont.Weight.Bold))
        step2.setStyleSheet("color: #2d3748; border: none;")
        output_layout.addWidget(step2)

        self.result_text = QTextEdit()
        self.result_text.setReadOnly(True)
        self.result_text.setMinimumHeight(80)
        self.result_text.setMaximumHeight(100)
        self.result_text.setFont(QFont("Consolas", 11))
        self.result_text.setStyleSheet(
            "background-color: #f7fafc; color: #4a5568; border: 1px solid #e2e8f0; border-radius: 6px; padding: 8px;"
        )
        output_layout.addWidget(self.result_text)

        footer_row = QHBoxLayout()
        footer_row.addStretch()

        clear_btn = QPushButton("🗑️ 清空")
        clear_btn.setMinimumHeight(38)
        clear_btn.setMinimumWidth(80)
        clear_btn.setStyleSheet(
            "QPushButton { background-color: transparent; color: #718096; border: 1px solid #e2e8f0; "
            "border-radius: 6px; padding: 6px 12px; }"
            "QPushButton:hover { background-color: #edf2f7; }"
        )
        clear_btn.clicked.connect(self._clear_all)
        footer_row.addWidget(clear_btn)

        self.copy_btn = QPushButton("✅ 复制并完成")
        self.copy_btn.setMinimumHeight(38)
        self.copy_btn.setFont(QFont("Microsoft YaHei UI", 12, QFont.Weight.Bold))
        self.copy_btn.setEnabled(False)
        self.copy_btn.setStyleSheet(
            "QPushButton { background-color: #48bb78; color: #ffffff; border: none; "
            "border-radius: 6px; padding: 6px 16px; }"
            "QPushButton:hover { background-color: #38a169; }"
            "QPushButton:disabled { background-color: #c6f6d5; color: #9ae6b4; }"
        )
        self.copy_btn.clicked.connect(self._copy_result)
        footer_row.addWidget(self.copy_btn)

        output_layout.addLayout(footer_row)
        content_layout.addWidget(output_card)
        content_layout.addStretch()

        layout.addWidget(content, 1)

    def _paste_machine_id(self):
        clipboard = QApplication.clipboard()
        if clipboard:
            text = clipboard.text().strip()
            if text:
                self.machine_id_entry.setText(text)

    def _generate_license(self):
        machine_id = self.machine_id_entry.text().strip()
        if not machine_id:
            QMessageBox.warning(self, "提示", "请先输入或粘贴机器码！")
            return
        if len(machine_id) != 64:
            QMessageBox.critical(
                self,
                "格式错误",
                "机器码长度不正确（应为 64 位）。\n请检查是否完整复制。",
            )
            return

        try:
            code = generate_license(machine_id, PRODUCT_ID)
            self.result_text.setPlainText(code)
            self.result_text.setStyleSheet(
                "background-color: #f0fff4; color: #2f855a; border: 1px solid #c6f6d5; "
                "border-radius: 6px; padding: 8px;"
            )
            self.copy_btn.setEnabled(True)
            QMessageBox.information(
                self, "生成成功", "授权码已生成！\n点击右下角按钮复制。"
            )
        except Exception as e:
            QMessageBox.critical(self, "错误", f"生成失败: {e}")

    def _copy_result(self):
        code = self.result_text.toPlainText().strip()
        if code:
            clipboard = QApplication.clipboard()
            if clipboard:
                clipboard.setText(code)
            QMessageBox.information(self, "复制成功", "授权码已复制到剪贴板！")

    def _clear_all(self):
        self.machine_id_entry.clear()
        self.result_text.clear()
        self.result_text.setStyleSheet(
            "background-color: #f7fafc; color: #4a5568; border: 1px solid #e2e8f0; "
            "border-radius: 6px; padding: 8px;"
        )
        self.copy_btn.setEnabled(False)


def main():
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    window = LicenseGeneratorApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
