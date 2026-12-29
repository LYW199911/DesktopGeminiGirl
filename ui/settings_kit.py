"""The look of the settings center: cards made of rows, with the control column at the same place on every page.

Titles, hints, buttons and entries given to these functions are shown in the language in use (lang.tr); only a sentence with
values in it has to go through tr() before."""
from __future__ import annotations

import ctypes
import sys
from typing import Callable

from PyQt6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QScrollArea,
                             QSizePolicy, QSlider, QVBoxLayout, QWidget)

from lang import original, tr

PAGE_W = 780            # the page keeps this width in a wider window
CONTROL_W = 390         # the right-hand column, where every control ends at the same line
PINK, LINE, MUTED = "#ff4e88", "#332b4f", "#a49cb8"

SIDE, BACK = "#130f22", "#18142a"


def tint_title_bar(window: QWidget, color: str = BACK) -> bool:
    """The system's title bar in the colour of the window (Windows 11; just dark on Windows 10)."""
    if sys.platform != "win32":
        return False
    try:
        c = QColor(color)
        put = ctypes.windll.dwmapi.DwmSetWindowAttribute
        ok = False
        for attr, value in ((20, 1), (35, c.red() | c.green() << 8 | c.blue() << 16), (36, 0xF6E8EC)):   # dark, bar, text (BGR)
            v = ctypes.c_int(value)
            ok = put(ctypes.c_void_p(int(window.winId())), attr, ctypes.byref(v), ctypes.sizeof(v)) == 0 or ok
        return ok
    except (AttributeError, OSError):
        return False


class TitleBar(QObject):
    """Keeps the title bar of `window`, and of the boxes that open over it, in their own dark colour."""

    def __init__(self, window: QWidget, color: str = BACK):
        super().__init__(window)
        self.window, self.color = window, color
        window.installEventFilter(self)

    def eventFilter(self, o, e):
        if e.type() == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
            tint_title_bar(o, self.color if o is self.window else BACK)
        elif e.type() == QEvent.Type.ChildPolished and isinstance(e.child(), QDialog) and not isinstance(e.child(), QFileDialog):
            e.child().removeEventFilter(self)
            e.child().installEventFilter(self)
        return False


