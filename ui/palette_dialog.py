"""Palette window: pick hair, eye and clothes colours for the real-time rig, with live preview on the pet."""
from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QColorDialog, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ui.rig_palette import GROUPS, RGB, clean

ROWS = (("hair", "头发 / 耳朵 / 尾巴"), ("eye_R", "她的右眼（原红色）"), ("eye_L", "她的左眼（原金色）"), ("clothes", "衣服"))
SWATCHES = {
    "hair": ("#ff9ec4", "#e0485a", "#f2c14e", "#4fb98a", "#4fb4e6", "#8a5a3c", "#f4f2fa", "#2a2a38"),
    "eye_R": ("#ff2a4d", "#ff7ab8", "#f0a020", "#35d07f", "#2fc4d0", "#35a0ff", "#9b5cff", "#8a93a8"),
    "clothes": ("#b03050", "#e07aa8", "#b8762a", "#1f8a5a", "#2f6fd0", "#6a3fc0", "#8a8fa0", "#202028"),
}
SWATCHES["eye_L"] = SWATCHES["eye_R"]
PRESETS = (
    ("原版", {}),
    ("樱花", {"hair": "#ff9ec4", "eye_R": "#ff7ab8", "eye_L": "#ff7ab8", "clothes": "#b03050"}),
    ("黑猫", {"hair": "#2a2a38", "eye_R": "#f0a020", "eye_L": "#f0a020", "clothes": "#202028"}),
    ("雪狐", {"hair": "#f4f2fa", "eye_R": "#35a0ff", "eye_L": "#35a0ff", "clothes": "#2f6fd0"}),
    ("金发", {"hair": "#f2c14e", "eye_R": "#35d07f", "eye_L": "#35d07f", "clothes": "#1f8a5a"}),
    ("RGB 炫彩", {g: RGB for g in GROUPS}),
)
RAINBOW = ("qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #ff5a6e,stop:0.25 #ffd24a,stop:0.5 #3fdc8a,"
           "stop:0.75 #3fa6ff,stop:1 #c45aff)")
QSS = """
QDialog { background-color: #1a162b; }
QLabel { color: #e4e0f0; background: transparent; }
QPushButton { background-color: #2f2747; color: #e4e0f0; border: 1px solid #4a3d70; border-radius: 6px; padding: 6px 10px; }
QPushButton:hover { border-color: #ff4e88; }
QPushButton:checked { border: 2px solid #ffffff; }
"""


class PaletteDialog(QDialog):
    """`preview(palette)` shows colours at once; `save(palette)` also remembers them."""

    def __init__(self, palette: dict, preview: Callable[[dict], None], save: Callable[[dict], None], parent=None):
        super().__init__(parent)
        self.setWindowTitle("哈Gemi 调色盘")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setStyleSheet(QSS)
        self.palette_now = clean(palette)
        self._preview, self._save = preview, save
        self._buttons = {}                    # (group, value) -> button; value "" = as drawn, "custom"
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)
        row = QHBoxLayout()
        for name, pal in PRESETS:
            b = QPushButton(name, self)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, pal=pal: self._set_all(pal))
            row.addWidget(b)
        root.addLayout(row)
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(10)
        for r, (group, title) in enumerate(ROWS):
            grid.addWidget(QLabel(title, self), r, 0)
            cells = [("", "原版", None)] + [(c, "", c) for c in SWATCHES[group]] + [("custom", "自选…", None), (RGB, "RGB", RAINBOW)]
            for i, (value, text, fill) in enumerate(cells):
                b = QPushButton(text, self)
                b.setCheckable(True)
                b.setAutoDefault(False)
                if fill:
                    b.setStyleSheet(f"QPushButton {{ background: {fill}; color: #ffffff; font-weight: bold; }}")
                    b.setFixedSize(52 if text else 30, 30)
                b.setToolTip(value if value.startswith("#") else "")
                b.clicked.connect(lambda _c=False, g=group, v=value: self._pick(g, v))
                self._buttons[(group, value)] = b
                grid.addWidget(b, r, i + 1)
        root.addLayout(grid)
        tip = QLabel("点一下立刻生效并保存。仅「实时 Live2D」立绘支持；背包飞行和蜷着睡还是原来的颜色。", self)
        tip.setStyleSheet("color: #8c82a0;")
        root.addWidget(tip)
        self._mark()

    def _mark(self):
        for group, _ in ROWS:
            cur = self.palette_now.get(group, "")
            if (group, cur) not in self._buttons:
                cur = "custom"
            for (g, v), b in self._buttons.items():
                if g == group:
                    b.setChecked(v == cur)

    def _commit(self):
        self._mark()
        self._save(dict(self.palette_now))

    def _set_all(self, pal: dict):
        self.palette_now = clean(pal)
        self._commit()

    def _pick(self, group: str, value: str):
        if value == "custom":
            self._pick_custom(group)
            return
        self.palette_now = clean({**self.palette_now, group: value})
        self._commit()

    def _pick_custom(self, group: str):
        before = dict(self.palette_now)
        cur = before.get(group, "")
        dlg = QColorDialog(QColor(cur if cur.startswith("#") else SWATCHES[group][0]), self)
        dlg.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog, True)   # live preview needs Qt's own
        dlg.setWindowTitle("自选颜色")
        dlg.currentColorChanged.connect(lambda c: self._preview(clean({**before, group: c.name()})))
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.palette_now = clean({**before, group: dlg.currentColor().name()})
            self._commit()
        else:
            self._preview(before)
            self._mark()
