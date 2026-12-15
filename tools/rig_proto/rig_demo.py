"""
Stand-alone demo of the native Qt layered-part renderer (ui/live2d_rig.py).

    python tools/rig_proto/rig_demo.py                 # transparent desktop window
    python tools/rig_proto/rig_demo.py --snapshot out  # render test poses to PNG and exit
    python tools/rig_proto/rig_demo.py --auto --mem 5 --quit-after 60   # unattended RAM/CPU test

Window controls: move the mouse (eyes + head follow), left-drag to move (hair/tail swing),
click the head to pat, right-click for the menu (talk test, turn around, fps, quit).
"""
import argparse
import ctypes
import math
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QColor, QCursor, QImage, QPainter, QTransform  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu, QWidget  # noqa: E402

from ui.live2d_rig import CHAR_BOX, HagemiRig  # noqa: E402


def process_memory_mb():
    if sys.platform != "win32":
        return 0.0, 0.0

    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t)]
    k32 = ctypes.WinDLL("kernel32")
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    k32.K32GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return pmc.WorkingSetSize / 2**20, pmc.PrivateUsage / 2**20


def base_transform(w, h, margin, mirror):
    """Map the rig's character box into a w x h widget (feet on the bottom edge)."""
    s = (h - margin * 2) / CHAR_BOX.height()
    t = QTransform()
    if mirror:
        t.translate(w, 0)
        t.scale(-1, 1)
    t.translate(w / 2.0, h - margin)
    t.scale(s, s)
    t.translate(-CHAR_BOX.center().x(), -CHAR_BOX.bottom())
    return t, s


class RigWindow(QWidget):
    def __init__(self, char_height, fps, auto=False):
        super().__init__()
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.margin = 6
        w = int(char_height * CHAR_BOX.width() / CHAR_BOX.height()) + self.margin * 2
        self.resize(w, char_height + self.margin * 2)
        self.rig = HagemiRig()
        self.auto = auto
        self.talking = False
        self._syll_t = 0.0
        self._drag = None
        self._press = None
        self._last_pos = None
        self._last = time.perf_counter()
        self.frames = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.set_fps(fps)

    def set_fps(self, fps):
        self.fps = fps
        self.timer.start(int(1000 / fps))

    def _base(self):
        return base_transform(self.width(), self.height(), self.margin, self.rig.facing_left)

    def _eye_global(self):
        t, _ = self._base()
        c = self.rig.rig["eyeLCenter"]
        r = self.rig.rig["eyeRCenter"]
        p = t.map(QPointF((c[0] + r[0]) / 2, (c[1] + r[1]) / 2))
        return self.mapToGlobal(p.toPoint())

    def tick(self):
        now = time.perf_counter()
        dt = now - self._last
        self._last = now

        if self.auto:  # synthetic cursor orbiting the pet
            a = now * 0.9
            gx, gy = 0.85 * math.cos(a), 0.6 * math.sin(a * 1.3)
            if int(now) % 7 == 0 and not self.rig._pat_t >= 0:
                self.rig.pat()
            self.talking = int(now / 4) % 2 == 1
        else:
            eye = self._eye_global()
            cur = QCursor.pos()
            dx, dy = cur.x() - eye.x(), eye.y() - cur.y()
            gx = dx / (abs(dx) + 260.0)
            gy = dy / (abs(dy) + 200.0)
            gx, gy = max(-1, min(1, gx * 1.15)), max(-1, min(1, gy * 1.15))
            if self._drag is not None:
                gx, gy = 0.0, 0.0
        self.rig.gaze_target = (gx, gy)

        if self.talking:
            self._syll_t -= dt
            if self._syll_t <= 0:
                self._syll_t = random.uniform(0.09, 0.2)
                self.rig.talk_level = random.choice((0.0, 0.35, 0.6, 0.9, 1.0))
        else:
            self.rig.talk_level = 0.0

        pos = self.pos()
        if self._last_pos is not None and dt > 0:
            vx = (pos.x() - self._last_pos.x()) / dt
            vy = (pos.y() - self._last_pos.y()) / dt
            if vx or vy:
                self.rig.bump(vx * dt * 60, vy * dt * 60)
        self._last_pos = pos

        self.rig.step(dt)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        t, s = self._base()
        self.rig.prepare(s * self.devicePixelRatioF())
        self.rig.paint(p, t)
        p.end()
        self.frames += 1

    # --- input ---
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.globalPosition().toPoint()
            self._drag = None
            self._origin = self.pos()

    def mouseMoveEvent(self, e):
        if self._press is not None:
            d = e.globalPosition().toPoint() - self._press
            if self._drag is None and d.manhattanLength() > 4:
                self._drag = True
            if self._drag:
                self.move(self._origin + d)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            if not self._drag:
                t, _ = self._base()
                inv, _ok = t.inverted()
                c = inv.map(QPointF(e.position()))
                if c.y() < 560:  # clicked the head
                    self.rig.pat()
            self._press = None
            self._drag = None

    def contextMenuEvent(self, e):
        m = QMenu(self)
        a_talk = m.addAction("停止说话测试" if self.talking else "说话测试（口型）")
        a_turn = m.addAction("转身")
        a_fps = m.addAction("切换为 %d fps" % (30 if self.fps == 60 else 60))
        a_mem = m.addAction("打印内存")
        m.addSeparator()
        a_quit = m.addAction("退出")
        act = m.exec(e.globalPos())
        if act == a_talk:
            self.talking = not self.talking
        elif act == a_turn:
            self.rig.facing_left = not self.rig.facing_left
        elif act == a_fps:
            self.set_fps(30 if self.fps == 60 else 60)
        elif act == a_mem:
            ws, pv = process_memory_mb()
            print("WS %.1f MB  private %.1f MB  textures %.1f MB" % (ws, pv, self.rig.texture_bytes() / 2**20))
        elif act == a_quit:
            QApplication.quit()


