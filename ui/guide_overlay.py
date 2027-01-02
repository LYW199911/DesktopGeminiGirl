"""Click-through transparent screen guidance overlay inspired by Skye's 144Hz overlay.

Supports glowing highlight boxes, curved arrows, numbered callouts, and fading cursor trails.
Never steals window focus (`WS_EX_TRANSPARENT | WS_EX_NOACTIVATE` on Windows) and stops its
render timer automatically when nothing is on screen.
"""
from __future__ import annotations

import math
import sys
import time
from typing import Dict, List, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QApplication, QWidget

IS_WIN = sys.platform == "win32"

TONES: Dict[str, Tuple[QColor, QColor]] = {
    "accent": (QColor(255, 92, 168), QColor(155, 123, 255)),
    "mint": (QColor(92, 230, 176), QColor(72, 198, 239)),
    "amber": (QColor(255, 184, 77), QColor(255, 118, 118)),
}


class GuideOverlay(QWidget):
    """Full-screen transparent click-through overlay for visual guidance & cursor trails."""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._items: List[dict] = []
        self._trail: List[Tuple[float, float, float]] = []
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._fit_virtual_desktop()

    def _fit_virtual_desktop(self):
        app = QApplication.instance()
        if app and app.primaryScreen():
            geo = app.primaryScreen().virtualGeometry()
            self.setGeometry(geo)
        else:
            self.setGeometry(0, 0, 1920, 1080)

    def showEvent(self, event):
        super().showEvent(event)
        if IS_WIN:
            try:
                import ctypes
                hwnd = int(self.winId())
                user32 = ctypes.windll.user32
                gwl_ex = -20
                style = user32.GetWindowLongW(hwnd, gwl_ex)
                user32.SetWindowLongW(hwnd, gwl_ex, style | 0x20 | 0x80000 | 0x08000000)
            except Exception:
                pass

    def _ensure_active(self):
        self._fit_virtual_desktop()
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._timer.start()

    def _to_local(self, x: float, y: float) -> QPointF:
        g = self.geometry()
        return QPointF(x - g.x(), y - g.y())

    def highlight_box(
        self,
        rect: Tuple[float, float, float, float],
        label: str = "",
        tone: str = "accent",
        duration_ms: int = 4000,
    ):
        x, y, w, h = rect
        now = time.monotonic()
        self._items.append({
            "kind": "box",
            "rect": (float(x), float(y), float(w), float(h)),
            "label": label,
            "tone": tone,
            "start": now,
            "end": now + max(0.2, duration_ms / 1000.0),
        })
        self._ensure_active()

    def arrow(
        self,
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        label: str = "",
        tone: str = "accent",
        duration_ms: int = 4000,
    ):
        now = time.monotonic()
        self._items.append({
            "kind": "arrow",
            "p1": (float(p1[0]), float(p1[1])),
            "p2": (float(p2[0]), float(p2[1])),
            "label": label,
            "tone": tone,
            "start": now,
            "end": now + max(0.2, duration_ms / 1000.0),
        })
        self._ensure_active()

    def callout(
        self,
        pt: Tuple[float, float],
        number: int,
        text: str = "",
        tone: str = "accent",
        duration_ms: int = 4000,
    ):
        now = time.monotonic()
        self._items.append({
            "kind": "callout",
            "pt": (float(pt[0]), float(pt[1])),
            "number": int(number),
            "text": text,
            "tone": tone,
            "start": now,
            "end": now + max(0.2, duration_ms / 1000.0),
        })
        self._ensure_active()

    def push_trail(self, x: float, y: float):
        now = time.monotonic()
        self._trail.append((float(x), float(y), now))
        if len(self._trail) > 32:
            self._trail = self._trail[-32:]
        self._ensure_active()

    def clear(self):
        self._items.clear()
        self._trail.clear()
        self._timer.stop()
        self.update()
        if self.isVisible():
            self.hide()

    def _tick(self):
        now = time.monotonic()
        self._items = [it for it in self._items if it["end"] > now]
        self._trail = [(x, y, ts) for (x, y, ts) in self._trail if now - ts < 0.45]
        if not self._items and not self._trail:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, event):
        if not self._items and not self._trail:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()

        # 1. Cursor starlight trail
        if len(self._trail) >= 2:
            for i in range(1, len(self._trail)):
                x0, y0, _ = self._trail[i - 1]
                x1, y1, ts = self._trail[i]
                age = max(0.0, min(1.0, 1.0 - (now - ts) / 0.45))
                c = QColor(255, 110, 185, int(210 * age))
                w = 2.0 + 4.5 * (i / len(self._trail)) * age
                p.setPen(QPen(c, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(self._to_local(x0, y0), self._to_local(x1, y1))
            hx, hy, hts = self._trail[-1]
            hage = max(0.0, 1.0 - (now - hts) / 0.45)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 220, 245, int(220 * hage)))
            p.drawEllipse(self._to_local(hx, hy), 6.0, 6.0)

        # 2. Annotations
        for it in self._items:
            c1, c2 = TONES.get(it.get("tone", "accent"), TONES["accent"])
            rem = max(0.0, it["end"] - now)
            fade = min(1.0, (now - it["start"]) / 0.15, rem / 0.25)
            pulse = 0.5 + 0.5 * math.sin((now - it["start"]) * 5.0)
            kind = it["kind"]

            if kind == "box":
                rx, ry, rw, rh = it["rect"]
                tl = self._to_local(rx, ry)
                rect = QRectF(tl.x(), tl.y(), rw, rh)
                glow = QColor(c1)
                glow.setAlpha(int((45 + 45 * pulse) * fade))
                p.setPen(QPen(glow, 8.0))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(rect, 10.0, 10.0)

                edge = QColor(c1)
                edge.setAlpha(int(235 * fade))
                p.setPen(QPen(edge, 2.5))
                p.drawRoundedRect(rect, 10.0, 10.0)

                if it["label"]:
                    self._draw_pill(p, QPointF(rect.left(), rect.top() - 10), it["label"], c1, fade)

            elif kind == "arrow":
                p1 = self._to_local(*it["p1"])
                p2 = self._to_local(*it["p2"])
                mid = QPointF((p1.x() + p2.x()) / 2, min(p1.y(), p2.y()) - 42)
                path = QPainterPath(p1)
                path.quadTo(mid, p2)

                glow = QColor(c2)
                glow.setAlpha(int(90 * fade))
                p.setPen(QPen(glow, 8.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)

                line_c = QColor(c1)
                line_c.setAlpha(int(240 * fade))
                p.setPen(QPen(line_c, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawPath(path)

                ang = math.atan2(p2.y() - mid.y(), p2.x() - mid.x())
                sz = 12.0
                head = QPolygonF([
                    p2,
                    QPointF(p2.x() - sz * math.cos(ang - 0.45), p2.y() - sz * math.sin(ang - 0.45)),
                    QPointF(p2.x() - sz * math.cos(ang + 0.45), p2.y() - sz * math.sin(ang + 0.45)),
                ])
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(line_c)
                p.drawPolygon(head)
                if it["label"]:
                    self._draw_pill(p, QPointF(mid.x() - 40, mid.y() - 12), it["label"], c1, fade)

            elif kind == "callout":
                pt = self._to_local(*it["pt"])
                badge_c = QColor(c1)
                badge_c.setAlpha(int(240 * fade))
                p.setPen(QPen(QColor(255, 255, 255, int(230 * fade)), 2.0))
                p.setBrush(badge_c)
                p.drawEllipse(pt, 13.0, 13.0)
                f = QFont("Microsoft YaHei", 9, QFont.Weight.Bold)
                p.setFont(f)
                p.setPen(QColor(255, 255, 255, int(255 * fade)))
                p.drawText(QRectF(pt.x() - 13, pt.y() - 13, 26, 26), Qt.AlignmentFlag.AlignCenter, str(it["number"]))
                if it["text"]:
                    self._draw_pill(p, QPointF(pt.x() + 18, pt.y() + 8), it["text"], c2, fade)
        p.end()

    @staticmethod
    def _draw_pill(p: QPainter, bottom_left: QPointF, text: str, accent: QColor, fade: float):
        f = QFont("Microsoft YaHei", 9, QFont.Weight.DemiBold)
        p.setFont(f)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 18
        th = fm.height() + 8
        box = QRectF(bottom_left.x(), bottom_left.y() - th, tw, th)
        bg = QColor(24, 20, 38, int(225 * fade))
        bd = QColor(accent)
        bd.setAlpha(int(220 * fade))
        p.setPen(QPen(bd, 1.5))
        p.setBrush(bg)
        p.drawRoundedRect(box, 8.0, 8.0)
        p.setPen(QColor(245, 240, 255, int(250 * fade)))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
