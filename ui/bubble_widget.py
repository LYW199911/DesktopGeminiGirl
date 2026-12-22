import sys
from typing import Optional
from PyQt6.QtWidgets import QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QFrame
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QPoint
from PyQt6.QtGui import QFont, QPainter, QColor, QPen, QBrush, QPolygon
from .quick_replies import QuickReplyBar

class SpeechBubble(QWidget):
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
        self._bubble_scale = 1.0
        self._bubble_font_size = 11
        self._style_loaded = False

        # Outer Layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 16)  # Extra bottom space for comic tail

        # Inner Card (Puffy White Comic Bubble)
        self.card = QFrame(self)
        self.card.setObjectName("BubbleCard")
        self.card.setStyleSheet("""
            QFrame#BubbleCard {
                background-color: #ffffff;
                border: 2.5px solid #2d2645;
                border-radius: 18px;
            }
        """)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(14, 10, 14, 12)
        card_layout.setSpacing(6)

        # Top bar: Character Name + Close Button
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(2, 0, 0, 0)

        self.title_label = QLabel("哈Gemi", self.card)
        t_font = QFont()
        t_font.setFamilies(["PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Segoe UI", "sans-serif"])
        t_font.setPointSize(9)
        t_font.setWeight(QFont.Weight.Bold)
        t_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias)
        self.title_label.setFont(t_font)
        self.title_label.setStyleSheet("color: #ff4e88; background: transparent; border: none;")
        top_bar.addWidget(self.title_label)

        top_bar.addStretch()

        self.close_btn = QPushButton("×", self.card)
        self.close_btn.setFixedSize(20, 20)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip("关闭气泡")
        self.close_btn.setStyleSheet("""
            QPushButton {
                background-color: #f2edf7;
                color: #6d6682;
                border: 1px solid #dcd5e8;
                border-radius: 10px;
                font-size: 13px;
                font-weight: bold;
                padding-bottom: 2px;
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

        # Content Label: Crisp bold text
        self.label = QLabel(self.card)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        lbl_font = QFont()
        lbl_font.setFamilies(["PingFang SC", "Hiragino Sans GB", "Microsoft YaHei UI", "Segoe UI", "sans-serif"])
        lbl_font.setPointSize(10)
        lbl_font.setWeight(QFont.Weight.DemiBold)
        lbl_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias)
        self.label.setFont(lbl_font)
        self.label.setStyleSheet("""
            QLabel {
                color: #1f1b2e;
                background: transparent;
                border: none;
                padding-top: 1px;
                padding-bottom: 1px;
            }
        """)
        card_layout.addWidget(self.label)
        self.reply_bar = QuickReplyBar(self.card)
        self.reply_bar.picked.connect(self._on_reply_picked)
        card_layout.addWidget(self.reply_bar)

        main_layout.addWidget(self.card)

        # Typewriter timer ("慢慢")
        self.type_timer = QTimer(self)
        self.type_timer.timeout.connect(self._type_next_char)

        # Auto hide timer
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._on_hide_timeout)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cr = self.card.geometry()
        tail_start_x = cr.right() - 40
        tail_tip_x = cr.right() - 20
        tail_tip_y = cr.bottom() + 12

        tail_poly = QPolygon([
            QPoint(tail_start_x, cr.bottom() - 2),
            QPoint(tail_start_x + 18, cr.bottom() - 2),
            QPoint(tail_tip_x, tail_tip_y)
        ])

        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(tail_poly)

        painter.setPen(QPen(QColor("#2d2645"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(tail_start_x, cr.bottom() - 1, tail_tip_x, tail_tip_y)
        painter.drawLine(tail_tip_x, tail_tip_y, tail_start_x + 18, cr.bottom() - 1)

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
        """Accurately calculates bubble dimensions with safe DPI margins and user scaling."""
        if not self._style_loaded:
            self.apply_style_settings()
        length = len(text)
        if length <= 18:
            base_w = 300
        elif length <= 42:
            base_w = 380
        elif length <= 70:
            base_w = 440
        else:
            base_w = 500

        target_width = max(210, int(round(base_w * self._bubble_scale)))
        avail_w = target_width - 56
        # Use measure_w with safety inset so line breaks near boundary are conservatively counted
        measure_w = max(160, avail_w - 12)
        fm = self.label.fontMetrics()
        rect = fm.boundingRect(0, 0, measure_w, 2000, Qt.TextFlag.TextWordWrap, text)
        lbl_h = max(26, rect.height() + 12)

        # Overhead: card padding(24) + top_bar(20) + spacing(6) + outer margins(28) + border(6) = 84
        target_height = lbl_h + max(86, int(round(86 * min(1.25, self._bubble_scale))))
        bar_h = self.reply_bar.arrange(target_width - 56, self._bubble_font_size)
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
        avail_w = target_width - 56

        # Lock exact dimensions before typewriter typing begins
        self.label.setFixedWidth(avail_w)
        self.setFixedSize(target_width, target_height)

        # Clear text immediately so old text is NEVER shown on screen!
        self.label.setText("")

        if sys.platform == "darwin":
            from ui.macos_window import apply_macos_always_on_top
            apply_macos_always_on_top(self)
        self.show()
        if sys.platform != "darwin":
            self.raise_()

        # Dynamic reading duration
        if duration_ms is None:
            duration_ms = max(7000, 6000 + len(text) * 70)

        # Start smooth typewriter effect ("慢慢")
        self.type_timer.start(20)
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
                # Clicked directly on the bubble -> emit clicked to open interaction dialog
                self.clicked.emit()
            event.accept()

    def showEvent(self, event):
        super().showEvent(event)
        from ui.macos_window import apply_macos_always_on_top
        apply_macos_always_on_top(self)
        if sys.platform != "darwin":
            self.raise_()
