"""Pet-integrated floating Apple-style voice mic orb & blue-particle transcript pill for Full Control Mode."""
from __future__ import annotations

from collections import deque
import ctypes
import math
import random
import sys
import threading
import time
from typing import List

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from brain.full_control import FullControlRunner
from lang import tr
from ui.screens import spot


class VoiceMicOrb(QWidget):
    """Compact Apple-style frosted/glowing microphone orb with click-toggle & drag support."""

    clicked = pyqtSignal()
    drag_delta = pyqtSignal(QPoint)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(50, 50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._state = "idle"  # "idle" | "listening" | "running"
        self._level = 0.0
        self._smooth_level = 0.0
        self._phase = 0.0
        self._press_pos = None
        self._dragging = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_state(self, state: str):
        self._state = state if state in ("idle", "listening", "running") else "idle"
        if self._state != "listening":
            self._level = 0.0
        self.update()

    def set_level(self, level: float):
        self._level = max(0.0, min(1.0, float(level)))

    def _tick(self):
        self._phase += 0.08 if self._state == "idle" else 0.16
        target = self._level if self._state == "listening" else (0.25 if self._state == "running" else 0.0)
        self._smooth_level += (target - self._smooth_level) * 0.28
        if self.isVisible():
            self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
            self._dragging = False

    def mouseMoveEvent(self, event):
        if self._press_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            cur = event.globalPosition().toPoint()
            delta = cur - self._press_pos
            if not self._dragging and delta.manhattanLength() >= 5:
                self._dragging = True
            if self._dragging:
                self._press_pos = cur
                self.drag_delta.emit(delta)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            was_drag = self._dragging
            self._press_pos = None
            self._dragging = False
            if not was_drag:
                self.clicked.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        lvl = self._smooth_level
        pulse = 0.5 + 0.5 * math.sin(self._phase)

        # 1. Outer soundwave ripples / running progress arc
        if self._state == "listening":
            for k in range(3):
                prog = (self._phase * 0.25 + k / 3.0) % 1.0
                rad = 15.5 + prog * (6.5 + 4.5 * lvl)
                alpha = int((1.0 - prog) * (115 + 115 * lvl))
                c = QColor(64, 165, 255, max(0, min(255, alpha)))
                p.setPen(QPen(c, 1.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(QPointF(cx, cy), rad, rad)
        elif self._state == "running":
            arc_r = 21.0
            p.setPen(QPen(QColor(56, 189, 248, 225), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            start_deg = int((self._phase * 140) % 360) * 16
            p.drawArc(QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2), start_deg, 115 * 16)

        # 2. Apple frosted pearl or luminous sky-blue orb core
        core_r = 16.0 + (2.2 * lvl if self._state == "listening" else 0.5 * pulse)
        grad = QRadialGradient(cx - 3.5, cy - 4.5, core_r * 1.35)
        if self._state == "listening":
            grad.setColorAt(0.0, QColor(138, 212, 255))
            grad.setColorAt(0.55, QColor(56, 148, 255))
            grad.setColorAt(1.0, QColor(34, 102, 232))
            border_col = QColor(225, 244, 255, 220)
            icon_col = QColor(255, 255, 255, 245)
        elif self._state == "running":
            grad.setColorAt(0.0, QColor(246, 251, 255, 238))
            grad.setColorAt(0.65, QColor(224, 241, 255, 225))
            grad.setColorAt(1.0, QColor(196, 226, 255, 215))
            border_col = QColor(96, 180, 255, 195)
            icon_col = QColor(28, 92, 184, 235)
        else:
            grad.setColorAt(0.0, QColor(255, 255, 255, 228))
            grad.setColorAt(0.65, QColor(240, 245, 252, 210))
            grad.setColorAt(1.0, QColor(218, 228, 242, 196))
            border_col = QColor(255, 255, 255, 235)
            icon_col = QColor(58, 72, 96, 220)

        p.setPen(QPen(border_col, 1.4))
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # 3. Vector microphone or live equalizer bars
        p.setPen(QPen(icon_col, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self._state == "listening" and lvl > 0.08:
            for idx, dx in enumerate((-4.5, 0.0, 4.5)):
                amp = 3.5 + (8.0 * lvl) * (0.7 + 0.3 * math.sin(self._phase * 2.1 + idx * 1.3))
                p.drawLine(QPointF(cx + dx, cy - amp), QPointF(cx + dx, cy + amp))
        else:
            p.drawRoundedRect(QRectF(cx - 3.2, cy - 7.5, 6.4, 9.2), 3.2, 3.2)
            arc_path = QPainterPath()
            arc_path.arcMoveTo(QRectF(cx - 6.0, cy - 4.0, 12.0, 10.5), 195)
            arc_path.arcTo(QRectF(cx - 6.0, cy - 4.0, 12.0, 10.5), 195, 150)
            p.drawPath(arc_path)
            p.drawLine(QPointF(cx, cy + 6.5), QPointF(cx, cy + 9.2))
            p.drawLine(QPointF(cx - 3.2, cy + 9.2), QPointF(cx + 3.2, cy + 9.2))
            if self._state == "idle":
                p.setPen(QPen(QColor(135, 148, 170, 210), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(cx - 7.5, cy + 7.5), QPointF(cx + 7.5, cy - 7.5))
        p.end()


class AppleTranscriptPill(QWidget):
    """Sleek single-line Apple-style frosted-white gradient pill with delicate blue particles."""

    def __init__(self, parent=None, max_width: int = 260):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._max_width = max_width
        self._text = ""
        self._active = False
        self._phase = 0.0
        self._font = QFont("Microsoft YaHei UI", 9)
        self._font.setPointSizeF(8.5)
        self._font.setWeight(QFont.Weight.Medium)
        rng = random.Random(2027)
        self._particles = [
            {
                "x": rng.random(),
                "y": rng.random(),
                "vx": rng.uniform(0.0025, 0.0065),
                "vy": rng.uniform(-0.0015, 0.0015),
                "r": rng.uniform(1.0, 2.1),
                "phase": rng.uniform(0.0, math.tau),
                "hue": rng.choice((
                    (59, 158, 255),
                    (116, 199, 255),
                    (163, 219, 255),
                )),
            }
            for _ in range(10)
        ]

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(33)
        self._anim_timer.timeout.connect(self._tick)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.clear_text)

        self.setFixedSize(96, 26)
        self.hide()

    def text(self) -> str:
        return self._text

    def set_text(self, text: str, active: bool = False, persist: bool = False, duration_ms: int = 2600):
        self._text = " ".join(str(text or "").split())
        self._active = bool(active)
        self._hide_timer.stop()
        if not self._text:
            self._anim_timer.stop()
            self.hide()
            return
        self._resize_to_text()
        self.show()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        if not persist:
            self._hide_timer.start(max(800, int(duration_ms)))
        self.update()

    def set_transcript(self, text: str, active: bool = True, persist: bool = True, duration_ms: int = 2600):
        self.set_text(text, active=active, persist=persist, duration_ms=duration_ms)

    def set_step(self, step_text: str, active: bool = False, persist: bool = False, duration_ms: int = 2600):
        self.set_text(step_text, active=active, persist=persist, duration_ms=duration_ms)

    def setText(self, text: str):
        self.set_text(text, active=self._active, persist=False)

    def clear_text(self):
        self._text = ""
        self._active = False
        self._anim_timer.stop()
        self.hide()

    def _resize_to_text(self):
        fm = QFontMetrics(self._font)
        w = max(84, min(self._max_width, fm.horizontalAdvance(self._text) + 28))
        self.setFixedSize(w, 26)

    def _tick(self):
        self._phase += 0.09
        speed = 1.35 if self._active else 0.7
        for pt in self._particles:
            pt["x"] = (pt["x"] + pt["vx"] * speed) % 1.0
            pt["y"] = (pt["y"] + pt["vy"] * speed) % 1.0
        if self.isVisible():
            self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        radius = rect.height() / 2.0

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        grad.setColorAt(0.0, QColor(255, 255, 255, 198))
        grad.setColorAt(0.55, QColor(242, 248, 255, 186))
        grad.setColorAt(1.0, QColor(228, 241, 255, 174))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        p.drawPath(clip)

        p.save()
        p.setClipPath(clip)
        for pt in self._particles:
            twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(self._phase + pt["phase"]))
            alpha = int((125 if self._active else 80) * twinkle)
            r, g, b = pt["hue"]
            px = rect.x() + pt["x"] * rect.width()
            py = rect.y() + pt["y"] * rect.height()
            p.setBrush(QColor(r, g, b, max(10, min(180, alpha // 2))))
            p.drawEllipse(QPointF(px, py), pt["r"] * 2.0, pt["r"] * 2.0)
            p.setBrush(QColor(r, g, b, max(18, min(215, alpha))))
            p.drawEllipse(QPointF(px, py), pt["r"], pt["r"])
        p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(77, 166, 255, 110 if self._active else 70), 1.0))
        p.drawRoundedRect(rect, radius, radius)
        p.setPen(QPen(QColor(255, 255, 255, 200), 0.8))
        p.drawRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -1.0), max(2.0, radius - 1.0), max(2.0, radius - 1.0))

        p.setFont(self._font)
        p.setPen(QColor(24, 34, 52, 232))
        inner = rect.adjusted(11.0, 0.0, -11.0, 0.0)
        elided = QFontMetrics(self._font).elidedText(self._text, Qt.TextElideMode.ElideRight, int(inner.width()))
        p.drawText(inner, Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter, elided)
        p.end()


class FullControlBar(QWidget):
    """Overhead pet-following mic orb + Apple-style frosted transcript strip."""

    _sig_status = pyqtSignal(str, bool)
    _sig_highlight = pyqtSignal(int, int, int, int, str)
    _sig_arrow = pyqtSignal(int, int, int, int, str)
    _sig_trail = pyqtSignal(int, int)
    _sig_clear = pyqtSignal()
    _sig_level = pyqtSignal(float)
    _sig_utterance_ready = pyqtSignal(bytes)
    _sig_voice_done = pyqtSignal(bool, str)
    _sig_live_transcript = pyqtSignal(str)
    _sig_live_closed = pyqtSignal(str, str)

    def __init__(self, engine, config_mgr, guide_overlay, blocklist_fn=None, logger=None, pet_getter=None):
        super().__init__(None)
        self.engine = engine
        self.config_mgr = config_mgr
        self.guide_overlay = guide_overlay
        self.logger = logger
        self._pet_getter = pet_getter
        self._manual_offset = QPoint(0, 0)

        self._voice_stream = None
        self._acp_ctl = None
        self._live_ctl = None
        self._mic_enabled = False
        self._transcribing = False
        self._heard_speech = False
        self._speech_started_at = 0.0
        self._last_loud_at = 0.0
        self._noise_floor = 0.04
        self._loud_frames = 0
        self._preroll = deque(maxlen=15)
        self._voice_chunks: List[bytes] = []

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus    # a click on it must not take the keyboard from the user's window
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._watched_pet = None
        self._watched_bubble = None
        self._operator_pet = None           # the one that wears the headphones
        self._epoch = 0                     # goes up with every stop: what was heard before counts no more
        self._halted = False                # stopped: a late "running" of a thread does not light it up again

        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        root.setSpacing(6)

        row_top = QHBoxLayout()
        row_top.setSpacing(6)
        row_top.addStretch(1)

        self.mic_orb = VoiceMicOrb(self)
        self.mic_orb.setToolTip(tr("点击开启或关闭语音操控，拖拽可微调位置"))
        self.mic_orb.clicked.connect(self._toggle_voice)
        self.mic_orb.drag_delta.connect(self._on_orb_drag)

        self.btn_stop = QPushButton("■")
        self.btn_stop.setObjectName("BtnStopMini")
        self.btn_stop.setFixedSize(22, 22)
        self.btn_stop.setToolTip(tr("立即停止"))
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.hide()
        self.btn_stop.clicked.connect(self._on_stop)

        self.btn_close = QPushButton("×")
        self.btn_close.setObjectName("BtnCloseMini")
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setToolTip(tr("收起接线员模式"))
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.stop_and_hide)

        row_top.addWidget(self.mic_orb)
        row_top.addWidget(self.btn_stop)
        row_top.addWidget(self.btn_close)
        row_top.addStretch(1)

        self.transcript_pill = AppleTranscriptPill(self, max_width=260)
        self.lbl_status = self.transcript_pill

        root.addLayout(row_top)
        root.addWidget(self.transcript_pill, 0, Qt.AlignmentFlag.AlignHCenter)

        self.setStyleSheet("""
            QPushButton#BtnStopMini {
                background: rgba(235, 68, 90, 220);
                color: #ffffff;
                border: 1px solid rgba(255, 255, 255, 190);
                border-radius: 11px;
                font-size: 9px;
                font-weight: bold;
            }
            QPushButton#BtnStopMini:hover { background: rgba(255, 82, 106, 245); }
            QPushButton#BtnCloseMini {
                background: rgba(255, 255, 255, 185);
                color: #36455e;
                border: 1px solid rgba(180, 208, 240, 170);
                border-radius: 11px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton#BtnCloseMini:hover { background: rgba(255, 255, 255, 235); color: #162033; }
        """)

        self.runner = FullControlRunner(
            engine=engine,
            blocklist_fn=blocklist_fn,
            on_status=lambda m, r: self._sig_status.emit(m, r),
            on_highlight=lambda x, y, w, h, lbl: self._sig_highlight.emit(x, y, w, h, lbl),
            on_arrow=lambda x1, y1, x2, y2, lbl: self._sig_arrow.emit(x1, y1, x2, y2, lbl),
            on_trail=lambda x, y: self._sig_trail.emit(x, y),
            on_clear=lambda: self._sig_clear.emit(),
            logger=logger,
        )

        self._anchor_timer = QTimer(self)
        self._anchor_timer.setInterval(16)
        self._anchor_timer.timeout.connect(self._sync_to_pet)
        self.transcript_pill._hide_timer.timeout.connect(self._sync_to_pet)

        self._sig_status.connect(self._on_status_update)
        self._sig_highlight.connect(self._on_highlight)
        self._sig_arrow.connect(self._on_arrow)
        self._sig_trail.connect(self._on_trail)
        self._sig_clear.connect(self.guide_overlay.clear)
        self._sig_level.connect(self.mic_orb.set_level)
        self._sig_utterance_ready.connect(self._on_utterance_ready)
        self._sig_voice_done.connect(self._on_voice_done)
        self._sig_live_transcript.connect(self._on_live_transcript)
        self._sig_live_closed.connect(self._on_live_closed)

    def _pet(self):
        return self._pet_getter() if callable(self._pet_getter) else None

    def _log(self, msg: str, level: str = "info"):
        if self.logger is None:
            return
        fn = getattr(self.logger, level, None) or getattr(self.logger, "info", None)
        if callable(fn):
            try:
                fn(f"[全程操控] {msg}")
            except Exception:
                pass

    def _set_pet_operator_mode(self, active: bool, state: str = "idle"):
        pet = self._pet()
        self._operator_pet = pet if active else None
        if pet is not None and hasattr(pet, "set_operator_mode"):
            try:
                pet.set_operator_mode(active, state)
            except Exception:
                pass

    def _set_pet_operator_state(self, state: str):
        pet = self._pet()
        if pet is not None and hasattr(pet, "set_operator_state"):
            try:
                pet.set_operator_state(state)
            except Exception:
                pass

    def _update_compact_size(self):
        top_w = 50 + (28 if not self.btn_stop.isHidden() else 0) + 28 + 12
        pill_vis = not self.transcript_pill.isHidden()
        pill_w = (self.transcript_pill.width() + 12) if pill_vis else 0
        w = max(top_w, pill_w)
        h = 58 + (self.transcript_pill.height() + 6 if pill_vis else 0)
        if (w, h) != (self.width(), self.height()):
            self.setFixedSize(w, h)

    def _attach_pet_filter(self, pet):
        if pet is not self._watched_pet:
            if self._watched_pet is not None:
                try:
                    self._watched_pet.removeEventFilter(self)
                except Exception:
                    pass
            self._watched_pet = pet
            if pet is not None and hasattr(pet, "installEventFilter"):
                try:
                    pet.installEventFilter(self)
                except Exception:
                    pass

        bubble = getattr(pet, "bubble", None) if pet is not None else None
        if bubble is not self._watched_bubble:
            if self._watched_bubble is not None:
                try:
                    self._watched_bubble.removeEventFilter(self)
                except Exception:
                    pass
            self._watched_bubble = bubble
            if bubble is not None and hasattr(bubble, "installEventFilter"):
                try:
                    bubble.installEventFilter(self)
                except Exception:
                    pass

    def _ensure_above_pet(self):
        if not self.isVisible():
            return
        self.raise_()
        if sys.platform == "win32":
            try:
                # HWND_TOPMOST (-1), SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE (0x0013)
                ctypes.windll.user32.SetWindowPos(int(self.winId()), -1, 0, 0, 0, 0, 0x0013)
            except Exception:
                pass

    def eventFilter(self, obj, event):
        if not self.isVisible():
            return super().eventFilter(obj, event)
        etype = event.type()
        if obj is self._watched_pet:
            if etype == QEvent.Type.Move:
                self._sync_to_pet()
                self._ensure_above_pet()
            elif etype in (
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.WindowActivate,
                QEvent.Type.ZOrderChange,
                QEvent.Type.Show,
            ):
                QTimer.singleShot(0, self._ensure_above_pet)
        elif obj is self._watched_bubble:
            if etype in (
                QEvent.Type.Show,
                QEvent.Type.Move,
                QEvent.Type.Resize,
                QEvent.Type.WindowActivate,
                QEvent.Type.ZOrderChange,
            ):
                QTimer.singleShot(0, self._ensure_above_pet)
        return super().eventFilter(obj, event)

    def _sync_to_pet(self):
        if not self.isVisible():
            return
        self._update_compact_size()
        pet = self._pet()
        self._attach_pet_filter(pet)
        if pet is not None and pet is not self._operator_pet:       # the kind of drawing was changed meanwhile
            self._set_pet_operator_mode(True, self.mic_orb._state)
        app = QApplication.instance()
        screen_obj = (pet.screen() if pet is not None else None) or (app.primaryScreen() if app else None)
        geo = screen_obj.availableGeometry() if screen_obj else None
        if pet is not None and pet.isVisible():
            if hasattr(pet, "operator_anchor"):
                cx, anchor_y, placement = pet.operator_anchor()
            elif hasattr(pet, "operator_head_anchor"):
                cx, anchor_y = pet.operator_head_anchor()
                placement = "above"
            else:
                cx, anchor_y, placement = pet.x() + pet.width() // 2, pet.y(), "above"
            x = cx - self.width() // 2 + self._manual_offset.x()
            if placement == "below":
                y = anchor_y + self._manual_offset.y()
            else:
                y = anchor_y - self.height() + 4 + self._manual_offset.y()
        elif geo is not None:
            x = geo.x() + (geo.width() - self.width()) // 2 + self._manual_offset.x()
            y = geo.y() + 18 + self._manual_offset.y()
        else:
            return
        if geo is not None:
            x = max(geo.x() + 2, min(geo.right() - self.width() - 2, x))
            y = max(geo.y() + 2, min(geo.bottom() - self.height() - 2, y))
        if (self.x(), self.y()) != (x, y):
            self.move(x, y)
            self._ensure_above_pet()

    def _on_orb_drag(self, delta: QPoint):
        self._manual_offset += delta
        self._sync_to_pet()
        self._ensure_above_pet()

    def open_bar(self):
        self._manual_offset = QPoint(0, 0)
        self._halted = False
        state = "running" if self.runner.running else ("listening" if self._mic_enabled else "idle")
        self._log("开启接线员模式")
        self._set_pet_operator_mode(True, state)
        self.transcript_pill.set_text(
            tr("点一下麦克风开启语音操控，再点关闭"),
            active=False,
            persist=False,
            duration_ms=3500,
        )
        self.show()
        self._sync_to_pet()
        self._ensure_above_pet()
        if not self._anchor_timer.isActive():
            self._anchor_timer.start()

    def _toggle_voice(self):
        if self.runner.running or (self._acp_ctl and self._acp_ctl.running) or (self._live_ctl and self._live_ctl.running):
            self._on_stop()
            return
        if self._mic_enabled:
            self._disable_mic()
            self.transcript_pill.set_text(tr("麦克风已关闭"), active=False, persist=False)
            return
        self._enable_mic()

    def _enable_mic(self):
        try:
            import numpy as np
            import sounddevice as sd
        except Exception as exc:
            self.transcript_pill.set_text(tr("无法启动麦克风录音：{exc}", exc=exc), active=False, persist=False)
            return

        if self.config_mgr.get("asr_provider", "tencent").strip() == "local_asr":
            try:
                from perception.local_asr import warm_up
                from perception.voice_controller import _language
                warm_up(_language(self.config_mgr))
            except Exception:
                pass
        try:
            self.engine.expect_reply()
        except Exception:
            pass

        self._close_stream()
        self._halted = False
        self._mic_enabled = True
        self._log("麦克风已开启")
        self._transcribing = False
        self._heard_speech = False
        self._noise_floor = 0.04
        self._loud_frames = 0
        self._preroll.clear()
        self._voice_chunks = []
        self._last_loud_at = time.monotonic()
        self.mic_orb.set_state("listening")
        self._set_pet_operator_state("listening")
        self.transcript_pill.set_text(tr("麦克风已开启，直接说话即可"), active=True, persist=False, duration_ms=3000)

        use_acp = bool(self.config_mgr.get("full_control_use_acp", True) is not False)
        agy_path = ""
        if use_acp:
            try:
                from brain.acp_control import discover_agy_binary

                agy_path = discover_agy_binary(str(self.config_mgr.get("antigravity_cli_path", "") or "")) or ""
            except Exception:
                agy_path = ""

        if agy_path:
            self._start_acp_control(agy_path)
        else:
            use_live = bool(self.config_mgr.get("full_control_use_live_api", False) is True)
            raw_key = getattr(self.engine, "api_key", "")
            api_key = raw_key.strip() if isinstance(raw_key, str) else ""
            if use_live and api_key:
                self._start_live_control(api_key)

        def on_audio(indata, frames, time_info, status):
            acp_running = bool(self._acp_ctl and self._acp_ctl.running)
            live_running = bool(self._live_ctl and self._live_ctl.running)
            if not self._mic_enabled or self._transcribing or self.runner.running or acp_running or live_running:
                self._heard_speech = False
                self._loud_frames = 0
                self._sig_level.emit(0.0)
                return
            chunk = indata.copy().tobytes()
            samples = indata.astype(np.float32).ravel()
            samples = samples - float(np.mean(samples))
            raw_level = min(1.0, float(np.sqrt(np.mean(samples ** 2))) / 4500.0)

            # Adaptive ambient noise floor (filters PC fan / hum near the mic)
            if not self._heard_speech:
                if raw_level < self._noise_floor:
                    self._noise_floor = self._noise_floor * 0.85 + raw_level * 0.15
                elif raw_level < self._noise_floor * 2.2 + 0.06:
                    self._noise_floor = self._noise_floor * 0.96 + raw_level * 0.04
                self._noise_floor = max(0.015, min(0.16, self._noise_floor))

            start_thresh = max(0.09, self._noise_floor * 2.0 + 0.035)
            keep_thresh = max(0.05, self._noise_floor * 1.4 + 0.015)
            vis_level = max(0.0, (raw_level - self._noise_floor * 1.4) / max(0.25, 1.0 - self._noise_floor))
            self._sig_level.emit(vis_level if vis_level >= 0.08 else 0.0)

            now = time.monotonic()
            live_open = bool(self._live_ctl and self._live_ctl.is_open)
            if not self._heard_speech:
                self._preroll.append(chunk)
                if raw_level > start_thresh:
                    self._loud_frames += 1
                    if self._loud_frames >= 2:
                        self._heard_speech = True
                        self._speech_started_at = now
                        self._last_loud_at = now
                        if live_open:
                            self._live_ctl.talk_start()
                            for pre in self._preroll:
                                self._live_ctl.send_audio(pre)
                        else:
                            self._voice_chunks = list(self._preroll)
                else:
                    self._loud_frames = 0
            else:
                if live_open:
                    self._live_ctl.send_audio(chunk)
                else:
                    self._voice_chunks.append(chunk)
                silence_lim = 0.65 if live_open else 0.8
                if raw_level > keep_thresh:
                    self._last_loud_at = now
                elif (now - self._last_loud_at) > silence_lim or (now - self._speech_started_at) > 20.0:
                    self._heard_speech = False
                    self._loud_frames = 0
                    if live_open:
                        self._live_ctl.talk_end()
                    else:
                        pcm = b"".join(self._voice_chunks)
                        self._voice_chunks = []
                        acp = self._acp_ctl
                        acp_ready = bool(acp and acp.is_ready)
                        if acp and not acp_ready:
                            acp.ensure_warm()       # this time the regular way; the next one again with agy
                        if acp_ready and len(pcm) >= 9600:
                            from brain.acp_control import pcm16_to_wav_bytes

                            self._sig_status.emit(tr("正在理解语音指令…"), True)
                            acp.run_voice_wav(pcm16_to_wav_bytes(pcm))
                        elif len(pcm) >= 11200:
                            self._transcribing = True
                            self._sig_utterance_ready.emit(pcm)

        try:
            self._voice_stream = sd.InputStream(
                samplerate=16000,
                channels=1,
                dtype="int16",
                callback=on_audio,
            )
            self._voice_stream.start()
        except Exception as exc:
            self._disable_mic()             # with the stream, agy and the Live connection
            self.transcript_pill.set_text(tr("无法启动麦克风录音：{exc}", exc=exc), active=False, persist=False)

    def _close_stream(self):
        stream, self._voice_stream = self._voice_stream, None
        if stream is not None:
            for end in (stream.stop, stream.close):     # (closed also if it cannot be stopped: the device was unplugged)
                try:
                    end()
                except Exception:
                    pass

    def _start_acp_control(self, agy_path: str):
        if self._acp_ctl is not None and self._acp_ctl.is_ready:
            return
        self._stop_acp_control(close_proc=True)
        try:
            from brain.acp_control import DEFAULT_ACP_MODEL, AcpControlSession

            cfg_model = str(self.config_mgr.get("model", "") or "").strip()
            model = cfg_model if "hydrogen" in cfg_model.lower() else DEFAULT_ACP_MODEL
            self._acp_ctl = AcpControlSession(
                agy_path=agy_path,
                model=model,
                blocklist_fn=self.runner.blocklist_fn,
                on_status=lambda m, r: self._sig_status.emit(m, r),
                on_transcript=lambda t: self._sig_live_transcript.emit(t),
                on_highlight=lambda x, y, w, h, lbl: self._sig_highlight.emit(x, y, w, h, lbl),
                on_arrow=lambda x1, y1, x2, y2, lbl: self._sig_arrow.emit(x1, y1, x2, y2, lbl),
                on_trail=lambda x, y: self._sig_trail.emit(x, y),
                on_clear=lambda: self._sig_clear.emit(),
                logger=self.logger,
            )
            self._acp_ctl.start()
            self._log(f"已启用 Skye 同款 ACP+UIA+SoM 引擎 ({model})")
        except Exception as exc:
            self._log(f"ACP 引擎启动失败，回退常规模式：{exc}", "warning")
            self._acp_ctl = None

    def _stop_acp_control(self, close_proc: bool = False):
        ctl = self._acp_ctl
        if ctl is None:
            return
        try:
            if close_proc:
                self._acp_ctl = None
                ctl.close()
            else:
                ctl.stop("manual")
        except Exception:
            pass

    def _start_live_control(self, api_key: str):
        self._stop_live_control()
        try:
            from brain.live_control import LiveControlSession

            model = str(self.config_mgr.get("live_watch_model", "gemini-live-1") or "gemini-live-1")
            self._live_ctl = LiveControlSession(
                api_key=api_key,
                model=model,
                blocklist_fn=self.runner.blocklist_fn,
                on_status=lambda m, r: self._sig_status.emit(m, r),
                on_transcript=lambda t: self._sig_live_transcript.emit(t),
                on_highlight=lambda x, y, w, h, lbl: self._sig_highlight.emit(x, y, w, h, lbl),
                on_arrow=lambda x1, y1, x2, y2, lbl: self._sig_arrow.emit(x1, y1, x2, y2, lbl),
                on_trail=lambda x, y: self._sig_trail.emit(x, y),
                on_clear=lambda: self._sig_clear.emit(),
                on_closed=lambda c, t: self._sig_live_closed.emit(c, t),
                logger=self.logger,
            )
            self._live_ctl.start()
        except Exception as exc:
            self._log(f"Live 控屏启动失败，回退常规模式：{exc}", "warning")
            self._live_ctl = None

    def _stop_live_control(self):
        ctl, self._live_ctl = self._live_ctl, None
        if ctl is not None:
            try:
                ctl.stop("manual")
            except Exception:
                pass

    def _on_live_transcript(self, text: str):
        self.transcript_pill.set_transcript(text, active=True, persist=True)

    def _on_live_closed(self, code: str, text: str):
        self._live_ctl = None
        self._heard_speech = False
        self._on_status_update(text or tr("实时连接已断开，改用常规模式"), False)

    def _disable_mic(self):
        was_on = self._mic_enabled
        self._mic_enabled = False
        self._halted = True
        self._epoch += 1
        if was_on:
            self._log("麦克风已关闭")
        self._stop_acp_control(close_proc=False)
        self._stop_live_control()
        self._transcribing = False
        self._heard_speech = False
        self._voice_chunks = []
        self._preroll.clear()
        self._close_stream()
        if not self.runner.running:
            self.mic_orb.set_state("idle")
            self._set_pet_operator_state("idle")

    def _on_utterance_ready(self, pcm: bytes):
        if not self._mic_enabled:
            self._transcribing = False
            return
        self.transcript_pill.set_text(tr("正在识别…"), active=True, persist=True)

        from perception.voice_controller import recogniser
        hear = recogniser(self.config_mgr)
        if hear is None:
            self._transcribing = False
            self.transcript_pill.set_text(
                tr("请先在设置「对她说话」里配置好语音识别模型或密钥喵~"),
                active=False,
                persist=False,
            )
            return

        epoch = self._epoch

        def worker():
            try:
                text = (hear(pcm) or "").strip()
                ok, text = bool(text), text or tr("没有听清，再试一次喵~")
            except Exception as exc:
                ok, text = False, str(exc)
            if epoch == self._epoch:            # not if it was stopped or closed meanwhile
                self._sig_voice_done.emit(ok, text)

        threading.Thread(target=worker, daemon=True).start()

    def _on_voice_done(self, ok: bool, text: str):
        self._transcribing = False
        if not self._mic_enabled:               # stopped or closed while it was being written down: nothing is done
            return
        if not ok:
            self._log(f"语音识别失败：{text}", "warning")
            self.transcript_pill.set_text(tr("没听清：{text}", text=text), active=False, persist=False, duration_ms=3000)
            if self._mic_enabled and not self.runner.running:
                self.mic_orb.set_state("listening")
                self._set_pet_operator_state("listening")
            return
        self._log(f"语音识别：{text}")
        self.transcript_pill.set_transcript(text, active=True, persist=True)
        if not self.runner.start(text):
            self.transcript_pill.set_transcript(text, active=False, persist=False)

    def _on_stop(self):
        self.runner.stop("manual")
        self._disable_mic()
        self.btn_stop.hide()
        self.mic_orb.set_state("idle")
        self._set_pet_operator_state("idle")
        self.transcript_pill.set_text(tr("已停止操控并关闭麦克风"), active=False, persist=False)

    def stop_and_hide(self):
        self.runner.stop("manual")
        self._stop_acp_control(close_proc=True)
        self._disable_mic()
        self._anchor_timer.stop()
        self._attach_pet_filter(None)
        self.transcript_pill.clear_text()
        self._set_pet_operator_mode(False)
        self.hide()

    def stop_and_close(self):
        self.runner.stop("manual")
        self._stop_acp_control(close_proc=True)
        self._disable_mic()
        self._anchor_timer.stop()
        self._attach_pet_filter(None)
        self.transcript_pill.clear_text()
        self._set_pet_operator_mode(False)
        self.close()

    def closeEvent(self, event):
        if self._anchor_timer.isActive():       # closed by the system, not with ×
            self.stop_and_hide()
        super().closeEvent(event)

    def _on_status_update(self, message: str, running: bool):
        if self.isHidden() or (running and self._halted):
            return
        self.transcript_pill.set_step(message, active=running, persist=running)
        self.btn_stop.setVisible(running)
        state = "running" if running else ("listening" if self._mic_enabled else "idle")
        self.mic_orb.set_state(state)
        self._set_pet_operator_state(state)
        self._sync_to_pet()

    @staticmethod
    def _phys_to_logical(px: int, py: int) -> tuple[int, int]:
        """Every screen has its own scaling and its own corner (ui/screens.py)."""
        return spot(px, py)

    def _on_trail(self, x: int, y: int):
        lx, ly = self._phys_to_logical(x, y)
        self.guide_overlay.push_trail(lx, ly)

    def _on_highlight(self, x: int, y: int, w: int, h: int, label: str):
        lx, ly = self._phys_to_logical(x, y)
        rx, ry = self._phys_to_logical(x + w, y + h)
        lw, lh = max(8, rx - lx), max(8, ry - ly)
        self.guide_overlay.highlight_box((lx, ly, lw, lh), label=label, tone="accent", duration_ms=1600)

    def _on_arrow(self, x1: int, y1: int, x2: int, y2: int, label: str):
        lx1, ly1 = self._phys_to_logical(x1, y1)
        lx2, ly2 = self._phys_to_logical(x2, y2)
        self.guide_overlay.arrow((lx1, ly1), (lx2, ly2), label=label, tone="mint", duration_ms=1600)
