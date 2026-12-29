"""The row of quick replies inside a speech bubble (dynamic and static pet use the same one)."""
from __future__ import annotations

from typing import List

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QPushButton, QWidget

from lang import fonts

GAP = 6
TOP = 5            # space between her line and the first row

_STYLE = """
QPushButton { background-color: #fff0f5; color: #c22e63; border: 1px solid #ffb3cb; border-radius: %(r)dpx; padding: 0px 4px; }
QPushButton:hover { background-color: #ff4e88; color: #ffffff; border: 1px solid #ff4e88; }
QPushButton:pressed { background-color: #e03672; color: #ffffff; }
QPushButton:disabled { background-color: #ff4e88; color: #ffffff; border: 1px solid #ff4e88; }
"""


class QuickReplyBar(QWidget):
    picked = pyqtSignal(str)
    hovered = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.replies: List[str] = []
        self._buttons: List[QPushButton] = []
        self.hide()

    def _font(self, point_size: int) -> QFont:
        f = QFont()
        f.setFamilies(fonts("PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Segoe UI", "sans-serif"))
        f.setPointSize(max(8, min(18, point_size - 1)))
        return f

    def enterEvent(self, event):
        self.hovered.emit()
        super().enterEvent(event)

    def set_replies(self, replies: List[str]):
        self.replies = list(replies or [])
        for b in self._buttons:
            b.hide()
            b.deleteLater()
        self._buttons = []
        for text in self.replies:
            b = QPushButton(text.replace("&", "&&"), self)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c=False, t=text: self._pick(t))
            self._buttons.append(b)
        self.setVisible(bool(self.replies))

    def arrange(self, width: int, point_size: int) -> int:
        """Places the buttons in rows no wider than `width`; returns the height taken (0 without replies)."""
        if not self._buttons:
            self.setFixedSize(max(1, width), 0)
            return 0
        font = self._font(point_size)
        fm = QFontMetrics(font)
        h = fm.height() + 8
        x, y = 0, TOP
        for b, text in zip(self._buttons, self.replies):
            w = min(width, fm.horizontalAdvance(text) + 22)
            if x and x + w > width:
                x, y = 0, y + h + GAP
            b.setFont(font)
            b.setStyleSheet(_STYLE % {"r": h // 2 - 1})
            b.setGeometry(x, y, w, h)
            b.show()
            x += w + GAP
        self.setFixedSize(width, y + h)
        return y + h

    def _pick(self, text: str):
        """Leaves only the chosen one, so the click is seen while she thinks of an answer."""
        for b, t in zip(self._buttons, self.replies):
            if t == text:
                b.setEnabled(False)
                b.move(0, TOP)
            else:
                b.hide()
        self.picked.emit(text)