STYLE = """
QMainWindow, QDialog, QMessageBox { background-color: #18142a; }
QWidget { color: #ece8f6; font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Segoe UI", sans-serif; font-size: 13px; }
QToolTip { background-color: #2a2342; color: #ece8f6; border: 1px solid #4a3e6b; padding: 6px; }
QScrollArea, QWidget#Page { background: transparent; border: none; }

QListWidget#Nav { background-color: #130f22; border: none; padding: 10px 8px; outline: none; }
QListWidget#Nav::item { height: 38px; padding-left: 12px; margin: 1px 0; border-radius: 8px; color: #b3abc9; }
QListWidget#Nav::item:hover { background-color: #211b36; color: #ffffff; }
QListWidget#Nav::item:selected { background-color: #ff4e88; color: #ffffff; font-weight: bold; }
QWidget#Side { background-color: #130f22; }
QWidget#Bottom { background-color: #18142a; border-top: 1px solid #2a2342; }

QFrame#Card { background-color: #211b36; border: 1px solid #2f2749; border-radius: 12px; }
QLabel#PageTitle { font-size: 20px; font-weight: bold; color: #ffffff; }
QLabel#CardTitle { font-size: 13px; font-weight: bold; color: #ff8fb3; }
QLabel#Hint, QLabel#Value { color: #a49cb8; font-size: 12px; }
QGroupBox { background-color: #211b36; border: 1px solid #2f2749; border-radius: 12px; margin-top: 28px; padding: 14px 14px 12px 14px; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 2px; padding: 0; color: #ff8fb3; }

QLineEdit, QComboBox, QTextEdit, QSpinBox, QKeySequenceEdit {
    background-color: #161126; border: 1px solid #3b3258; border-radius: 8px; padding: 0 10px; color: #ffffff;
    selection-background-color: #ff4e88; min-height: 32px; }
QTextEdit { padding: 8px 10px; }
QLineEdit:hover, QComboBox:hover, QTextEdit:hover { border-color: #55487d; }
QLineEdit:focus, QComboBox:focus, QTextEdit:focus { border-color: #ff4e88; }
QLineEdit:disabled, QComboBox:disabled { color: #7d7594; border-color: #2f2749; }
QComboBox { padding-right: 28px; }
QComboBox QLineEdit { border: none; padding: 0; background: transparent; min-height: 0; }
QComboBox::drop-down { border: none; width: 28px; }
QComboBox::down-arrow { image: none; }
QComboBox QAbstractItemView { background-color: #211b36; border: 1px solid #4a3e6b; padding: 4px; outline: none;
    selection-background-color: #ff4e88; selection-color: #ffffff; }
QComboBox QAbstractItemView::item { min-height: 28px; padding: 0 6px; }

QPushButton { background-color: #ff4e88; color: #ffffff; border: none; border-radius: 8px; padding: 0 16px; min-height: 34px; font-weight: bold; }
QPushButton:hover { background-color: #ff689a; }
QPushButton:pressed { background-color: #e03b73; }
QPushButton:disabled { background-color: #2a2342; color: #7d7594; }
QPushButton#SecondaryBtn { background-color: #2c2446; border: 1px solid #43385f; color: #ddd7ec; font-weight: normal; padding: 0 13px; min-height: 32px; }
QPushButton#SecondaryBtn:hover { background-color: #3a3059; color: #ffffff; }
QPushButton#SecondaryBtn:disabled { color: #6f6787; }

QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 4px; background: #3a3158; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #ff4e88; border-radius: 2px; }
QSlider::handle:horizontal { background: #ffffff; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }
QSlider::handle:horizontal:hover { background: #ffd3e1; }
QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled { background: #5a5073; }

QProgressBar { background-color: #3a3158; border: none; border-radius: 4px; min-height: 8px; max-height: 8px; }
QProgressBar::chunk { background-color: #ff4e88; border-radius: 4px; }

QTextBrowser, QTreeWidget { background-color: #130f22; border: 1px solid #2f2749; border-radius: 10px; padding: 8px; }
QTreeWidget::item { min-height: 24px; }
QTreeWidget::item:selected { background-color: #4a2f55; color: #ffffff; }
QHeaderView::section { background-color: #211b36; color: #a49cb8; border: none; padding: 6px; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: #b3abc9; padding: 8px 14px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: #ffffff; border-bottom-color: #ff4e88; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #43385f; border-radius: 3px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: #5b4d80; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


class Switch(QCheckBox):
    """A check box drawn as a switch; a text, if any, stands to the right of it."""
    W, H = 40, 22

    def __init__(self, text: str = "", parent=None):
        super().__init__(tr(text), parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        text = self.fontMetrics().horizontalAdvance(self.text()) + 10 if self.text() else 0
        return QSize(self.W + text, max(self.H, self.fontMetrics().height()))

    minimumSizeHint = sizeHint

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on, top = self.isChecked(), (self.height() - self.H) / 2
        if not self.isEnabled():
            p.setOpacity(0.4)
        p.setPen(QPen(QColor("#ffffff"), 1.5) if self.hasFocus() and self.focusPolicy() and self._by_key else Qt.PenStyle.NoPen)
        p.setBrush(QColor(PINK if on else "#463b66"))
        p.drawRoundedRect(QRectF(1, top + 1, self.W - 2, self.H - 2), self.H / 2 - 1, self.H / 2 - 1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffffff"))
        r = self.H / 2 - 4
        p.drawEllipse(QPointF(self.W - self.H / 2 if on else self.H / 2, top + self.H / 2), r, r)
        if self.text():
            p.setPen(QColor("#ece8f6"))
            p.drawText(self.rect().adjusted(self.W + 10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        p.end()

    _by_key = False

    def focusInEvent(self, e):
        self._by_key = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(e)


class Combo(QComboBox):
    """A combo box with a plain arrow, as wide as its place and not as its longest entry."""

    def __init__(self, *items, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for text, data in items:
            self.addItem(text, data)

    def addItem(self, text: str, data=None):
        super().addItem(tr(text), data)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(MUTED if self.isEnabled() else "#5a5073"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x, y = self.width() - 16, self.height() / 2
        p.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        p.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))
        p.end()


def button(text: str, slot: Callable = None, tip: str = "", main: bool = False) -> QPushButton:
    b = QPushButton(tr(text))
    if not main:
        b.setObjectName("SecondaryBtn")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    if tip:
        b.setToolTip(tr(tip))
    if slot:
        b.clicked.connect(lambda _checked=False: slot())
    return b


def hint_label(text: str = "", color: str = "") -> QLabel:
    lbl = QLabel(tr(text))
    lbl.setObjectName("Hint")
    lbl.setWordWrap(True)
    if color:
        lbl.setStyleSheet(f"color: {color};")
    return lbl


class Row(QWidget):
    """Name and a short explanation on the left, the controls on the right; a thin line parts it from the row above."""

    def __init__(self, card: "Card", title: str, controls, hint: str = ""):
        super().__init__(card)
        self.card = card
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 11, 0, 11)
        lay.setSpacing(24)
        self.setMinimumHeight(54)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.label = QLabel(tr(title))
        self.hint = hint_label(hint)
        if not hint:
            self.hint.hide()        # (never show it here: without a parent yet, it would pop up as a window)
        left.addStretch()
        left.addWidget(self.label)
        left.addWidget(self.hint)
        left.addStretch()
        lay.addLayout(left, 1)
        small = all(isinstance(c, (QCheckBox, QPushButton)) for c in controls)
        right = QWidget()
        if not small:
            right.setFixedWidth(CONTROL_W)
        r = QHBoxLayout(right)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(8)
        for c in controls:
            if isinstance(c, QLayout):
                r.addLayout(c)
            else:
                r.addWidget(c, 1 if c.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding else 0)
        lay.addWidget(right, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_hint(self, text: str, color: str = ""):
        self.hint.setText(tr(text))
        self.hint.setStyleSheet(f"color: {color};" if color else "")
        self.hint.setVisible(bool(text))

    def paintEvent(self, _e):
        above = self.card.rows[:self.card.rows.index(self)] if self in self.card.rows else ()
        if any(not r.isHidden() for r in above):
            p = QPainter(self)
            p.setPen(QColor(LINE))
            p.drawLine(0, 0, self.width(), 0)
            p.end()


class Card(QWidget):
    """A titled block of rows."""

    def __init__(self, title: str):
        super().__init__()
        self.rows = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        lbl = QLabel(tr(title))
        lbl.setObjectName("CardTitle")
        outer.addWidget(lbl)
        frame = QFrame()
        frame.setObjectName("Card")
        outer.addWidget(frame)
        self.body = QVBoxLayout(frame)
        self.body.setContentsMargins(18, 5, 18, 5)
        self.body.setSpacing(0)

    def _add(self, w: QWidget) -> QWidget:
        self.rows.append(w)
        self.body.addWidget(w)
        return w

    def row(self, title: str, *controls, hint: str = "") -> Row:
        return self._add(Row(self, title, controls, hint))

    def slider(self, title: str, low: int, high: int, show: Callable[[int], str], *after, hint: str = ""):
        """(slider, row); the value is written beside it. Every slider has the same length."""
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(low, high)
        s.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        value = QLabel(show(s.value()))
        value.setObjectName("Value")
        value.setFixedWidth(52 if original() else 64)
        value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        s.valueChanged.connect(lambda v: value.setText(show(v)))
        return s, self.row(title, s, value, *after, hint=hint)

    def wide(self, content) -> QWidget:
        """Something that needs the whole width."""
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 11, 0, 11)
        lay.setSpacing(8)
        lay.addLayout(content) if isinstance(content, QLayout) else lay.addWidget(content)
        return self._add(w)

    def note(self, text: str) -> QLabel:
        lbl = hint_label(text)
        lbl.setContentsMargins(0, 2, 0, 10)
        return self._add(lbl)


def page(title: str):
    """(widget for the stack, layout for its cards)."""
    outside = QWidget()
    out = QVBoxLayout(outside)
    out.setContentsMargins(0, 0, 0, 0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    out.addWidget(scroll)
    around = QWidget()
    around.setObjectName("Page")
    scroll.setWidget(around)
    h = QHBoxLayout(around)
    h.setContentsMargins(28, 22, 28, 22)
    column = QWidget()
    column.setMaximumWidth(PAGE_W)
    column.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    h.addStretch(0)
    h.addWidget(column, 1)
    h.addStretch(0)
    lay = QVBoxLayout(column)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(20)
    head = QLabel(tr(title))
    head.setObjectName("PageTitle")
    lay.addWidget(head)
    return outside, lay
