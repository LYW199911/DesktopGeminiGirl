"""Holds a screen still at one moment. Over a full-screen window the user asks about all of it or first frames a piece;
otherwise a piece is framed, and then asked about.

take() is done at once in the thread of the shortcut, before anything else happens. The picture is only in memory; its
window lies over that very screen, so that a place on the window is a place in the picture whatever the scaling."""
from __future__ import annotations

import sys
import threading
from typing import List, NamedTuple, Optional, Sequence, Tuple

import mss
from PIL import Image
from PyQt6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QImage, QKeySequence, QPainter, QPen, QShortcut
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from perception import front_window, private_view

LEAST = 12                      # px of the screen: less is a click, not a frame
GIVE_UP_MS = 180000             # nobody touches it for so long: the screen is not left covered

STYLE = """
QWidget#Picture, QWidget#Ask { background-color: #1a162b; }
QWidget#Ask { border: 1px solid #ff4e88; border-radius: 14px; }
QLabel { color: #ece8f6; font-size: 14px; background: transparent; }
QLabel#small { color: #a9a0c0; font-size: 12px; }
QLabel#guess { color: #ffc83d; font-size: 12px; }
QLineEdit { background-color: #120f1f; color: #ffffff; border: 1px solid #4a3e6b; border-radius: 9px; padding: 6px 10px; font-size: 14px; }
QLineEdit:focus { border: 1px solid #ff4e88; }
QPushButton { background-color: #2f2847; color: #ffffff; border: 1px solid #5b4f86; border-radius: 9px; padding: 6px 12px; font-size: 13px; }
QPushButton:hover { background-color: #43396a; }
QPushButton#go { background-color: #ff4e88; border: 1px solid #ff4e88; font-weight: bold; }
QPushButton#flat { background: transparent; border: none; color: #a9a0c0; padding: 2px 6px; font-size: 12px; }
QPushButton#flat:hover { color: #ffffff; }
QPushButton#open { background: transparent; border: none; color: #ff8fb3; padding: 2px 6px; font-size: 12px; text-decoration: underline; }
"""


class Shot(NamedTuple):
    """What she gets to see."""
    image: Image.Image
    corner: Tuple[int, int]     # upper left, and
    size: Tuple[int, int]       # size on the screen, in Qt's coordinates
    whole: bool = False         # nothing was framed: it is the screen
    private: bool = False       # with a private window in it that the user has let her see


class Frame:
    """One screen as it was. `shut`: with every private window blacked out; `bare`: only those with keys in them, None
    when that is the same."""

    def __init__(self, raw, box: dict, private: Sequence[list] = (), keys: Sequence = (), front: int = 0, exclusive: bool = False,
                 full: bool = False):
        self.box, self.front, self.exclusive, self.full = box, front, exclusive, full or exclusive
        self.size = (raw.width, raw.height)
        self.shut = Image.frombytes("RGB", self.size, raw.bgra, "raw", "BGRX")
        plain = self.shut.copy() if any(w.private for windows in private for w in windows) else None
        for windows in private:
            private_view.hide(self.shut, box, windows)
        if plain is not None:
            private_view.hide(plain, box, keys)
        self.bare = plain if plain is not None and plain.tobytes() != self.shut.tobytes() else None

    def dark(self) -> bool:
        """Nothing but black: some games in exclusive full screen, or a protected film."""
        small = self.shut.resize((64, 36), Image.Resampling.BOX)
        return max(high for _, high in small.getextrema()) < 6

    def hides(self, piece: Tuple[int, int, int, int]) -> bool:
        """Whether a private window that the user may show her is blacked out in this piece."""
        return self.bare is not None and self.bare.crop(piece).tobytes() != self.shut.crop(piece).tobytes()


def _mouse() -> Tuple[int, int]:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        p = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y
    p = QCursor.pos()
    return p.x(), p.y()


def _holds(m: dict, x: int, y: int) -> bool:
    return m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]


