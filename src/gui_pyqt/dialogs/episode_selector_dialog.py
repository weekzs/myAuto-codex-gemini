"""
集数选择对话框 — 让用户勾选合集中感兴趣的分集。
支持全选/全不选、范围输入（如 "1,3,5-8"），自适应滚动列表。
"""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QWidget,
    QCheckBox,
    QFrame,
    QLineEdit,
    QMessageBox,
)
from PyQt6.QtCore import Qt


class EpisodeSelectorDialog(QDialog):
    """
    弹出合集分集列表，让用户勾选需要生成笔记的集数。

    Args:
        parent: 父窗口
        entries: list of dict with keys: index(int), title(str), duration(int)
        playlist_title: 合集标题
        preselected: 已选集数的 index 列表（1-based），用于回显
    """

    def __init__(
        self,
        parent,
        entries: list,
        playlist_title: str = "合集",
        preselected: list = None,
    ):
        super().__init__(parent)
        self.entries = entries
        self.playlist_title = playlist_title
        self._preselected = set(preselected or [])
        self._checkboxes: dict[int, QCheckBox] = {}  # index -> checkbox

        self.setWindowTitle(f"选择集数 — {playlist_title}")
        self.setModal(True)
        self.setMinimumSize(520, 520)
        self.resize(560, 600)

        self._build_ui()

    # ------------------------------------------------------------------ #
    #  UI
    # ------------------------------------------------------------------ #

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        # 标题
        title_lbl = QLabel(f"合集：{self.playlist_title}")
        title_lbl.setStyleSheet("font-weight: bold; font-size: 13px;")
        root.addWidget(title_lbl)

        count_lbl = QLabel(f"共 {len(self.entries)} 集，勾选需要生成笔记的集数：")
        count_lbl.setStyleSheet("color: #666;")
        root.addWidget(count_lbl)

        # 快捷操作栏
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)

        all_btn = QPushButton("全选")
        all_btn.setObjectName("quickButton")
        all_btn.setFixedWidth(72)
        all_btn.clicked.connect(self._select_all)
        quick_row.addWidget(all_btn)

        none_btn = QPushButton("全不选")
        none_btn.setObjectName("quickButton")
        none_btn.setFixedWidth(72)
        none_btn.clicked.connect(self._deselect_all)
        quick_row.addWidget(none_btn)

        # 范围输入
        range_lbl = QLabel("快速输入集数：")
        quick_row.addWidget(range_lbl)

        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("如: 1,3,5-8")
        self.range_edit.setFixedWidth(120)
        quick_row.addWidget(self.range_edit)

        apply_btn = QPushButton("应用")
        apply_btn.setObjectName("quickButton")
        apply_btn.setFixedWidth(56)
        apply_btn.clicked.connect(self._apply_range)
        quick_row.addWidget(apply_btn)

        quick_row.addStretch()
        root.addLayout(quick_row)

        # 分隔线
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        root.addWidget(line)

        # 滚动列表
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        list_widget = QWidget()
        list_layout = QVBoxLayout(list_widget)
        list_layout.setContentsMargins(4, 4, 4, 4)
        list_layout.setSpacing(2)

        for entry in self.entries:
            idx = entry.get("index", 0)
            title = entry.get("title", f"第{idx}集")
            duration = entry.get("duration", 0)
            dur_text = self._fmt_duration(duration) if duration else ""

            cb = QCheckBox(
                f"第 {idx} 集  {title}" + (f"  [{dur_text}]" if dur_text else "")
            )
            cb.setChecked(idx in self._preselected)
            cb.setToolTip(title)
            self._checkboxes[idx] = cb
            list_layout.addWidget(cb)

        list_layout.addStretch()
        scroll.setWidget(list_widget)
        root.addWidget(scroll, 1)

        # 底部状态 + 按钮
        bottom_row = QHBoxLayout()

        self.status_lbl = QLabel()
        self._update_status()
        bottom_row.addWidget(self.status_lbl)
        bottom_row.addStretch()

        cancel_btn = QPushButton("取消")
        cancel_btn.setObjectName("quickButton")
        cancel_btn.setFixedWidth(80)
        cancel_btn.clicked.connect(self.reject)
        bottom_row.addWidget(cancel_btn)

        ok_btn = QPushButton("确定")
        ok_btn.setObjectName("primaryButton")
        ok_btn.setFixedWidth(80)
        ok_btn.clicked.connect(self._on_ok)
        bottom_row.addWidget(ok_btn)

        root.addLayout(bottom_row)

        # 每次勾选变化更新状态
        for cb in self._checkboxes.values():
            cb.stateChanged.connect(lambda _: self._update_status())

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _select_all(self):
        for cb in self._checkboxes.values():
            cb.setChecked(True)

    def _deselect_all(self):
        for cb in self._checkboxes.values():
            cb.setChecked(False)

    def _apply_range(self):
        """解析范围字符串并勾选对应集数，如 '1,3,5-8'"""
        text = self.range_edit.text().strip()
        if not text:
            return
        indices = set()
        try:
            for part in text.split(","):
                part = part.strip()
                if "-" in part:
                    a, b = part.split("-", 1)
                    indices.update(range(int(a.strip()), int(b.strip()) + 1))
                elif part:
                    indices.add(int(part))
        except ValueError:
            QMessageBox.warning(
                self, "格式错误", "集数格式不正确，请输入如 1,3,5-8 这样的格式"
            )
            return

        # 仅勾选存在的集数
        valid = set(self._checkboxes.keys())
        to_select = indices & valid
        invalid = indices - valid
        if invalid:
            QMessageBox.information(
                self,
                "提示",
                f"以下集数不存在，已忽略：{', '.join(str(i) for i in sorted(invalid))}",
            )
        self._deselect_all()
        for i in to_select:
            self._checkboxes[i].setChecked(True)

    def _update_status(self):
        selected = sum(1 for cb in self._checkboxes.values() if cb.isChecked())
        total = len(self._checkboxes)
        self.status_lbl.setText(f"已选 {selected} / {total} 集")

    def _on_ok(self):
        selected = self.get_selected_indices()
        if not selected:
            QMessageBox.warning(self, "提示", "请至少选择一集")
            return
        self.accept()

    def get_selected_indices(self) -> list:
        """返回已勾选的集数 index 列表（1-based，按升序排列）"""
        return sorted(idx for idx, cb in self._checkboxes.items() if cb.isChecked())

    @staticmethod
    def _fmt_duration(seconds: int) -> str:
        m, s = divmod(int(seconds), 60)
        h, m = divmod(m, 60)
        if h:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m}:{s:02d}"
