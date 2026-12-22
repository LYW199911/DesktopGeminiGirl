"""Settings → "她记得的事": what the user told her (brain/long_memory.py), to look through, add to or delete."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from brain.long_memory import MAX_LEN, LongMemory


class MemoryDialog(QDialog):
    def __init__(self, parent=None, memory: LongMemory = None):
        super().__init__(parent)
        self.memory = memory or LongMemory.instance()
        self.setWindowTitle("她记得的事")
        self.resize(640, 460)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        hint = QLabel("你跟她说话时，她会挑值得记的事记在这里（喜好、计划、约定、日子），只记你说的，不记屏幕内容。\n"
                      "文件只存在你的电脑上；跟她说话或她想起某件事时，会把相关的几条发给你选的 AI。\n"
                      "姓名、证件、卡号、密码、住址、收入、健康这类内容不会存。直接跟她说“忘掉这件事”也行。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #a49cb8; font-size: 11px;")
        lay.addWidget(hint)

        self.list = QTreeWidget()
        self.list.setHeaderLabels(["记得的事", "日期", "哪天说的"])
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.header().setStretchLastSection(False)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.list.setColumnWidth(1, 105)
        self.list.setColumnWidth(2, 105)
        self.list.itemSelectionChanged.connect(self._on_select)
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setMaxLength(MAX_LEN)
        self.input.setPlaceholderText("手动加一条，例如: 主人喜欢喝冰美式")
        self.input.returnPressed.connect(self._add)
        row.addWidget(self.input, 1)
        self.btn_add = QPushButton("添加")
        self.btn_add.clicked.connect(self._add)
        row.addWidget(self.btn_add)
        lay.addLayout(row)

        row = QHBoxLayout()
        self.btn_delete = QPushButton("删除选中")
        self.btn_delete.clicked.connect(self._delete)
        self.btn_clear = QPushButton("全部忘掉")
        self.btn_clear.clicked.connect(self._clear)
        self.lbl_state = QLabel()
        close = QPushButton("关闭")
        close.clicked.connect(self.accept)
        for b in (self.btn_add, self.btn_delete, self.btn_clear, close):
            b.setObjectName("SecondaryBtn")
            b.setAutoDefault(False)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_clear)
        row.addWidget(self.lbl_state, 1, Qt.AlignmentFlag.AlignCenter)
        row.addWidget(close)
        lay.addLayout(row)
        self.refresh()

    def refresh(self):
        self.list.clear()
        notes = self.memory.all()
        for n in notes:
            item = QTreeWidgetItem([n["text"], n.get("due", ""), time.strftime("%Y-%m-%d", time.localtime(n["created"]))])
            item.setData(0, Qt.ItemDataRole.UserRole, n["id"])
            item.setToolTip(0, n["text"])
            self.list.addTopLevelItem(item)
        self.lbl_state.setText(f"共 {len(notes)} 条" if notes else "还没有，跟她聊聊你的喜好或计划吧")
        self.btn_clear.setEnabled(bool(notes))
        self._on_select()

    def _on_select(self):
        self.btn_delete.setEnabled(bool(self.list.selectedItems()))

    def _add(self):
        text = self.input.text().strip()
        if not text:
            return
        if self.memory.add(text):
            self.input.clear()
            self.refresh()
        else:
            self.lbl_state.setText("没有存：太短、已经记得，或者像是隐私内容")

    def _delete(self):
        for item in self.list.selectedItems():
            self.memory.remove(item.data(0, Qt.ItemDataRole.UserRole))
        self.refresh()

    def _clear(self):
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(self, "全部忘掉", "让她忘掉这里的所有事吗？不能恢复。",
                                yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == yes:
            self.memory.clear()
            self.refresh()
