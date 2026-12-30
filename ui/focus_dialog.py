"""专注模式 → 自定义时长."""
from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout

from brain.focus import LONGEST, SHORTEST, rest_minutes
from lang import tr
from .settings_kit import STYLE, Card, TitleBar, button


class FocusDialog(QDialog):
    STEP = 5

    def __init__(self, minutes: int = 25, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("专注"))
        self.setStyleSheet(STYLE)
        self.setFixedWidth(600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(16)
        c = Card("这次专注多久")
        self.slider, row = c.slider("时长", SHORTEST // self.STEP, LONGEST // self.STEP, lambda v: tr("{v} 分钟", v=v * self.STEP))
        self.note = c.note("")
        self.slider.valueChanged.connect(self._tell)
        lay.addWidget(c)
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button("取消", self.reject))
        self.btn_start = button("开始", self.accept, main=True)
        self.btn_start.setDefault(True)
        buttons.addWidget(self.btn_start)
        lay.addLayout(buttons)
        self.slider.setValue(round(minutes / self.STEP))
        self._tell()
        TitleBar(self)

    def minutes(self) -> int:
        return self.slider.value() * self.STEP

    def _tell(self, *_):
        self.note.setText(tr("她会安静陪着，结束以后休息 {rest_minutes} 分钟。", rest_minutes=rest_minutes(self.minutes())))
