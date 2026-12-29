"""外观 →「第二只桌宠」: whether there is one, her name, look, size and character (ui/second_pet.py)."""
from __future__ import annotations

import os
import time

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QImage, QImageReader, QPixmap
from PyQt6.QtWidgets import QFileDialog, QLabel, QLineEdit, QMessageBox

from brain import pet_duo
from lang import tr
from . import second_pet
from .img_utils import remove_white_background
from .palette_dialog import PRESETS
from .settings_kit import Card, Combo, Switch, button

HIGHEST = 1000                  # px; more is never seen and only takes memory


def white_corners(img: QImage) -> bool:
    """A picture on white paper, without transparency."""
    w, h = img.width() - 1, img.height() - 1
    corners = [img.pixelColor(x, y) for x, y in ((0, 0), (w, 0), (0, h), (w, h))]
    return all(c.alpha() > 250 and min(c.red(), c.green(), c.blue()) > 240 for c in corners)


def take_picture(path: str, ask_white) -> str:
    """Copies the user's picture into her folder, not larger than needed. Returns the file's name, "" if it cannot be read.
    ask_white: called if the background is white; true if it should become transparent."""
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > HIGHEST:
        reader.setScaledSize(size.scaled(QSize(HIGHEST, HIGHEST), Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    if img.isNull():
        return ""
    if max(img.width(), img.height()) > HIGHEST:
        img = img.scaled(HIGHEST, HIGHEST, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    os.makedirs(second_pet.PICTURES, exist_ok=True)
    name = f"pet_{int(time.time() * 1000)}.png"
    out = os.path.join(second_pet.PICTURES, name)
    if not img.save(out, "PNG"):
        return ""
    if white_corners(img) and ask_white():
        remove_white_background(out, out, tolerance=22)
    return name


class SecondPetCard(Card):
    def __init__(self, config_mgr):
        super().__init__("第二只桌宠")
        self.config_mgr = config_mgr
        self._palette, self._file = {}, ""
        self.chk_on = Switch()
        self.chk_on.toggled.connect(self._fit)
        self.row("再养一只", self.chk_on, hint="和她作伴，性格不一样：会接她的话、斗嘴、并排坐着。你叫名字，就由被叫到的来回答。内存只多几十 MB。")
        self.input_name = QLineEdit()
        self.input_name.setMaxLength(12)
        self.input_name.setPlaceholderText(tr(pet_duo.NAME))
        self.combo_look = Combo(("同款立绘，换个颜色", "rig"), ("自己选一张图片", "picture"))
        self.combo_look.currentIndexChanged.connect(self._fit)
        self.combo_color = Combo(*((name, i) for i, (name, _) in enumerate(PRESETS)), ("自己调的颜色", -1))
        self.combo_character = Combo(*((c.title, key) for key, c in pet_duo.CHARACTERS.items()))
        self.combo_character.currentIndexChanged.connect(self._fit)
        self.input_about = QLineEdit()
        self.input_about.setMaxLength(pet_duo.ABOUT_CHARS)
        self.input_about.setPlaceholderText(tr("比如：说话文绉绉的老学究，爱引用古诗，看不惯熬夜"))
        self.combo_talk = Combo(*((t[0], key) for key, t in pet_duo.TALK.items()))
        self.lbl_picture = QLabel()
        self.lbl_picture.setFixedHeight(110)
        self.lbl_picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_picture.setStyleSheet("background-color: #161126; border-radius: 8px;")
        self.rows_on = [self.row("她的名字", self.input_name),
                        self.row("她的性格", self.combo_character, hint="呼吸、眨眼、晃动的快慢也跟着性格走。")]
        self.row_about = self.row("写她的性格", self.input_about)
        self.rows_on.append(self.row("她的话", self.combo_talk, hint="接话是和主桌宠的话一起写出来的，几乎不多花额度；她们自己聊天、你单独找她说话时，才会多问一次 AI。"))
        self.slider_size, row = self.slider("她的大小", second_pet.SMALLEST, second_pet.LARGEST, lambda v: tr("一样大") if v == 100 else f"{v}%")
        self.rows_on += [row, self.row("她的样子", self.combo_look)]
        self.row_color = self.row("颜色", self.combo_color, hint="右键点她，能细调头发、瞳色和衣服。")
        self.row_picture = self.row("图片", self.lbl_picture, button("选择…", self._choose), hint="PNG、JPG、WebP。白色背景可以去掉。")
        self._fit()

    def _fit(self, *_):
        on, picture = self.chk_on.isChecked(), self.combo_look.currentData() == "picture"
        for row, show in [(r, on) for r in self.rows_on] + [(self.row_color, on and not picture), (self.row_picture, on and picture),
                                                              (self.row_about, on and self.combo_character.currentData() == "custom")]:
            row.setVisible(show)

    def load(self, cfg):
        self.chk_on.setChecked(bool(cfg.get("second_pet_enabled", False)))
        self.input_name.setText(str(cfg.get("second_pet_name", "") or ""))
        self.combo_look.setCurrentIndex(1 if cfg.get("second_pet_look") == "picture" else 0)
        for combo, key, usual in ((self.combo_character, "second_pet_character", pet_duo.DEFAULT_CHARACTER),
                                  (self.combo_talk, "second_pet_talk", pet_duo.DEFAULT_TALK)):
            i = combo.findData(cfg.get(key, usual))
            combo.setCurrentIndex(i if i >= 0 else combo.findData(usual))
        self.input_about.setText(str(cfg.get("second_pet_character_text", "") or ""))
        self.slider_size.setValue(int(cfg.get("second_pet_size", 100) or 100))
        self._palette = dict(cfg.get("second_pet_palette") or {})
        self.combo_color.setCurrentIndex(next((i for i, (_, p) in enumerate(PRESETS) if p == self._palette), len(PRESETS)))
        self._show(str(cfg.get("second_pet_picture", "") or ""))
        self._fit()

    def values(self) -> dict:
        i = self.combo_color.currentData()
        return {"second_pet_enabled": self.chk_on.isChecked(), "second_pet_name": self.input_name.text().strip(),
                "second_pet_character": self.combo_character.currentData(), "second_pet_character_text": self.input_about.text().strip(),
                "second_pet_talk": self.combo_talk.currentData(), "second_pet_size": self.slider_size.value(),
                "second_pet_look": self.combo_look.currentData(), "second_pet_picture": self._file,
                "second_pet_palette": dict(self._palette if i < 0 else PRESETS[i][1])}

    def _show(self, name: str):
        self._file = name
        pm = QPixmap(os.path.join(second_pet.PICTURES, name)) if name else QPixmap()
        if pm.isNull():
            self.lbl_picture.setText(tr("还没有选"))
        else:
            self.lbl_picture.setPixmap(pm.scaled(260, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("选择她的图片"), "", tr("图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)"))
        if not path:
            return
        yes = QMessageBox.StandardButton.Yes
        name = take_picture(path, lambda: QMessageBox.question(
            self, tr("白色背景"), tr("这张图片的背景是白色的，要去掉吗？"), yes | QMessageBox.StandardButton.No, yes) == yes)
        if not name:
            QMessageBox.warning(self, tr("打不开"), tr("这张图片打不开，换一张试试。"))
            return
        self._show(name)