def snapshot(out_dir, char_height):
    """Render a set of poses offscreen (on a checker background) for review."""
    os.makedirs(out_dir, exist_ok=True)
    rig = HagemiRig()
    w = int(char_height * CHAR_BOX.width() / CHAR_BOX.height()) + 12
    h = char_height + 12
    t, s = base_transform(w, h, 6, False)
    rig.prepare(s)
    poses = [
        ("center", (0, 0), {}),
        ("look_left", (-1, 0), {}),
        ("look_right", (1, 0), {}),
        ("look_up", (0, 1), {}),
        ("look_down", (0, -1), {}),
        ("blink_half", (0, 0), {"blink": 0.35}),
        ("blink_closed", (0, 0), {"blink": 0.0}),
        ("talk_open", (0, 0), {"talk": 1.0}),
        ("pat", (0, 0), {"pat": True}),
    ]
    tiles = []
    for name, gaze, opt in poses:
        r = HagemiRig()
        r.prepare(s)
        r._next_blink = 99
        r._next_twitch = 99
        r.gaze_target = gaze
        r.talk_level = opt.get("talk", 0.0)
        if opt.get("pat"):
            r.pat()
        steps = 30 if opt.get("pat") else 120
        for _ in range(steps):
            r.step(1 / 60)
        if "blink" in opt:
            r.blink = opt["blink"]
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(QColor(236, 240, 246))
        p = QPainter(img)
        r.paint(p, t)
        p.end()
        img.save(os.path.join(out_dir, name + ".png"))
        tiles.append((name, img))
    # contact sheet
    cols = 5
    rows = (len(tiles) + cols - 1) // cols
    sheet = QImage(w * cols, h * rows, QImage.Format.Format_ARGB32_Premultiplied)
    sheet.fill(QColor(255, 255, 255))
    p = QPainter(sheet)
    for i, (name, img) in enumerate(tiles):
        p.drawImage(QPoint((i % cols) * w, (i // cols) * h), img)
        p.drawText(QRectF((i % cols) * w + 4, (i // cols) * h + 2, w, 16), name)
    p.end()
    sheet.save(os.path.join(out_dir, "sheet.png"))
    print("textures %.2f MB at scale %.3f" % (rig.texture_bytes() / 2**20, s))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--height", type=int, default=230, help="character height in logical px")
    ap.add_argument("--fps", type=int, default=60)
    ap.add_argument("--snapshot", help="render test poses into this folder and exit")
    ap.add_argument("--auto", action="store_true", help="synthetic cursor / pats / talking")
    ap.add_argument("--mem", type=float, default=0, help="print RAM/CPU every N seconds")
    ap.add_argument("--quit-after", type=float, default=0)
    args = ap.parse_args()

    app = QApplication(sys.argv)
    if args.snapshot:
        snapshot(args.snapshot, args.height * 2)
        return
    win = RigWindow(args.height, args.fps, auto=args.auto)
    scr = app.primaryScreen().availableGeometry()
    win.move(scr.right() - win.width() - 80, scr.bottom() - win.height() - 40)
    win.show()

    if args.mem:
        state = {"cpu": time.process_time(), "wall": time.perf_counter(), "frames": 0}

        def report():
            ws, pv = process_memory_mb()
            cpu, wall = time.process_time(), time.perf_counter()
            pct = 100.0 * (cpu - state["cpu"]) / max(1e-6, wall - state["wall"])
            fps = (win.frames - state["frames"]) / max(1e-6, wall - state["wall"])
            state.update(cpu=cpu, wall=wall, frames=win.frames)
            print("WS %.1f MB  private %.1f MB  CPU %.1f%%  fps %.1f  textures %.2f MB"
                  % (ws, pv, pct, fps, win.rig.texture_bytes() / 2**20), flush=True)

        tm = QTimer(win)
        tm.timeout.connect(report)
        tm.start(int(args.mem * 1000))
    if args.quit_after:
        QTimer.singleShot(int(args.quit_after * 1000), app.quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
