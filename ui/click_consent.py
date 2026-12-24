"""The small bar that asks before she clicks or sends something, or counts down so that the user can stop her."""
import math
import time
from typing import Callable, Optional, Union

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

COUNTDOWN = 3.0
ASK_SECONDS = 20.0             # no answer is a no
OTHER = "other"                # the answer of the third button

_STYLE = """
QWidget#card { background-color: #1a162b; border: 2px solid #ff7aa6; border-radius: 10px; }
QLabel { color: #ffffff; font-size: 14px; }
QPushButton { background-color: #2f2847; color: #ffffff; border: 1px solid #5b4f86; border-radius: 8px; padding: 5px 14px; font-size: 14px; }
QPushButton:hover { background-color: #43396a; }
QPushButton#go { background-color: #ff4e88; border: 1px solid #ff4e88; font-weight: bold; }
"""


class ClickConsent(QWidget):
    def __init__(self, escape_pressed: Callable[[], bool] = lambda: False):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(_STYLE)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QWidget(self)
        card.setObjectName("card")
        outer.addWidget(card)
        row = QHBoxLayout(card)
        row.setContentsMargins(14, 10, 12, 10)
        row.setSpacing(10)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.go = QPushButton("让她点")
        self.go.setObjectName("go")
        self.no = QPushButton("取消")
        self.other = QPushButton()
        for w in (self.label, self.go, self.other, self.no):
            row.addWidget(w)
        for b in (self.go, self.other, self.no):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.go.clicked.connect(lambda: self._finish(True))
        self.other.clicked.connect(lambda: self._finish(OTHER))
        self.no.clicked.connect(lambda: self._finish(False))
        self._escape = escape_pressed
        self._done: Optional[Callable[[Union[bool, str]], None]] = None
        self._ask, self._end = False, 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def pending(self) -> bool:
        return self._done is not None

    def start(self, text: str, spot: QPoint, ask: bool, done: Callable[[Union[bool, str]], None],
              yes: str = "让她点", other: str = "", seconds: float = 0.0):
        """done(True) after a yes (ask) or when the countdown runs out; done(False) otherwise. Called once.
        other: the text of a third button, which is done(OTHER)."""
        self.cancel()
        self._done, self._ask = done, ask
        self._end = time.monotonic() + (seconds or (ASK_SECONDS if ask else COUNTDOWN))
        self.label.setText(text)
        self.go.setText(yes)
        self.go.setVisible(ask)
        self.other.setText(other)
        self.other.setVisible(bool(ask and other))
        self.no.setText("不要" if ask else "取消")
        self._tick()
        self.adjustSize()
        screen = QGuiApplication.screenAt(spot) or QGuiApplication.primaryScreen()
        if screen:                                  # beside the target, never on it
            g = screen.availableGeometry()
            y = spot.y() + 60 if spot.y() + 60 + self.height() < g.bottom() else spot.y() - 60 - self.height()
            self.move(max(g.left() + 8, min(spot.x() - self.width() // 2, g.right() - self.width() - 8)), y)
        self.show()
        self.raise_()
        self._timer.start()

    def cancel(self):
        if self._done:
            self._finish(False)

    def _tick(self):
        left = self._end - time.monotonic()
        if self._escape():
            self._finish(False)
        elif left <= 0:
            self._finish(not self._ask)
        elif not self._ask:
            self.no.setText(f"取消 ({math.ceil(left)})")

    def _finish(self, yes: Union[bool, str]):
        done, self._done = self._done, None
        self._timer.stop()
        self.hide()
        if done:
            done(yes)