def take(blocklist: Sequence[str] = ()) -> Frame:
    """The user's screen as it is now. Raises when that, or finding the private windows, does not work."""
    before: List = []

    def look():                                 # beside the picture, not before it
        try:
            before.append(private_view.windows_on_screen(blocklist))
        except Exception as e:
            before.append(e)
    front = front_window.current()
    beside = threading.Thread(target=look, daemon=True)
    with mss.mss() as sct:
        full = front_window.full_screen_spot(front)
        x, y = full or _mouse()             # the user is at the game that fills a screen, else where the mouse is
        box = dict(next((m for m in sct.monitors[1:] if _holds(m, x, y)), sct.monitors[1]))
        beside.start()
        raw = sct.grab(box)
    beside.join()
    if isinstance(before[0], Exception):
        raise before[0]
    after = private_view.windows_on_screen(blocklist)       # one may just have come up, or moved
    keys = private_view.windows_on_screen(blocklist, only_keys=True)
    return Frame(raw, box, before if before[0] == after else [before[0], after], keys, front, front_window.exclusive_game(), bool(full))


def warm_up():
    """The first picture would be 50 ms late otherwise."""
    def work():
        try:
            with mss.mss() as sct:
                sct.monitors
        except Exception:
            pass
    threading.Thread(target=work, daemon=True).start()


class AskRow(QWidget):
    """The line to write in, on the still screen."""

    def __init__(self, parent, voice_key: str, last: bool):
        super().__init__(parent)
        self.setObjectName("Ask")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(STYLE)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(7)
        self.note = QLabel()
        self.note.setObjectName("small")
        lay.addWidget(self.note)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.line = QLineEdit()
        self.line.setPlaceholderText("想问什么？直接回车就让她自己看")
        self.line.setMaxLength(500)
        self.b_speak = QPushButton("说话")
        self.b_speak.setToolTip(f"也可以按 {voice_key}，说完再按一次")
        self.b_send = QPushButton("发送")
        self.b_send.setObjectName("go")
        row.addWidget(self.line, 1)
        row.addWidget(self.b_speak)
        row.addWidget(self.b_send)
        lay.addLayout(row)
        self.more = QWidget()
        row = QHBoxLayout(self.more)
        row.setContentsMargins(0, 0, 0, 0)
        self.b_open, self.b_whole, self.b_last = QPushButton("里面有隐私窗口，已涂掉。这次给她看"), QPushButton("不框了，问整屏"), QPushButton("看上一张标好的图")
        for b, name in ((self.b_open, "open"), (self.b_whole, "flat"), (self.b_last, "flat")):
            b.setObjectName(name)
            row.addWidget(b)
        row.addStretch()
        lay.addWidget(self.more)
        for b in (self.b_speak, self.b_send, self.b_open, self.b_whole, self.b_last):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
        self.b_last.setVisible(last)
        self.setFixedWidth(470)

    def fit(self):
        self.more.setVisible(any(not b.isHidden() for b in (self.b_open, self.b_whole, self.b_last)))
        self.layout().activate()
        self.setFixedHeight(self.layout().sizeHint().height())

    def mousePressEvent(self, e):
        e.accept()                              # (not the beginning of a frame)


