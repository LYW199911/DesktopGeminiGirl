"""「鼠标穿透」: clicks go to whatever lies under her. Her bubble can still be clicked."""
from __future__ import annotations

from PyQt6.QtCore import Qt


def apply(widget, on: bool):
    """On the window itself, not through the widget's own flags: those would make a new window."""
    window = widget.windowHandle()
    if window is None and on:
        widget.winId()                          # (makes it)
        window = widget.windowHandle()
    if window is not None and bool(window.flags() & Qt.WindowType.WindowTransparentForInput) != on:
        window.setFlag(Qt.WindowType.WindowTransparentForInput, on)
