"""「鼠标穿透」: clicks go to whatever lies under her. Her bubble can still be clicked.
And on macOS, Beside: clicks beside her go there too, though her window is larger than she is."""
from __future__ import annotations

import sys
import time

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QCursor, QGuiApplication

LOOK = 0.1              # s; a picture of her is used this long to tell what is her and what is beside her
NEAR = 4                # px beside her that still count, as do gaps between strands of hair
SEEN = 24               # alpha from which on something is seen


def apply(widget, on: bool):
    """On the window itself, not through the widget's own flags: those would make a new window."""
    window = widget.windowHandle()
    if window is None and on:
        widget.winId()                          # (makes it)
        window = widget.windowHandle()
    if window is not None and bool(window.flags() & Qt.WindowType.WindowTransparentForInput) != on:
        window.setFlag(Qt.WindowType.WindowTransparentForInput, on)


class Beside:
    """macOS lets clicks through where a window is transparent only as long as nobody has set ignoresMouseEvents (Qt does,
    once 「鼠标穿透」 was used), and not on every Mac even then: all of her window took them. So it is set here, at each
    step of hers, by what is under the mouse. picture: draws her as she is now, a QPixmap as large as her window."""

    def __init__(self, widget, picture):
        self._widget, self._picture = widget, picture
        self._image, self._at = None, -1.0
        self._mac = sys.platform == "darwin"

    def tick(self):
        w = self._widget
        if not self._mac or not w.isVisible():
            return
        window = w.windowHandle()
        if window is None or window.flags() & Qt.WindowType.WindowTransparentForInput:
            return                              # (the user has chosen that)
        if QGuiApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return                              # held or dragged: she needs the end of it, too
        native = _native(w)
        if native is None:
            return
        through = not self.on_her(QCursor.pos() - w.pos())
        if bool(native.ignoresMouseEvents()) != through:
            native.setIgnoresMouseEvents_(through)

    def on_her(self, pos: QPoint) -> bool:
        """pos: in her window."""
        if not self._widget.rect().contains(pos):
            self._image = None
            return False
        now = time.perf_counter()
        if self._image is None or now - self._at > LOOK:
            self._image, self._at = self._picture().toImage(), now
        img = self._image
        k = img.devicePixelRatio()
        for dx, dy in ((0, 0), (-NEAR, 0), (NEAR, 0), (0, -NEAR), (0, NEAR)):
            x, y = int((pos.x() + dx) * k), int((pos.y() + dy) * k)
            if img.valid(x, y) and img.pixelColor(x, y).alpha() >= SEEN:
                return True
        return False


def _native(widget):
    """Her NSWindow, or None."""
    try:
        import objc
        return objc.objc_object(c_void_p=int(widget.winId())).window()
    except Exception:
        return None
