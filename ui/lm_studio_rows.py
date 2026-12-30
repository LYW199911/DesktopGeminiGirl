"""The rows for LM Studio on the settings page 「AI 模型」 (brain/lm_studio.py does the work)."""
from __future__ import annotations

import threading
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from brain import lm_studio
from lang import sentences, tr
from .settings_kit import Card, Switch, button

DOWNLOAD = "https://lmstudio.ai/download"
GOOD, BAD = "#7ee2a8", "#ff9c9c"


class LmStudioRows(QObject):
    _told = pyqtSignal(str, str, bool)          # hint, its colour, whether a click is done

    def __init__(self, card: Card, url: Callable[[], str], model: Callable[[], str], saved_model: Callable[[], str],
                 open_url: Callable[[str], None], parent=None):
        super().__init__(parent)
        self.url, self.model, self.saved_model = url, model, saved_model
        self.busy = False
        self.btn_load, self.btn_unload = button("启动并加载", self.load), button("卸载", self.unload)
        self.btn_get = button("去官网下载", lambda: open_url(DOWNLOAD), DOWNLOAD)
        self.row = card.row("LM Studio", self.btn_get, self.btn_load, self.btn_unload)
        self._offer()
        self.chk_auto = Switch()
        self.row_auto = card.row("开桌宠时自动加载", self.chk_auto, hint="模型会一直占着显存，打游戏前可以点「卸载」。")
        self._told.connect(self._show)

    def set_visible(self, on: bool):
        self.row.setVisible(on)
        self.row_auto.setVisible(on)

    def _offer(self) -> bool:
        """Its own page instead of the buttons while it is not on this computer."""
        here = bool(lm_studio.find())
        self.btn_get.setVisible(not here)
        self.btn_load.setVisible(here)
        self.btn_unload.setVisible(here)
        return here

    def look(self):
        """What it is doing now."""
        if self.busy or self.row.isHidden():
            return
        if not self._offer():
            self.row.set_hint("这台电脑上还没有。装好后先打开它一次，再回到这里。")
            return
        url, model = self.url(), self.model()

        def worker():
            now = lm_studio.state(url)
            if model in now.loaded:
                self._told.emit(tr("{model} 已经加载好了。", model=model), GOOD, False)
            else:
                self._told.emit(tr("服务开着，模型还没加载。") if now.running else tr("还没启动。"), "", False)
        threading.Thread(target=worker, daemon=True).start()

    def load(self):
        url, model, saved = self.url(), self.model(), self.saved_model()

        def work():
            ok, said = lm_studio.load(model, url, instead_of=saved)
            return ok, sentences(said, tr("点「保存」后她就换成它。") if ok and model != saved else "")
        self._work(tr("正在启动并加载，大概要十几秒到一分钟…"), work)

    def unload(self):
        url, models = self.url(), (self.model(), self.saved_model())
        self._work(tr("正在卸载…"), lambda: lm_studio.unload(models, url))

    def _work(self, meanwhile: str, work: Callable):
        if self.busy:
            return
        self.busy = True
        self.btn_load.setEnabled(False)
        self.btn_unload.setEnabled(False)
        self.row.set_hint(meanwhile)

        def worker():
            try:
                ok, said = work()
            except Exception as e:              # the buttons must come back
                ok, said = False, tr("出错了：{e}", e=e)
            self._told.emit(said, GOOD if ok else BAD, True)
        threading.Thread(target=worker, daemon=True).start()

    def _show(self, text: str, color: str, done: bool):
        if self.busy and not done:
            return
        self.busy = False
        self.btn_load.setEnabled(True)
        self.btn_unload.setEnabled(True)
        self.row.set_hint(text, color)