class Hold(QWidget):
    """The still screen over the real one. Over something in full screen the line to ask in is there at once, and what is
    asked about is all of it unless a piece is framed; otherwise the line comes when a piece has been framed.
    Gone as soon as something is asked."""
    asked = pyqtSignal(str)
    speak = pyqtSignal()
    see_last = pyqtSignal()
    given_up = pyqtSignal(bool)                 # True: the user has gone to another program meanwhile

    def __init__(self, frame: Frame, voice_key: str = "Ctrl+F1", last: bool = False, note: str = ""):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setWindowTitle("定住画面问她")
        self.frame, self.whole = frame, frame.full
        self.screen_ = min(QGuiApplication.screens(), key=lambda s: abs(s.geometry().x() - frame.box["left"]) + abs(s.geometry().y() - frame.box["top"]))
        self.setScreen(self.screen_)
        self.setGeometry(self.screen_.geometry())
        self.framed = QRectF()                  # what the user has framed; empty: the whole screen
        self._from: Optional[QPointF] = None    # where a drag began
        self._to = QPointF()
        self.shown_private = False
        self.beside = QRect()                   # where she stands, in this window
        self._still = note
        self._picture = self._qimage()
        self.row = AskRow(self, voice_key, last and self.whole)
        self.row.setVisible(self.whole)
        self.row.line.returnPressed.connect(self._send)
        self.row.line.textEdited.connect(lambda _: self._stay())
        self.row.b_send.clicked.connect(self._send)
        self.row.b_speak.clicked.connect(self.speak.emit)
        self.row.b_open.clicked.connect(self._open_private)
        self.row.b_whole.clicked.connect(lambda: self._frame(QRectF()))
        self.row.b_last.clicked.connect(self.see_last.emit)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, lambda: self.given_up.emit(False))
        self._was_ours, self._looks, self._no_keys = False, 0, False
        self._said = ""
        self._watch = QTimer(self)
        self._watch.timeout.connect(self._look_round)
        self._end = QTimer(self)
        self._end.setSingleShot(True)
        self._end.timeout.connect(lambda: self.given_up.emit(False))
        self.screen_.geometryChanged.connect(self.setGeometry)      # (a game that has stepped aside gives the screen its own size back)
        self._frame(QRectF())

    def _qimage(self) -> QImage:
        img = self.frame.bare if self.shown_private else self.frame.shut
        return QImage(img.tobytes(), img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()

    # ---- the time it is there ----
    def open(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.row.line.setFocus()
        self._watch.start(250)
        self._stay()

    def _stay(self):
        self._end.start(GIVE_UP_MS)

    def _look_round(self):
        ours = QApplication.activeWindow() is not None
        if self._was_ours and not ours:         # the still screen must not lie over what the user has gone to
            self.given_up.emit(True)
        self._was_ours = self._was_ours or ours
        self._looks += 1
        if not ours and self._looks == 1:       # what is typed still goes elsewhere: asked for once more, not again and again
            self.raise_()
            self.activateWindow()
        elif self._no_keys == ours:
            self._no_keys = not ours
            self.status(self._said)

    def shut_down(self):
        self._watch.stop()
        self._end.stop()
        private_view.keep_out(int(self.winId()), False)
        self.hide()
        self.deleteLater()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "framed"):
            self.place_row()

    def closeEvent(self, e):                    # Alt+F4
        e.ignore()
        self.given_up.emit(False)

    # ---- what is asked about ----
    def _pixels(self) -> Tuple[int, int, int, int]:
        w, h = self.frame.size
        if self.framed.isEmpty():
            return 0, 0, w, h
        r, kx, ky = self.framed, w / self.width(), h / self.height()
        return (max(0, round(r.left() * kx)), max(0, round(r.top() * ky)), min(w, round(r.right() * kx)), min(h, round(r.bottom() * ky)))

    def shot(self) -> Shot:
        whole, piece = self.framed.isEmpty(), self._pixels()
        r = QRectF(self.rect()) if whole else self.framed
        corner = self.geometry().topLeft() + r.topLeft().toPoint()
        shut = self.frame.hides(piece)
        return Shot((self.frame.bare if self.shown_private and shut else self.frame.shut).crop(piece), (corner.x(), corner.y()),
                    (round(r.width()), round(r.height())), whole, self.shown_private and shut)

    def ready(self) -> bool:
        """Whether it is settled what the question will be about."""
        return self.whole or not self.framed.isEmpty()

    def _frame(self, r: QRectF):
        self.framed = r
        self.row.b_whole.setVisible(self.whole and not r.isEmpty())
        self.row.b_open.setVisible(not self.shown_private and self.frame.hides(self._pixels()))
        self.status("")
        self.update()

    def _open_private(self):
        self.shown_private = True
        private_view.keep_out(int(self.winId()))        # shown to her this once, not in the pictures of 陪看
        self._picture = self._qimage()
        self._frame(self.framed)

    def _send(self):
        if self.ready():
            self.asked.emit(self.row.line.text().strip())

    def status(self, message: str):
        """What the voice input has to say, or "" for what can be done here."""
        self._said = message
        self.row.note.setText(message or ("键盘还在别的程序那里，点一下这里再打字" if self._no_keys else "") or self._still or ("画面定住了，问的是整个屏幕。想看细就拖一个框，Esc 退出" if self.framed.isEmpty()
                                                         else "问的是框住的这一块。可以重新框，Esc 退出"))
        self._stay()
        self.place_row()

    def recording(self, on: bool):
        self.row.b_speak.setText("说完了" if on else "说话")

    # ---- the line beside her, not over what is framed ----
    def stands_at(self, body: QRect):
        """Where she stands on the desktop; an empty one: she is not here."""
        self.beside = body.translated(-self.geometry().topLeft()) if not body.isEmpty() else QRect()
        self.row.move(-9999, 0)
        self.place_row()

    def place_row(self):
        row = self.row
        row.fit()
        w, h, W, H = row.width(), row.height(), self.width(), self.height()
        spots = [((W - w) // 2, H - h - 90), ((W - w) // 2, 60), (24, H - h - 90), (W - w - 24, H - h - 90)]
        b, f = self.beside, self.framed
        if not self.whole:                      # next to what is framed, there where the user is looking
            x, y = max(12, min(f.center().x() - w / 2, W - w - 12)), max(12, min(f.center().y() - h / 2, H - h - 60))
            spots = [(round(x), round(f.bottom()) + 12), (round(x), round(f.top()) - h - 12), (round(f.right()) + 12, round(y)),
                     (round(f.left()) - w - 12, round(y)), (round(x), round(f.bottom()) - h - 12)]
        elif not b.isEmpty():
            y = max(12, min(b.center().y() - h // 2, H - h - 60))
            spots = [(b.left() - w - 16, y), (b.right() + 16, y)] + spots
        if self.whole and row.x() >= 0:
            spots.insert(0, (row.x(), row.y()))         # where it is, if it may stay

        def bad(spot) -> float:
            r = QRectF(*spot, w, h)
            hidden = r & self.framed if not self.framed.isEmpty() else QRectF()
            on_her = r & QRectF(b) if not b.isEmpty() else QRectF()
            out = max(0, -spot[0], spot[0] + w - W) * h + max(0, -spot[1], spot[1] + h - H) * w
            return 10 * out + max(0, hidden.width()) * max(0, hidden.height()) + max(0, on_her.width()) * max(0, on_her.height())
        x, y = min(spots, key=bad)
        row.move(max(0, min(x, W - w)), max(0, min(y, H - h)))

    # ---- framing ----
    def paintEvent(self, _event):
        p = QPainter(self)
        everything = QRectF(self.rect())
        p.drawImage(everything, self._picture)
        r = QRectF(self._from, self._to).normalized() & everything if self._from is not None else self.framed
        w, h = everything.width(), everything.height()
        if r.isEmpty():
            if not self.whole:
                self._paint_hint(p, everything)
            p.setPen(QPen(QColor("#ff4e88"), 4))
            p.drawRect(everything.adjusted(2, 2, -2, -2))
            return
        for part in ((0, 0, w, r.top()), (0, r.bottom(), w, h - r.bottom()), (0, r.top(), r.left(), r.height()),
                     (r.right(), r.top(), w - r.right(), r.height())):
            p.fillRect(QRectF(*part), QColor(10, 6, 22, 125))
        p.setPen(QPen(QColor("#ff4e88"), 2))
        p.drawRect(r)

    def _paint_hint(self, p: QPainter, everything: QRectF):
        p.fillRect(everything, QColor(10, 6, 22, 70))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setFamilies(["Microsoft YaHei UI", "PingFang SC", "sans-serif"])
        font.setPixelSize(17)
        p.setFont(font)
        text = "按住左键，框出想问的地方，Esc 取消" + (f"\n{self._still}" if self._still else "")
        size = p.boundingRect(everything, Qt.AlignmentFlag.AlignCenter, text)
        box = QRectF(everything.center().x() - size.width() / 2 - 22, everything.height() * 0.1, size.width() + 44, size.height() + 22)
        p.setPen(QPen(QColor("#ff4e88"), 1.5))
        p.setBrush(QColor(26, 22, 43, 235))
        p.drawRoundedRect(box, 14, 14)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        p.setBrush(Qt.BrushStyle.NoBrush)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.given_up.emit(False)
        elif e.button() == Qt.MouseButton.LeftButton:
            self._from = self._to = e.position()
            self._stay()

    def mouseMoveEvent(self, e):
        if self._from is not None:
            self._to = e.position()
            self.row.hide()
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._from is None:
            return
        r = QRectF(self._from, e.position()).normalized() & QRectF(self.rect())
        self._from = None
        k = self.frame.size[0] / self.width()
        if r.width() * k >= LEAST and r.height() * k >= LEAST:
            self._frame(r)
        elif self.whole:                        # a mere click: the whole screen again
            self._frame(QRectF())
        self.row.setVisible(self.ready())
        if self.ready():
            self.row.line.setFocus()
        self.update()

    def event(self, e):
        if e.type() == QEvent.Type.WindowActivate and hasattr(self, "row"):
            QTimer.singleShot(0, self.came_up)
        return super().event(e)

    def came_up(self):
        """Replaced by the caller: this window has come over all others, also over her."""
