"""The sign on the screen while she watches along: that it is running, what she gets right now, and how to stop it."""

from typing import Optional

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLayout, QPushButton, QVBoxLayout, QWidget

_STYLE = """
QWidget#card { background-color: #1a162b; border: 2px solid #ff4e88; border-radius: 12px; }
QLabel { color: #ffffff; font-size: 14px; }
QLabel#state { color: #cfc6ea; font-size: 12px; }
QPushButton { background-color: #2f2847; color: #ffffff; border: 1px solid #5b4f86; border-radius: 8px; padding: 4px 12px; font-size: 13px; }
QPushButton:hover { background-color: #43396a; }
QPushButton#end { background-color: #ff4e88; border: 1px solid #ff4e88; font-weight: bold; }
"""


class _Dot(QWidget):
    """Red while something leaves the computer, grey while nothing does."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(14, 14)
        self.sending, self.bright = False, True

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#ff3b5c" if self.bright else "#8f2a45") if self.sending else QColor("#7d7893"))
        painter.drawEllipse(1, 1, 12, 12)


class LiveBadge(QWidget):
    hush = pyqtSignal()
    end = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("哈Gemi 陪看")
        self.setStyleSheet(_STYLE)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)        # always as large as its words
        card = QWidget(self)
        card.setObjectName("card")
        outer.addWidget(card)
        row = QHBoxLayout(card)
        row.setContentsMargins(12, 8, 10, 8)
        row.setSpacing(9)
        self.dot = _Dot()
        self.title, self.state = QLabel(), QLabel()
        self.state.setObjectName("state")
        words = QVBoxLayout()
        words.setSpacing(1)
        for label in (self.title, self.state):
            label.setTextFormat(Qt.TextFormat.PlainText)
            words.addWidget(label)
        self.quiet_button, self.end_button = QPushButton("别说了"), QPushButton("结束")
        self.quiet_button.setToolTip("让她把这句话停下来，陪看继续")
        self.end_button.setObjectName("end")
        row.addWidget(self.dot)
        row.addLayout(words)
        row.addSpacing(4)
        for button, signal in ((self.quiet_button, self.hush), (self.end_button, self.end)):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(signal)
            row.addWidget(button)
        self._grip: Optional[QPoint] = None
        self._moved = False

    def show_on(self, screen) -> None:
        """In the top right corner of this screen, or where the user has dragged it."""
        self.adjustSize()
        screen = screen or QGuiApplication.primaryScreen()
        if screen and not self._moved:
            g = screen.availableGeometry()
            self.move(g.right() - self.width() - 16, g.top() + 16)
        self.show()
        self.raise_()

    def update_state(self, title: str, state: str, sending: bool) -> None:
        self.dot.sending, self.dot.bright = sending, not self.dot.bright
        self.dot.update()
        if (title, state) == (self.title.text(), self.state.text()):
            return
        self.title.setText(title)
        self.state.setText(state)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.isVisible() and event.oldSize().width() > 0:        # the right edge stays where it is
            self.move(self.x() + event.oldSize().width() - event.size().width(), self.y())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._grip = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event) -> None:
        if self._grip is not None:
            self._moved = True
            self.move(event.globalPosition().toPoint() - self._grip)

    def mouseReleaseEvent(self, _event) -> None:
        self._grip = None
