"""The card 「缓存」 on the settings page 「AI 模型」 (brain/agy_cache.py does the work). What is done here is done at once."""
from __future__ import annotations

import os
import threading
from typing import Callable

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QMessageBox

from brain import agy_cache
from .settings_kit import Card, Switch, button

GOOD, BAD = "#7ee2a8", "#ff9c9c"
WARNING = "找不回来。\n\n她不会再读这些旧记录。你自己用 Antigravity 的对话、她的记忆和设置都不动。"


class CacheRows(QObject):
    _told = pyqtSignal(str, str, bool)          # hint, its colour, whether the work is done

    def __init__(self, config, agy: Callable[[], str], parent=None):
        super().__init__(parent)
        self.config, self.agy, self.window = config, agy, parent
        self.busy = False
        self.card = Card("缓存")
        self.btn_open, self.btn_clear = button("查看", self.open, "打开它们所在的文件夹"), button("清理…", self.clear)
        self.row = self.card.row("Antigravity 留下的对话和截图", self.btn_open, self.btn_clear)
        self.chk_auto = Switch()
        self.card.row("自动清理", self.chk_auto, hint="她空闲时每半小时删一次，玩全屏游戏时等着。她的记忆不受影响。")
        self.chk_auto.clicked.connect(self.auto)
        self._told.connect(self._show)

    def _show(self, text: str, color: str, done: bool):
        if self.busy and not done:
            return                              # (counted before the work began)
        self.busy = False
        self.btn_clear.setEnabled(True)
        self.row.set_hint(text, color)

    def look(self):
        """How much there is."""
        self.card.setVisible(os.path.isdir(agy_cache._talks_dir()))
        self.chk_auto.setChecked(bool(self.config.get("cache_autoclear", False)))
        if self.busy or self.card.isHidden():
            return
        self.row.set_hint("正在数…")
        threading.Thread(target=lambda: self._tell(self._count()), daemon=True).start()

    def _tell(self, text: str, color: str = "", done: bool = False):
        try:
            self._told.emit(text, color, done)
        except RuntimeError:                    # the window is gone
            pass

    @staticmethod
    def _count() -> str:
        s = agy_cache.measure()
        return f"共 {agy_cache.words(s.bytes)}：{s.talks} 段对话、{s.pictures} 张截图。" if s.talks else "很干净，没有旧记录。"

    def _sure(self, title: str, text: str) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(self.window, title, text + WARNING, yes | no, no) == yes

    def open(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(agy_cache._brain()))

    def auto(self, on: bool):
        if on and not self._sure("自动清理", "以后自动删掉哈Gemi 用 Antigravity 说话时留下的对话和截图，现在已有的也会删，"):
            return self.chk_auto.setChecked(False)
        self.config.save({"cache_autoclear": on})

    def clear(self):
        if not self._sure("清理缓存", "删掉哈Gemi 用 Antigravity 说话时留下的全部对话和截图，"):
            return
        self.busy = True
        self.btn_clear.setEnabled(False)
        self.row.set_hint("正在清理…")

        def run():
            if not agy_cache.busy.acquire(timeout=2):
                return self._tell("正在自动清理，等一会儿再看。", BAD, True)
            try:
                text, color = f"清理好了，腾出 {agy_cache.words(agy_cache.clear(self.agy()))}。刚说过的话十分钟后才能清。", GOOD
            except OSError as e:
                text, color = f"没清完：{e.strerror or e}", BAD
            finally:
                agy_cache.busy.release()
            self._tell(text, color, True)
        threading.Thread(target=run, daemon=True).start()
