import sys
from typing import Optional
from PyQt6.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFrame
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPoint
from PyQt6.QtGui import QFont, QPainter, QColor, QPen, QBrush, QPolygon
from .quick_replies import QuickReplyBar

class DynamicSpeechBubble(QWidget):
    """
    Compact, manga-style comic speech bubble tailored specifically for the dynamic pet.
    Tightly wraps text with minimal whitespace, and accurately positions its comic tail.
    """
    closed = pyqtSignal()
    clicked = pyqtSignal()
    quick_reply = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        bubble_type = Qt.WindowType.Tool if sys.platform == "darwin" else Qt.WindowType.ToolTip
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            bubble_type |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._full_text = ""
        self._current_index = 0
        self.tail_flipped = False  # False: tail points down to pet below; True: tail points up
        self._bubble_scale = 1.0
        self._bubble_font_size = 11
        self._style_loaded = False

        # Outer layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(6, 6, 6, 12)  # 12px bottom for tail (top when tail_flipped)
        self._main_layout = main_layout

        # Inner comic card
        self.card = QFrame(self)
        self.card.setObjectName("DynamicBubbleCard")
        self.card.setStyleSheet("""
            QFrame#DynamicBubbleCard {
                background-color: #ffffff;
                border: 2px solid #2d2645;
                border-radius: 14px;
            }
        """)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(11, 6, 11, 7)
        card_layout.setSpacing(3)

        # Top bar: Title + Close Button
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)

        self.title_label = QLabel("哈Gemi", self.card)
        t_font = QFont()
        t_font.setFamilies(["PingFang SC", "Microsoft YaHei UI", "Segoe UI", "sans-serif"])
        t_font.setPointSize(9)
        t_font.setWeight(QFont.Weight.Bold)
        t_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        self.title_label.setFont(t_font)
        self.title_label.setStyleSheet("color: #ff4e88; background: transparent; border: none;")
        top_bar.addWidget(self.title_label)

        top_bar.addStretch()

        self.close_btn = QPushButton("×", self.card)
        self.close_btn.setFixedSize(16, 16)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setStyleSheet("""
            QPushButton {
                background-color: #f0f0f5;
                color: #888899;
                border: 1px solid #d4d4e0;
                border-radius: 8px;
                font-family: Arial, sans-serif;
                font-size: 12px;
                font-weight: bold;
                padding: 0px;
                margin: 0px;
            }
            QPushButton:hover {
                background-color: #ff4e88;
                color: #ffffff;
                border: 1px solid #ff4e88;
            }
            QPushButton:pressed {
                background-color: #e03672;
            }
        """)
        self.close_btn.clicked.connect(self.hide_bubble)
        top_bar.addWidget(self.close_btn)
        card_layout.addLayout(top_bar)

        # Content Label: Compact & crisp
        self.label = QLabel(self.card)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lbl_font = QFont()
        lbl_font.setFamilies(["PingFang SC", "Microsoft YaHei UI", "Segoe UI", "sans-serif"])
        lbl_font.setPointSize(9)
        lbl_font.setWeight(QFont.Weight.DemiBold)
        lbl_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        self.label.setFont(lbl_font)
        self.label.setStyleSheet("""
            QLabel {
                color: #1f1b2e;
                background: transparent;
                border: none;
                line-height: 128%;
            }
        """)
        card_layout.addWidget(self.label)
        self.reply_bar = QuickReplyBar(self.card)
        self.reply_bar.picked.connect(self._on_reply_picked)
        card_layout.addWidget(self.reply_bar)
        main_layout.addWidget(self.card)

        # Make inner labels transparent to mouse clicks so card/bubble receives them reliably
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.card.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.card.setToolTip("点击打开评论框，与哈Gemi继续吐槽互动")

        # Forward mouse events on card directly to this widget
        self.card.mousePressEvent = self.mousePressEvent
        self.card.mouseMoveEvent = self.mouseMoveEvent
        self.card.mouseReleaseEvent = self.mouseReleaseEvent

        # Typewriter timer
        self.type_timer = QTimer(self)
        self.type_timer.timeout.connect(self._type_next_char)

        # Auto hide timer
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._on_hide_timeout)

        self._tail_side = "right"

    def set_tail_side(self, side: str, up: bool = False):
        """side: which end of the bubble the tail sits at. up: the pet is above the bubble (no room
        over her head), so the tail goes on the top edge and points up."""
        if side in ("left", "right") and self._tail_side != side:
            self._tail_side = side
            self.update()
        if bool(up) != self.tail_flipped:
            self.tail_flipped = bool(up)
            self._main_layout.setContentsMargins(6, 12, 6, 6) if up else self._main_layout.setContentsMargins(6, 6, 6, 12)
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cr = self.card.geometry()
        if self._tail_side == "left":
            tail_start_x = cr.left() + 14
            tail_tip_x = cr.left() + 14
        else:
            tail_start_x = cr.right() - 28
            tail_tip_x = cr.right() - 14
        if self.tail_flipped:
            base_y, tail_tip_y, edge_y = cr.top() + 2, cr.top() - 10, cr.top() + 1
        else:
            base_y, tail_tip_y, edge_y = cr.bottom() - 2, cr.bottom() + 10, cr.bottom() - 1

        tail_poly = QPolygon([
            QPoint(tail_start_x, base_y),
            QPoint(tail_start_x + 14, base_y),
            QPoint(tail_tip_x, tail_tip_y)
        ])

        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(tail_poly)

        painter.setPen(QPen(QColor("#2d2645"), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(tail_start_x, edge_y, tail_tip_x, tail_tip_y)
        painter.drawLine(tail_tip_x, tail_tip_y, tail_start_x + 14, edge_y)

    def apply_style_settings(self, bubble_scale: Optional[int] = None, bubble_font_size: Optional[int] = None):
        if bubble_scale is not None and bubble_font_size is not None:
            self._bubble_scale = max(0.5, min(2.5, float(bubble_scale) / 100.0))
            self._bubble_font_size = max(7, min(28, int(bubble_font_size)))
        else:
            try:
                from config_manager import ConfigManager
                cfg = ConfigManager()
                cfg.load()
                self._bubble_scale = max(0.5, min(2.5, float(cfg.get("bubble_scale", 100) or 100) / 100.0))
                self._bubble_font_size = max(7, min(28, int(cfg.get("bubble_font_size", 11) or 11)))
            except Exception:
                self._bubble_scale = 1.0
                self._bubble_font_size = 11
        self._style_loaded = True

        lbl_font = self.label.font()
        lbl_font.setPointSize(self._bubble_font_size)
        self.label.setFont(lbl_font)

        t_font = self.title_label.font()
        t_font.setPointSize(max(9, self._bubble_font_size - 1))
        self.title_label.setFont(t_font)

    def calculate_size(self, text: str) -> tuple[int, int]:
        """Compact sizing tailored to text length with user bubble/font scaling."""
        if not self._style_loaded:
            self.apply_style_settings()
        length = len(text)
        if length <= 16:
            base_w = 240
        elif length <= 35:
            base_w = 300
        elif length <= 55:
            base_w = 350
        elif length <= 85:
            base_w = 400
        else:
            base_w = 450

        target_width = max(180, int(round(base_w * self._bubble_scale)))
        avail_w = target_width - 34
        measure_w = max(140, avail_w - 6)
        fm = self.label.fontMetrics()
        rect = fm.boundingRect(0, 0, measure_w, 2000, Qt.TextFlag.TextWordWrap, text)
        lbl_h = max(24, rect.height() + 8)

        # Overhead: card padding(13) + top_bar(16) + spacing(3) + outer margins(18) + border(4) = 54
        target_height = lbl_h + max(56, int(round(56 * min(1.25, self._bubble_scale))))
        bar_h = self.reply_bar.arrange(target_width - 34, self._bubble_font_size)
        if bar_h:
            target_height += bar_h + self.card.layout().spacing()
        return target_width, target_height

    REPLY_WAIT_MS = 90000       # after a quick reply the bubble stays until her answer replaces it
    HOVER_MS = 1500

    def set_replies(self, replies=None):
        """Quick replies for the next text; call before calculate_size / show_text."""
        self.reply_bar.set_replies(replies or [])

    def _on_reply_picked(self, text: str):
        self.hide_timer.start(self.REPLY_WAIT_MS)
        self.quick_reply.emit(text)

    def _on_hide_timeout(self):
        if self.reply_bar.replies and self.underMouse():
            self.hide_timer.start(self.HOVER_MS)        # about to click: do not vanish under the mouse
            return
        self.hide_bubble()

    def show_text(self, text: str, duration_ms: Optional[int] = None):
        self.type_timer.stop()
        self.hide_timer.stop()

        self._full_text = text
        self._current_index = 0

        target_width, target_height = self.calculate_size(text)
        avail_w = target_width - 34

        self.label.setFixedWidth(avail_w)
        self.setFixedSize(target_width, target_height)
        self.label.setText("")

        if sys.platform == "darwin":
            from ui.macos_window import apply_macos_always_on_top
            apply_macos_always_on_top(self)
        self.show()
        if sys.platform != "darwin":
            self.raise_()

        if duration_ms is None:
            duration_ms = max(7000, 6000 + len(text) * 70)

        self.type_timer.start(18)
        self.hide_timer.start(duration_ms)

    def extend_duration(self, min_remaining_ms: int):
        """
        Extends or updates the auto-hide timer duration, ensuring the bubble stays visible
        for at least `min_remaining_ms` from now.
        """
        if self.isVisible():
            rem = max(0, self.hide_timer.remainingTime())
            target_ms = max(rem, min_remaining_ms)
            self.hide_timer.start(target_ms)

    def _type_next_char(self):
        if self._current_index < len(self._full_text):
            self._current_index += 1
            self.label.setText(self._full_text[:self._current_index])
            self.update()
        else:
            self.type_timer.stop()
            self.label.setText(self._full_text)
            self.update()

    def hide_bubble(self):
        self.type_timer.stop()
        self.hide_timer.stop()
        self.label.setText("")
        self.hide()
        self.closed.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._press_pos = event.globalPosition().toPoint()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and hasattr(self, '_drag_pos'):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and hasattr(self, '_press_pos'):
            dist = (event.globalPosition().toPoint() - self._press_pos).manhattanLength()
            if dist < 5:
                self.clicked.emit()
            event.accept()

    def showEvent(self, event):
        super().showEvent(event)
        from ui.macos_window import apply_macos_always_on_top
        apply_macos_always_on_top(self)
        if sys.platform != "darwin":
            self.raise_()
