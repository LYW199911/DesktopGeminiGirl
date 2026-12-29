"""The picture she has marked or changed, in a small window of its own: what she said, copying and saving, and asking on about it."""
from __future__ import annotations

import math
import time
from typing import Callable, List, Optional, Sequence, Tuple

from PIL import Image
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPolygonF, QShortcut)
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from brain.picture_talk import Mark
from ui.hidpi import for_screen, resized
from ui.settings_kit import tint_title_bar
from ui.snip import STYLE

PINK, GUESS, EDGE = QColor("#ff4e88"), QColor("#ffc83d"), QColor(20, 12, 32, 215)
FONTS = ["Microsoft YaHei UI", "PingFang SC", "Segoe UI", "sans-serif"]
WIDE = 380                      # the line to write in needs this much, however small the picture
MOST = 0.7                      # of the screen's width or height, for the picture
CLOSE = 0.2                     # of the longer side of a whole screen: this much is shown when the marks are close together
DONE, BEFORE = "改好了喵。想和原来的比一比，点右下角的「看原图」。", "这是原图。现在接着问，问的就是它；点右下角的「看改好的」换回去。"
EXPORT = 1000                   # px: a smaller picture is saved larger, or the marks would cover it



def to_qimage(img: Image.Image) -> QImage:
    img = img.convert("RGB")
    return QImage(img.tobytes(), img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()


# ---------------------------------------------------------------- the marks
def _arrow(a: QPointF, b: QPointF, head: float) -> QPolygonF:
    turn = math.atan2(b.y() - a.y(), b.x() - a.x())
    return QPolygonF([b] + [QPointF(b.x() - head * math.cos(turn + d), b.y() - head * math.sin(turn + d)) for d in (0.45, -0.45)])


def _pin(at: QPointF, s: float) -> QPainterPath:
    """A drop with its tip on the spot."""
    p = QPainterPath(at)
    p.cubicTo(at + QPointF(-s * 0.35, -s * 0.7), at + QPointF(-s * 0.75, -s), at + QPointF(-s * 0.75, -s * 1.45))
    p.arcTo(QRectF(at.x() - s * 0.75, at.y() - s * 2.2, s * 1.5, s * 1.5), 180, -180)
    p.cubicTo(at + QPointF(s * 0.75, -s), at + QPointF(s * 0.35, -s * 0.7), at)
    return p


def draw_marks(p: QPainter, area: QRectF, marks: Sequence[Mark]):
    """The marks on the picture that fills `area`. What is a guess is yellow, dashed, and says so."""
    if not marks:
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setClipRect(area)
    w, h = area.width(), area.height()
    line = max(2.0, min(5.0, min(w, h) * 0.008))
    unit = max(9.0, min(22.0, min(w, h) * 0.03))
    font = QFont()
    font.setFamilies(FONTS)
    font.setPixelSize(round(max(12.0, min(24.0, min(w, h) * 0.036))))
    font.setBold(True)
    p.setFont(font)
    metrics = QFontMetricsF(font)

    def spot(x, y):
        return QPointF(area.x() + x * w, area.y() + y * h)
    bodies: List[QRectF] = []
    for m in marks:
        color = GUESS if m.guess else PINK
        if m.kind == "circle":
            r = m.at[2] * w
            c = spot(*m.at[:2])
            body, path = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), QPainterPath()
            path.addEllipse(body)
        elif m.kind == "box":
            a, b = spot(*m.at[:2]), spot(*m.at[2:])
            body, path = QRectF(a, b), QPainterPath()
            path.addRoundedRect(body, line, line)
        elif m.kind == "pin":
            path = _pin(spot(*m.at), unit)
            body = path.boundingRect()
        else:
            a, b = spot(*m.at[:2]), spot(*m.at[2:])
            path = QPainterPath(a)
            path.lineTo(b)
            body = QRectF(b.x() - unit, b.y() - unit, 2 * unit, 2 * unit)
        for pen in (QPen(EDGE, line * 2.1), QPen(color, line)):
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            if m.guess and pen.color() == color and m.kind != "pin":
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                pen.setDashPattern([3.2, 1.8])
            if m.kind == "arrow":
                head = QPainterPath()
                head.addPolygon(_arrow(a, b, unit * 1.5))
                head.closeSubpath()
                p.strokePath(path, pen)
                p.setPen(QPen(pen.color(), line if pen.color() == color else line * 2.1))
                p.setBrush(color)
                p.drawPath(head)
            else:
                p.setPen(pen)
                p.setBrush(color if m.kind == "pin" else Qt.BrushStyle.NoBrush)
                p.drawPath(path)
        if m.kind == "pin":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(spot(*m.at) + QPointF(0, -unit * 1.45), unit * 0.3, unit * 0.3)
        bodies.append(body)

    taken: List[QRectF] = []
    for m, body in zip(marks, bodies):
        text = m.label
        if m.guess:                             # one that says so is enough
            text = (text if "猜" in text else f"猜：{text}") if text else "" if any(o.guess and o.label for o in marks) else "我猜"
        if not text:
            continue
        tw, th = metrics.horizontalAdvance(text) + metrics.height() * 0.8, metrics.height() * 1.25
        gap, mid = line * 1.6, body.center()
        places = [QRectF(x, y, tw, th) for x, y in ((mid.x() - tw / 2, body.top() - gap - th), (mid.x() - tw / 2, body.bottom() + gap),
                                                    (body.right() + gap, mid.y() - th / 2), (body.left() - gap - tw, mid.y() - th / 2))]
        for q in places:                        # inside the picture, wherever the mark is
            q.moveLeft(max(area.left() + 2, min(q.left(), area.right() - tw - 2)))
            q.moveTop(max(area.top() + 2, min(q.top(), area.bottom() - th - 2)))

        def covers(q: QRectF) -> float:
            def common(o):
                i = q & o
                return max(0.0, i.width()) * max(0.0, i.height())
            return 3 * sum(map(common, taken)) + sum(map(common, bodies))
        box = min(places, key=covers)
        taken.append(box)
        p.setPen(QPen(GUESS if m.guess else PINK, 1.2))
        p.setBrush(QColor(26, 18, 40, 232))
        p.drawRoundedRect(box, th * 0.35, th * 0.35)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    p.restore()


