"""Pictures as sharp as the screen can show them.

At 125 % to 200 % scaling the screen has more pixels than Qt counts, so a picture is scaled once, from
its file to the pixels it covers there. One that is drawn turned or stretched (she breathes and sways) is
sampled again while it is drawn, which blurs it unless it is kept somewhat finer than the screen."""
import math
import threading

from PIL import Image, ImageChops
from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QImage, QImageReader, QPixmap
from PyQt6.QtWidgets import QLabel

ARGB = QImage.Format.Format_ARGB32_Premultiplied


def _pil(img: QImage) -> Image.Image:
    raw = img.constBits().asstring(img.sizeInBytes())
    return Image.frombuffer("RGBa", (img.width(), img.height()), raw, "raw", "RGBa", img.bytesPerLine(), 1)


def resized(img: QImage, w: int, h: int) -> QImage:
    """`img` at w x h pixels, smoothly and in one step, up or down."""
    img = img.convertToFormat(ARGB)
    if (img.width(), img.height()) == (w, h) or img.isNull():
        return img
    *colours, alpha = _pil(img).resize((w, h), Image.Resampling.LANCZOS).split()
    colours = [ImageChops.darker(c, alpha) for c in colours]        # overshoot: none may exceed its alpha
    return QImage(Image.merge("RGBA", (*colours, alpha)).tobytes(), w, h, w * 4, ARGB).copy()


def for_screen(img: QImage, w: float, h: float, ratio: float) -> QPixmap:
    """`img` covering w x h logical pixels on a screen with `ratio` pixels for each of them."""
    pix = QPixmap.fromImage(resized(img, max(1, round(w * ratio)), max(1, round(h * ratio))))
    pix.setDevicePixelRatio(ratio)
    return pix


class Job:
    """One calculation at a time in a thread, so that she keeps moving meanwhile. No QPixmap in there."""

    def __init__(self):
        self._thread = self._out = None

    def run(self, fn):
        """The result of the calculation once it is there, else None. Starts `fn` if none is under way."""
        out = self._out
        if out is not None:
            self._thread = self._out = None
        elif self._thread is None:
            def work():
                try:
                    self._out = fn()
                except Exception as e:       # she stays as she is drawn now (and this is not tried again)
                    print(f"[HiDPI] rebuilding pictures failed: {e}")
            self._thread = threading.Thread(target=work, name="hidpi")
            self._thread.start()
        return out

    def wait(self):
        if self._thread is not None:
            self._thread.join()


def read_sheet(path: str, columns: int, rows: int, count: int):
    """((width, height) of a cell, [(picture, where it is in the cell)]) of an animation sheet. Any thread may do this."""
    sheet = QImageReader(path).read()
    if sheet.depth() != 32:
        sheet = sheet.convertToFormat(ARGB)
    w, h = sheet.width() // columns, sheet.height() // rows
    out = []
    for i in range(count if w and h else 0):
        cell = sheet.copy(i % columns * w, i // columns * h, w, h)
        x0, y0, x1, y1 = _pil(cell).getchannel(3).getbbox() or (0, 0, 1, 1)
        x, y = max(0, x0 - 1), max(0, y0 - 1)                   # a clear edge fades out smoothly
        box = (x, y, min(w, x1 + 1) - x, min(h, y1 + 1) - y)
        out.append((cell.copy(*box).convertToFormat(ARGB), QRectF(*box)))
    return (w, h), out


class FramePack:
    """The frames of an animation sheet: without the empty space around her, at about the size shown."""
    FINER = 1.25                 # pixels kept for each pixel on the screen, across
    SLACK = 0.08                 # a size this close is left as it is

    def __init__(self, path: str, columns: int, rows: int, count: int, read=None):
        """read: what read_sheet() gave, if that has been done already."""
        self._sheet = (path, columns, rows, count)
        self._job = Job()
        self.scale = 1.0         # pixels kept for each pixel in the file, across
        self.cell, frames = read or read_sheet(*self._sheet)
        self._show(1.0, frames)
        whole = self.cell[0] * self.cell[1] * columns * rows * 4
        self._most = math.sqrt(whole / max(1, self.bytes()))     # never more memory than the whole sheet

    def __len__(self):
        return len(self._frames)

    def bytes(self) -> int:
        return sum(p.width() * p.height() * 4 for p, _ in self._frames)

    def _show(self, scale, frames):
        self.scale, self._frames = scale, [(QPixmap.fromImage(img), box) for img, box in frames]

    def fit(self, scale: float):
        """She is shown at `scale` screen pixels per pixel in the file. Another size is made in the
        background; the frames there are stay in use until it is ready."""
        want = min(scale * self.FINER, self._most)
        if 0.7 < want < 1.05:
            want = 1.0           # as in the file: scaling would only cost sharpness
        if abs(want / self.scale - 1.0) < self.SLACK or not self._frames:
            return
        frames = [(p.toImage(), box) for p, box in self._frames] if self.scale == 1.0 else None

        def make():
            return want, [(resized(img, max(1, round(img.width() * want)), max(1, round(img.height() * want))), box)
                          for img, box in frames or read_sheet(*self._sheet)[1]]
        done = self._job.run(make)
        if done:
            self._show(*done)

    def paint(self, painter, index: int, cell: QRectF):
        """cell: where the whole cell of the sheet goes."""
        pix, box = self._frames[index % len(self._frames)]
        kx, ky = cell.width() / self.cell[0], cell.height() / self.cell[1]
        painter.drawPixmap(QRectF(cell.x() + box.x() * kx, cell.y() + box.y() * ky, box.width() * kx, box.height() * ky),
                           pix, QRectF(pix.rect()))


class PictureLabel(QLabel):
    """A label with a picture in a dialog, sharp on whichever screen the dialog is."""

    _path = None

    def set_picture(self, path: str, w: int, h: int, later: bool = False):
        """The picture in the file, as large as it goes into w x h. later: read when the label is seen."""
        self._path, self._room = path, (w, h)
        if later and not self.isVisible():
            self.clear()
        else:
            self._rebuild()

    def _rebuild(self):
        source = QImage(self._path)
        size = source.size().scaled(*self._room, Qt.AspectRatioMode.KeepAspectRatio)
        self.setPixmap(for_screen(source, size.width(), size.height(), self.devicePixelRatioF() or 1.0))

    def showEvent(self, event):
        if self._path and self.pixmap().isNull():
            self._rebuild()
        super().showEvent(event)

    def paintEvent(self, event):
        if not self.pixmap().isNull() and abs(self.pixmap().devicePixelRatio() - self.devicePixelRatioF()) > 0.01:
            self._rebuild()
        super().paintEvent(event)
