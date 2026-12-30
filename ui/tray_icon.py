import os
from PyQt6.QtWidgets import QSystemTrayIcon, QMenu
from PyQt6.QtGui import QIcon, QAction
from PyQt6.QtCore import pyqtSignal
from lang import styled, tr

class DesktopPetTray(QSystemTrayIcon):
    open_settings = pyqtSignal()
    open_update_dialog = pyqtSignal()
    call_back = pyqtSignal()
    toggle_voice_only = pyqtSignal()
    toggle_tts = pyqtSignal()
    ask_picture = pyqtSignal()
    see_picture = pyqtSignal()
    toggle_sleep_mode = pyqtSignal()
    toggle_click_through = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, icon_path: str, parent=None):
        super().__init__(parent)
        if os.path.exists(icon_path):
            self.setIcon(QIcon(icon_path))
        else:
            self.setIcon(QIcon.fromTheme("applications-games"))

        # Double-click handler
        self.activated.connect(self._on_activated)

        # Create menu
        menu = self.menu = QMenu()
        self._entries = []                      # (entry, its Chinese text)

        def entry(text: str) -> QAction:
            a = QAction(self)
            self._entries.append((a, text))
            return a
        self._qss = """
            QMenu {
                background-color: rgba(30, 25, 45, 245);
                color: #ffffff;
                border: 1px solid #ff4e88;
                border-radius: 8px;
                padding: 6px;
                font-family: "Microsoft YaHei";
            }
            QMenu::item {
                padding: 6px 18px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #ff4e88;
                color: #ffffff;
            }
        """

        act_picture = entry("定住画面问她")
        act_picture.triggered.connect(self.ask_picture.emit)
        menu.addAction(act_picture)

        self.act_seen = entry("看她标的图")
        self.act_seen.triggered.connect(lambda _checked=False: self.see_picture.emit())
        self.act_seen.setVisible(False)
        menu.addAction(self.act_seen)

        menu.addSeparator()

        self.stepped_back = lambda: False       # the controller puts the live states here
        self.act_back = entry("叫她回来（全屏时也显示）")
        self.act_back.triggered.connect(self.call_back.emit)
        self.act_back.setVisible(False)
        menu.aboutToShow.connect(lambda: self.act_back.setVisible(bool(self.stepped_back())))
        menu.addAction(self.act_back)

        self.voice_only = lambda: False
        self.act_voice_only = entry("只听声音（藏起立绘和气泡）")
        self.act_voice_only.setCheckable(True)
        self.act_voice_only.triggered.connect(self.toggle_voice_only.emit)
        menu.aboutToShow.connect(lambda: self.act_voice_only.setChecked(bool(self.voice_only())))
        menu.addAction(self.act_voice_only)

        self.act_through = entry("鼠标穿透（点不到她）")
        self.act_through.setCheckable(True)
        self.act_through.triggered.connect(self.toggle_click_through.emit)
        menu.addAction(self.act_through)

        self.tts_on = lambda: True
        self.act_tts = entry("语音播报 (Ctrl+F10)")
        self.act_tts.setCheckable(True)
        self.act_tts.triggered.connect(self.toggle_tts.emit)
        menu.aboutToShow.connect(lambda: self.act_tts.setChecked(bool(self.tts_on())))
        menu.addAction(self.act_tts)

        self.act_sleep = entry("睡眠模式 (关闭立绘与感知)")
        self.act_sleep.setCheckable(True)
        self.act_sleep.triggered.connect(self.toggle_sleep_mode.emit)
        menu.addAction(self.act_sleep)

        menu.addSeparator()

        act_update = entry("检查更新…")
        act_update.triggered.connect(self.open_update_dialog.emit)
        menu.addAction(act_update)

        act_settings = entry("设置中心")
        act_settings.triggered.connect(self.open_settings.emit)
        menu.addAction(act_settings)

        act_quit = entry("退出程序")
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(act_quit)

        self.setContextMenu(menu)
        self.write_labels()
        self.show()

    def write_labels(self):
        """In the language in use."""
        self.menu.setStyleSheet(styled(self._qss))
        for a, text in self._entries:
            a.setText(tr(text))
        self.set_sleep_state(self.act_sleep.isChecked())

    def set_sleep_state(self, is_sleeping: bool):
        self.act_sleep.setChecked(is_sleeping)
        if is_sleeping:
            self.act_sleep.setText(tr("唤醒哈Gemi (退出睡眠模式)"))
            self.setToolTip(tr("哈Gemi · 睡眠模式中\n右键托盘图标可随时唤醒"))
        else:
            self.act_sleep.setText(tr("睡眠模式 (关闭立绘与感知)"))
            self.setToolTip(tr("Gemini 赛博猫娘 · 哈Gemi\n双击打开设置中心"))

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.open_settings.emit()