Part = Tuple[int, int, int, int]


def around(marks: Sequence[Mark], size: Tuple[int, int]) -> Optional[Part]:
    """The part of a large picture with the marks in it, in pixels; None when they are all over it."""
    W, H = size
    xs, ys = [], []
    for m in marks:
        r = m.at[2] * W if m.kind == "circle" else 0
        for x, y in (m.at[i:i + 2] for i in ((0,) if m.kind in ("circle", "pin") else (0, 2))):
            xs += [x * W - r, x * W + r]
            ys += [y * H - r, y * H + r]
    if not xs:
        return None
    least = max(W, H) * CLOSE
    w, h = (max(least, 1.6 * (max(v) - min(v))) for v in (xs, ys))
    if w > W * 0.6 or h > H * 0.6:
        return None
    x, y = (min(max(0, (min(v) + max(v) - s) / 2), S - s) for v, s, S in ((xs, w, W), (ys, h, H)))
    return round(x), round(y), round(x + w), round(y + h)


def in_part(mark: Mark, part: Part, size: Tuple[int, int]) -> Mark:
    """The same mark for that part alone."""
    (x1, y1, x2, y2), (W, H) = part, size
    at = [((v * W - x1) / (x2 - x1)) if i % 2 == 0 else ((v * H - y1) / (y2 - y1)) for i, v in enumerate(mark.at)]
    if mark.kind == "circle":
        at[2] = mark.at[2] * W / (x2 - x1)
    return mark._replace(at=tuple(at))


def with_marks(img: Image.Image, marks: Sequence[Mark]) -> QImage:
    """The picture with its marks, for the clipboard or a file."""
    k = max(1.0, min(4.0, EXPORT / max(img.size))) if marks else 1.0
    out = resized(to_qimage(img), round(img.width * k), round(img.height * k)).convertToFormat(QImage.Format.Format_RGB32)
    p = QPainter(out)
    draw_marks(p, QRectF(0, 0, out.width(), out.height()), marks)
    p.end()
    return out


