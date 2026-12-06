import math
import sys
import time
from typing import Optional, Tuple

from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QGuiApplication, QPainterPath
from PyQt6.QtWidgets import QWidget

from ui.macos_window import apply_macos_always_on_top


class ScreenPointerOverlay(QWidget):
    """
    Click-through transparent full-screen overlay for pointing at screen coordinates
    or highlighting regions with an animated pulsing ring, arrow, and callout badge.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._mode: Optional[str] = None  # "point" or "rect"
        self._target_point: Tuple[int, int] = (0, 0)
        self._target_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)
        self._label: str = ""
        self._start_time: float = 0.0

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self.update)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.clear)

    def _fit_virtual_desktop(self):
        screen = QGuiApplication.primaryScreen()
        if screen:
            geom = screen.virtualGeometry()
            self.setGeometry(geom)

    def point_at(self, x: int, y: int, label: str = "", duration_ms: int = 4500):
        self._fit_virtual_desktop()
        self._mode = "point"
        self._target_point = (int(x), int(y))
        self._label = (label or "").strip()
        self._start_time = time.perf_counter()
        if sys.platform == "darwin":
            apply_macos_always_on_top(self)
        self.show()
        if sys.platform != "darwin":
            self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self._hide_timer.start(max(1000, int(duration_ms)))
        self.update()

    def highlight_rect(self, left: int, top: int, width: int, height: int, label: str = "", duration_ms: int = 4500):
        self._fit_virtual_desktop()
        self._mode = "rect"
        self._target_rect = (int(left), int(top), max(12, int(width)), max(12, int(height)))
        self._label = (label or "").strip()
        self._start_time = time.perf_counter()
        if sys.platform == "darwin":
            apply_macos_always_on_top(self)
        self.show()
        if sys.platform != "darwin":
            self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self._hide_timer.start(max(1000, int(duration_ms)))
        self.update()

    def clear(self):
        self._mode = None
        self._anim_timer.stop()
        self._hide_timer.stop()
        self.hide()

    def showEvent(self, event):
        super().showEvent(event)
        apply_macos_always_on_top(self)
        if sys.platform != "darwin":
            self.raise_()

    def paintEvent(self, event):
        if not self._mode:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        elapsed = time.perf_counter() - self._start_time
        pulse = (math.sin(elapsed * 6.0) + 1.0) * 0.5  # 0..1

        ox = self.geometry().x()
        oy = self.geometry().y()

        if self._mode == "point":
            px = self._target_point[0] - ox
            py = self._target_point[1] - oy

            # Outer expanding pulse ring
            outer_r = 22.0 + pulse * 18.0
            outer_alpha = int(200 * (1.0 - pulse * 0.65))
            painter.setPen(QPen(QColor(255, 78, 136, outer_alpha), 3.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(px, py), outer_r, outer_r)

            # Inner solid ring + center dot
            painter.setPen(QPen(QColor(255, 215, 102, 235), 2.5))
            painter.setBrush(QColor(255, 78, 136, 55))
            painter.drawEllipse(QPointF(px, py), 14.0, 14.0)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 78, 136, 240))
            painter.drawEllipse(QPointF(px, py), 4.5, 4.5)

            # Bouncing pointer arrow from top-left toward (px, py)
            bounce = math.sin(elapsed * 7.5) * 5.0
            ax = px - 38.0 - bounce
            ay = py - 38.0 - bounce
            painter.setPen(QPen(QColor(255, 255, 255, 240), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(ax, ay), QPointF(px - 16.0, py - 16.0))

            if self._label:
                self._draw_label_badge(painter, px + 24, py - 32, self._label)

        elif self._mode == "rect":
            rx = self._target_rect[0] - ox
            ry = self._target_rect[1] - oy
            rw = self._target_rect[2]
            rh = self._target_rect[3]
            rect_f = QRectF(rx, ry, rw, rh)

            # Soft glowing border
            glow_pen = QPen(QColor(255, 78, 136, int(140 + 100 * pulse)), 3.0)
            painter.setPen(glow_pen)
            painter.setBrush(QColor(255, 78, 136, 24))
            painter.drawRoundedRect(rect_f, 8.0, 8.0)

            if self._label:
                self._draw_label_badge(painter, rx, max(12, ry - 34), self._label)

    def _draw_label_badge(self, painter: QPainter, x: float, y: float, text: str):
        font = QFont("Microsoft YaHei", 10)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text) + 20
        th = fm.height() + 12

        # Clamp inside overlay
        x = max(10.0, min(self.width() - tw - 10.0, x))
        y = max(10.0, min(self.height() - th - 10.0, y))

        badge_rect = QRectF(x, y, tw, th)
        path = QPainterPath()
        path.addRoundedRect(badge_rect, 8.0, 8.0)
        painter.fillPath(path, QBrush(QColor(26, 22, 43, 232)))
        painter.setPen(QPen(QColor(255, 122, 166, 235), 1.5))
        painter.drawPath(path)

        painter.setPen(QColor(255, 255, 255))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, text)
