"""The card 「缓存」 on the settings page 「AI 模型」 (brain/agy_cache.py does the work). What is done here is done at once."""
from __future__ import annotations

import os
import threading
import time
import zipfile
from typing import Callable

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from brain import agy_cache
from lang import sentences, tr
from .settings_kit import Card, button

GOOD, BAD = "#7ee2a8", "#ff9c9c"


class CacheRows(QObject):
    _told = pyqtSignal(str, str, bool)          # hint, its colour, whether the work is done

    def __init__(self, config, agy: Callable[[], str], parent=None):
        super().__init__(parent)
        self.config, self.agy, self.window = config, agy, parent
        self.busy, self._counted = False, ""
        self.card = Card("缓存")
        self.btn_export, self.btn_clear = button("导出…", self.export, "打成一个压缩包，原来的不动"), button("清理…", self.clear)
        self.row = self.card.row("Antigravity 留下的对话和截图", self.btn_export, self.btn_clear)
        self.btn_open, self.btn_move = button("打开", self.open), button("换位置…", self.move)
        self.row_place = self.card.row("存放位置", self.btn_open, self.btn_move)
        self._told.connect(self._show)
        self._show_place()

    def _root(self) -> str:
        return str(self.config.get("cache_dir", "") or "")

    def _show_place(self):
        root = self._root()
        self.row_place.set_hint(tr("{root}\n今天的先留在原处，过一天自动搬过去。", root=root) if agy_cache.there(root) else
                                tr("现在找不到 {root}，新的先留在原处。", root=root) if root else
                                "不管桌宠装在哪，Antigravity 都存在系统盘的用户文件夹里。换个位置，旧的会一起搬走，对话会压缩。")

    def _show(self, text: str, color: str, done: bool):
        if done:
            self.busy = False
            self._show_place()
        elif self.busy and not color and text == self._counted:
            return                              # (counted before the work began)
        for b in (self.btn_export, self.btn_clear, self.btn_move):
            b.setEnabled(not self.busy)
        self.row.set_hint(text, color)

    def look(self):
        """How much there is."""
        self.card.setVisible(bool(self._root()) or os.path.isdir(agy_cache._talks_dir()))
        if self.busy or self.card.isHidden():
            return
        self._show_place()
        self.row.set_hint("正在数…")
        root = self._root()

        def count():
            self._counted = self._count(root)
            self._tell(self._counted)
        threading.Thread(target=count, daemon=True).start()

    def _tell(self, text: str, color: str = "", done: bool = False):
        try:
            self._told.emit(text, color, done)
        except RuntimeError:                    # the window is gone
            pass

    @staticmethod
    def _count(root: str) -> str:
        s = agy_cache.measure(root)
        if not s.here and not s.moved:
            return tr("共 0 MB，很干净。")
        return sentences(tr("共 {size}：{talks} 段对话、{pictures} 张截图。", size=agy_cache.words(s.here + s.moved), talks=s.talks, pictures=s.pictures),
                         tr("还在原处的 {here}，搬走的 {moved}。", here=agy_cache.words(s.here), moved=agy_cache.words(s.moved)) if root else "")

    def _work(self, doing: str, job: Callable, after: Callable[[int], str]):
        """job(progress) in a thread, then after(its result) is shown."""
        self.busy = True
        self._show(doing + "…", "", False)
        last = [0.0]

        def progress(i: int, n: int):
            if time.monotonic() - last[0] > 0.3:
                last[0] = time.monotonic()
                self._tell(f"{doing} {i} / {n}")

        def run():
            if not agy_cache.busy.acquire(timeout=2):
                return self._tell(tr("正在自动搬缓存，等一会儿再点。"), BAD, True)
            try:
                text, color = after(job(progress)), GOOD
            except agy_cache.Trouble as e:
                text, color = tr(str(e)), BAD
            except (OSError, zipfile.BadZipFile) as e:
                text, color = tr("没做完，没处理的都还在原处：{why}", why=getattr(e, 'strerror', None) or e), BAD
            finally:
                agy_cache.busy.release()
            self._tell(text, color, True)
        threading.Thread(target=run, daemon=True).start()

    def move(self):
        old = self._root()
        folder = QFileDialog.getExistingDirectory(self.window, tr("缓存放到哪个文件夹"), os.path.dirname(old) if old else "")
        if not folder:
            return
        try:
            root = agy_cache.place(folder)
        except agy_cache.Trouble as e:
            return self.row_place.set_hint(str(e), BAD)

        self._work(tr("正在搬"), lambda progress: agy_cache.move(self.agy(), root, progress=progress, old=old,
                                                          settled=lambda: self.config.save({"cache_dir": root})),
                   lambda freed: tr("搬好了，原处腾出 {size}。{count}", size=agy_cache.words(freed), count=self._count(root)))

    def open(self):
        root = self._root()
        QDesktopServices.openUrl(QUrl.fromLocalFile(root if root and os.path.isdir(root) else agy_cache._brain()))

    def export(self):
        path, _ = QFileDialog.getSaveFileName(self.window, tr("导出缓存"), tr("哈Gemi缓存_{day}.zip", day=time.strftime('%Y-%m-%d')), tr("压缩包 (*.zip)"))
        if path:
            root = self._root()
            self._work(tr("正在导出"), lambda progress: agy_cache.export(path, root, progress),
                       lambda size: tr("导出好了，{size}。原来的还在。", size=agy_cache.words(size)))

    def clear(self):
        yes = QMessageBox.question(self.window, tr("清理缓存"), tr("删掉哈Gemi 用 Antigravity 说话时留下的全部对话和截图，搬走的也一起删，找不回来。\n\n"
                                   "你自己用 Antigravity 的对话、她的记忆和设置都不动。"),
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if yes == QMessageBox.StandardButton.Yes:
            root = self._root()
            self._work(tr("正在清理"), lambda _progress: agy_cache.clear(self.agy(), root),
                       lambda freed: tr("清理好了，腾出 {size}。", size=agy_cache.words(freed)))