# ---------------------------------------------------------------- the window
class _View(QWidget):
    """The picture as large as the window allows, its marks, and a light passing over it while she is looking."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(160, 90)
        self.image, self.marks, self.looking = QImage(), (), False
        self.wanted = QSize(300, 200)
        self._pix, self._for = None, None

    def sizeHint(self):
        return self.wanted

    def show_image(self, image: QImage):
        self.image, self._pix = image, None
        self.update()

    def area(self) -> QRectF:
        w, h = max(1, self.image.width()), max(1, self.image.height())
        k = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * k) / 2, (self.height() - h * k) / 2, w * k, h * k)

    def paintEvent(self, _event):
        p = QPainter(self)
        area, ratio = self.area(), self.devicePixelRatioF()
        if self._pix is None or self._for != (area.size(), ratio):
            self._pix, self._for = for_screen(self.image, area.width(), area.height(), ratio), (area.size(), ratio)
        p.drawPixmap(area.topLeft(), self._pix)
        draw_marks(p, area, self.marks)
        if self.looking:
            p.fillRect(area, QColor(20, 12, 36, 70))
            x = area.left() + (time.monotonic() / 1.6 % 1.0) * area.width() * 1.4 - area.width() * 0.2
            light = QLinearGradient(x - area.width() * 0.16, 0, x + area.width() * 0.16, 0)
            for at, alpha in ((0, 0), (0.5, 120), (1, 0)):
                light.setColorAt(at, QColor(255, 122, 166, alpha))
            p.fillRect(area, light)


class PictureWindow(QWidget):
    asked = pyqtSignal(str)
    speak = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, talk, name: str = "哈Gemi", voice_key: str = "Ctrl+F1", still_looking: Callable[[], bool] = lambda: True):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setObjectName("Picture")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)       # (else gone with the change to another program)
        self.setWindowTitle(f"{name}看过的图")
        self.setStyleSheet(STYLE)
        self.name, self.talk, self._still = name, talk, still_looking
        self.part: Optional[Part] = None        # what is shown of the picture, None: all of it
        self.image: Image.Image = talk.image
        self._since, self._question, self._doing = 0.0, "", ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(8)
        self.view = _View()
        lay.addWidget(self.view, 1)

        self.words = QLabel()
        self.words.setTextFormat(Qt.TextFormat.PlainText)      # (what she says may quote the picture)
        self.words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.note = QLabel()
        self.note.setObjectName("small")
        for label in (self.words, self.note):
            label.setWordWrap(True)
            label.hide()
            lay.addWidget(label)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.line = QLineEdit()
        self.line.setPlaceholderText("接着问这张图…")
        self.line.setMaxLength(500)
        self.line.returnPressed.connect(self._send)
        self.b_speak = QPushButton("说话")
        self.b_speak.setToolTip(f"也可以按 {voice_key}，说完再按一次")
        self.b_speak.clicked.connect(self.speak.emit)
        self.b_send = QPushButton("发送")
        self.b_send.setObjectName("go")
        self.b_send.clicked.connect(self._send)
        for b in (self.b_speak, self.b_send):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(self.line, 1)
        row.addWidget(self.b_speak)
        row.addWidget(self.b_send)
        lay.addLayout(row)

        self.tools = QWidget()
        row = QHBoxLayout(self.tools)
        row.setContentsMargins(0, 0, 0, 0)
        self.b_copy, self.b_save = QPushButton("复制图片"), QPushButton("另存为…")
        for b, what in ((self.b_copy, self.copy), (self.b_save, self.save)):
            b.setObjectName("flat")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(what)
            row.addWidget(b)
        row.addStretch()
        self.b_part, self.b_other = QPushButton(), QPushButton()
        for b, what in ((self.b_part, lambda: self._show(not self.part)), (self.b_other, self._other)):
            b.setObjectName("flat")
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(what)
            row.addWidget(b)
        lay.addWidget(self.tools)

        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.close)
        self._clock = QTimer(self)
        self._clock.setInterval(50)
        self._clock.timeout.connect(self._tick)
        self._show(True)
        self._place(talk.shot)
        if talk.turns:
            last = talk.turns[-1]
            if last.edit and talk.on_edited:
                self.edited()
            else:
                self.answer("上次没改成。还想改的话，再说一次就行。" if last.edit else last.said, talk.marks)

    def _show(self, close: bool):
        """The marks from close by, if they are only in a small part of a whole screen, or all of it."""
        image, marks = self.talk.image, self.talk.marks
        part = around(marks, image.size) if self.talk.shot.whole else None
        self.b_part.setVisible(part is not None)
        self.part = part if close else None
        self.b_part.setText("看整张" if self.part else "放大标记的地方")
        self.image = image.crop(self.part) if self.part else image
        self.view.marks = tuple(in_part(m, self.part, image.size) for m in marks) if self.part else marks
        self.view.show_image(to_qimage(self.image))
        self.b_other.setVisible(self.talk.edited is not None)
        self.b_other.setText("看原图" if self.talk.on_edited else "看改好的")

    def _other(self):
        """The picture as it was, or as she has changed it. The next question is about the one that is shown."""
        self.talk.on_edited = not self.talk.on_edited
        self._show(True)
        if not self.view.looking:
            words = self.words.text()
            self._say((DONE if self.talk.on_edited else BEFORE) if words in (DONE, BEFORE) else words, *self._guessed())

    def edited(self):
        """She has changed the picture."""
        self._rest()
        self._show(False)
        self.line.setPlaceholderText("还要怎么改，或者接着问…")
        self._say(DONE)

    def _place(self, shot):
        """The picture where it was framed and as large as it was there, if that can be read and does not fill the screen."""
        screen = QGuiApplication.screenAt(QRectF(*shot.corner, *shot.size).center().toPoint()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        w, h = shot.size
        least = min(3.0, WIDE / w)
        if self.part:
            w, h = w * self.image.width / self.talk.image.width, h * self.image.height / self.talk.image.height
            least = 2.0
        k = min(max(1.0, least), g.width() * MOST / w, g.height() * MOST / h)
        self.view.wanted = QSize(max(WIDE, round(w * k)), max(90, round(h * k)))
        self.setScreen(screen)
        self.resize(self.sizeHint())            # (adjustSize() stops at two thirds of the screen)
        x, y = shot.corner[0] + (shot.size[0] - self.width()) // 2, shot.corner[1] - 40
        self.move(max(g.left() + 4, min(x, g.right() - self.width() - 12)), max(g.top() + 36, min(y, g.bottom() - self.height() - 60)))

    def open(self, in_front: bool = True):
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, not in_front)
        self.show()
        tint_title_bar(self, "#1a162b")
        self.raise_()
        if in_front:
            self.activateWindow()
            self.line.setFocus()

    # ---- asking ----
    def _send(self):
        self.asked.emit(self.line.text().strip())

    def _say(self, words: str, note: str = "", guess: bool = False):
        tall = self.view.height() if self.isVisible() else self.view.wanted.height()
        for label, text in ((self.words, words), (self.note, note)):
            label.setText(text)
            label.setVisible(bool(text))
        self.note.setObjectName("guess" if guess else "small")
        self.note.setStyleSheet(STYLE)          # (the other name takes effect)
        self._make_room(tall)

    def _make_room(self, tall: int):
        """Higher when there is more to read, so that the picture keeps its size."""
        lay = self.layout()
        lay.invalidate()
        need = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        g = (self.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        self.resize(self.width(), min(need - self.view.wanted.height() + tall, g.height() - 60))
        low = self.frameGeometry().bottom() - g.bottom()
        if low > 0:
            self.move(self.x(), max(g.top(), self.y() - low))

    def looking(self, question: str, doing: str = "看图"):
        """She has the question and is looking, or changing the picture."""
        if doing == "看图":                     # (else the user may already be writing something new)
            self.line.clear()
        self._doing = doing
        self.line.setPlaceholderText("还想补充什么？")
        self.view.looking = True
        self._since = time.monotonic()
        self._question = question
        self._tick()
        self._clock.start()

    def _tick(self):
        if not self._still():
            self.stopped("这次没回答完。还想问的话，再发一次就行。")
            return
        self.view.update()
        said = f"{self.name}正在{self._doing}… {int(time.monotonic() - self._since)} 秒"
        said = f"{said}\n你问：{self._question}" if self._question else said
        if self.words.text() != said:
            higher = not self.words.isVisible()
            self.words.setText(said)
            if higher:
                self._say(said)

    def _rest(self):
        self._clock.stop()
        self.view.looking = False
        self.view.update()

    def stopped(self, why: str):
        """No answer; the question is there again to be sent."""
        self._rest()
        if not self.line.text():
            self.line.setText(self._question)
        self._say(why)

    def answer(self, words: str, marks: Sequence[Mark]):
        self._rest()
        if marks:                               # an answer without any leaves the last ones to look at
            self._show(bool(self.part))
        self.line.setPlaceholderText("接着问这张图…")
        self._say(words or "看图上的标记喵~", *self._guessed())

    def _guessed(self) -> Tuple[str, bool]:
        guess = any(m.guess for m in self.view.marks)
        return "黄色虚线是猜的，不一定准。" if guess else "", guess

    def status(self, message: str):
        """What the voice input has to say."""
        if not self.view.looking:
            self._say(message)

    def recording(self, on: bool):
        self.b_speak.setText("说完了" if on else "说话")

    # ---- the picture with the marks ----
    def copy(self):
        QGuiApplication.clipboard().setImage(with_marks(self.image, self.view.marks))
        self.b_copy.setText("已复制")
        QTimer.singleShot(1500, lambda: self.b_copy.setText("复制图片"))

    def save(self):
        from PyQt6.QtCore import QStandardPaths
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        name = time.strftime(f"{folder}/{self.name}{'改的图' if self.talk.on_edited else '的标注'} %Y-%m-%d %H%M%S.png")
        path, _ = QFileDialog.getSaveFileName(self, "另存为", name, "PNG 图片 (*.png);;JPEG 图片 (*.jpg)")
        if path and not with_marks(self.image, self.view.marks).save(path):
            self._say(self.words.text(), "没存上，换个文件夹试试。")

    def closeEvent(self, e):
        self._clock.stop()
        e.accept()
        self.closed.emit()
