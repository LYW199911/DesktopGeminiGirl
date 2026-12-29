"""The row for the speech model on the settings page (perception/voice_model.py does the work)."""
from __future__ import annotations

import os
import threading
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from lang import tr
from perception import voice_model
from .lm_studio_rows import BAD, GOOD
from .settings_kit import Card, button

MB = 1_000_000
MISSING = "还没下载，约 {mb} MB，存到桌宠自己的文件夹里。也可以点「手动下载」，把 model.int8.onnx 和 tokens.txt 放进「文件夹」。"


class VoiceModelRow(QObject):
    _progress = pyqtSignal(int)                 # MB so far
    _finished = pyqtSignal(str)                 # what went wrong, or ""

    def __init__(self, card: Card, open_url: Callable[[str], None], parent=None):
        super().__init__(parent)
        self._stop = None                       # the Event that ends the running download
        self.btn_download = button("下载", self._click)
        self.btn_page = button("手动下载", lambda: open_url(voice_model.PAGE), "在浏览器里打开模型的网页")
        self.btn_folder = button("文件夹", self._open_folder, "模型放在这里")
        self.row = card.row("语音模型", self.btn_download, self.btn_page, self.btn_folder)
        self._open_url = open_url
        self._progress.connect(self._show_progress)
        self._finished.connect(self._show_end)
        self.look()

    def set_visible(self, on: bool):
        self.row.setVisible(on)

    def look(self):
        """Whether it is there now."""
        if self._stop:
            return
        there = voice_model.ready()
        self.btn_download.setText(tr("下载"))
        self.btn_download.setEnabled(True)
        self.btn_download.setVisible(not there)
        self.btn_page.setVisible(not there)
        self.row.set_hint("SenseVoiceSmall 已经下载好了。" if there else tr(MISSING, mb=voice_model.TOTAL // MB), GOOD if there else "")

    def _open_folder(self):
        os.makedirs(voice_model.FOLDER, exist_ok=True)
        from PyQt6.QtCore import QUrl
        self._open_url(QUrl.fromLocalFile(voice_model.FOLDER).toString())

    def _click(self):
        if self._stop:
            self._stop.set()
            self.btn_download.setEnabled(False)
            return
        stop = self._stop = threading.Event()
        self.btn_download.setText(tr("取消"))
        self._show_progress(0)

        def worker():
            shown = [-1]

            def progress(done: int):
                if done // MB != shown[0]:
                    shown[0] = done // MB
                    self._progress.emit(shown[0])
            try:
                voice_model.download(progress, stop)
                self._finished.emit("")
            except voice_model.Stopped:
                self._finished.emit(tr("已经取消，下次点「下载」会接着下。"))
            except Exception as e:              # the button must come back
                self._finished.emit(tr("没下载成功（{name}）。再点一次会接着下，也可以手动下载。", name=type(e).__name__))
        threading.Thread(target=worker, daemon=True).start()

    def _show_progress(self, mb: int):
        if self._stop:
            self.row.set_hint(tr("正在下载… {mb} / {total} MB", mb=mb, total=voice_model.TOTAL // MB))

    def _show_end(self, problem: str):
        self._stop = None
        self.look()
        if problem:
            self.row.set_hint(problem, BAD)
