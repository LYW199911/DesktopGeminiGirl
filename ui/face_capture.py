"""Right-click menu 「面部捕捉」: her face follows the user's (perception/face_track.py). Off at every start."""
from __future__ import annotations

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QInputDialog, QLineEdit

from lang import tr
from perception.face_track import FaceTracker, mobile_data, valid_address

HOW = ("手机和电脑连同一个 Wi-Fi，然后在手机上：\n\n"
       "iPhone：打开 VTube Studio，在设置里打开「3rd Party PC Clients」，那里会显示手机的 IP 地址。\n"
       "　　　　如果显示的是 192.0.0.2，那是流量的地址，不能用：到 iPhone 的 设置 → 无线局域网 → 已连接的 Wi-Fi 右边的圆圈 i 里看「IP 地址」。\n"
       "安卓：打开 MeowFace，它的画面上会显示 IP 地址。\n\n"
       "手机只把表情的数值发给这台电脑，不传画面。第一次用时，如果 Windows 防火墙询问，请点「允许」。\n"
       "连不上就看右键「互动」→「面部捕捉」里的「使用教程」。\n\n"
       "手机的 IP 地址（例如 192.168.1.23）：")
SILENT = 8.0                # s without an answer until she says so


class FaceCapture:
    def __init__(self, pet):
        self.pet = pet
        self.tracker = None
        self.guide = None
        self._told = None           # what she has said about the connection

    @property
    def on(self) -> bool:
        return self.tracker is not None

    def face(self):
        """The user's face now, or None. Called on every frame."""
        t = self.tracker
        if t is None:
            return None
        face = t.current()
        seat = getattr(self.pet, "_sit_state", None)
        if face is not None and seat and self.pet._rig._view == "side":
            seat["until"] = 0.0         # her face moves with the user's only while she faces them: up she gets
        if face is not None and self._told != "face":
            self._told = "face"
            self.pet.show_critique("看到你啦喵！先正对手机、放松表情，歪了就右键点「回正」~", duration_ms=6000)
        elif self._told != "silent" and t.silent_for() > SILENT:
            self._told = "silent"
            self.pet.show_critique("收不到手机的数据喵…看看手机上的应用开着没有、是不是同一个 Wi-Fi、IP 地址对不对，还有防火墙有没有放行~ 右键「互动」→「面部捕捉」里有使用教程",
                                   duration_ms=12000)
        return face

    def fill(self, menu):
        """Adds the submenu."""
        sub = menu.addMenu(tr("面部捕捉（实验功能）"))

        def add(title, slot, enabled=True):
            a = QAction(title, sub)
            a.triggered.connect(lambda _checked=False: slot())
            a.setEnabled(enabled)
            sub.addAction(a)
        add(tr("停止") if self.on else tr("开始"), self.toggle)
        add(tr("回正（把现在的姿势当作正面）"), self.recenter, self.on)
        mirror = QAction(tr("镜像（像照镜子一样）"), sub)
        mirror.setCheckable(True)
        mirror.setChecked(bool(self.pet.config_mgr.get("face_capture_mirror", True)))
        mirror.triggered.connect(self.set_mirror)
        sub.addAction(mirror)
        add(tr("手机的 IP 地址…"), self.ask_address)
        sub.addSeparator()
        add(tr("使用教程…"), self.open_guide)

    def open_guide(self):
        from .face_guide import FaceGuide
        self.guide = FaceGuide()
        self.guide.show()
        self.guide.raise_()

    def toggle(self):
        if self.on:
            self.stop()
            self.pet.show_critique("面捕关掉啦，本喵的脸还给本喵~", duration_ms=4000)
            return
        if not self.pet._rig_active_style():
            self.pet.show_critique("面捕要先在 设置中心 →「外观」→「立绘」里选「Live2D 实时」喵~", duration_ms=7000)
            return
        if valid_address(str(self.pet.config_mgr.get("face_capture_ip", "") or "")) or self.ask_address():
            self.start()

    def start(self):
        self.stop()
        cfg = self.pet.config_mgr
        self._told = None
        try:
            self.tracker = FaceTracker(valid_address(str(cfg.get("face_capture_ip", ""))), bool(cfg.get("face_capture_mirror", True)))
        except OSError as e:
            self.pet.show_critique(f"面捕没开起来喵：{e}", duration_ms=8000)
            return
        self.pet.show_critique("正在找你的手机喵…", duration_ms=4000)

    def stop(self):
        t, self.tracker = self.tracker, None
        if t is not None:
            t.stop()

    def recenter(self):
        if self.tracker is not None:
            self.tracker.map.recenter()

    def set_mirror(self, on: bool):
        self.pet.config_mgr.save({"face_capture_mirror": bool(on)})
        if self.tracker is not None:
            self.tracker.map.mirror = bool(on)

    def ask_address(self) -> bool:
        text = str(self.pet.config_mgr.get("face_capture_ip", "") or "")
        while True:
            text, ok = QInputDialog.getText(None, "面部捕捉", HOW, QLineEdit.EchoMode.Normal, text)
            if not ok:
                return False
            address = valid_address(text)
            if address:
                break
            self.pet.show_critique("这是手机流量的地址，连不过去喵！到 iPhone 的 设置 → 无线局域网 → 已连接的 Wi-Fi 里看「IP 地址」~" if mobile_data(text)
                                   else "这个不像家里 Wi-Fi 的 IP 地址喵，一般是 192.168 开头的四段数字~", duration_ms=9000)
        self.pet.config_mgr.save({"face_capture_ip": address})
        if self.on:
            self.start()
        return True
