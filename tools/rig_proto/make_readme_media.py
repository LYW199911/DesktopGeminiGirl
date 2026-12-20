"""Render the README animations (docs/media/*.webp) from the real-time rig, without any window.

    python tools/rig_proto/make_readme_media.py [name ...]      # hero palette gestures outfits
"""
import math
import os
import random
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from PIL import Image
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QImage, QLinearGradient, QPainter, QPen, QTransform
from PyQt6.QtWidgets import QApplication

from ui.live2d_rig import HagemiRig
from ui.palette_dialog import PRESETS

OUT = os.path.join(ROOT, "docs", "media")
FPS, SUB = 15, 4                 # frames per second, rig steps per frame
CX, FEET = 432.0, 1120.0
W = 880
FONT = "Microsoft YaHei"


def new_rig(k, **kw):
    r = HagemiRig()
    r.prepare(k)
    r.set_palette(kw.get("palette") or {})
    r.headwear, r.scarf = kw.get("hat"), kw.get("scarf", False)
    for _ in range(90):
        r.step(1 / 60)
    return r


def place(p, rig, x, y, k, left=False):
    t = QTransform()
    t.translate(x, y)
    t.scale(-k if left else k, k)
    t.translate(-CX, -FEET)
    rig.facing_left = left
    p.save()
    rig.paint(p, t)
    p.restore()


def canvas(h, a="#efe9ff", b="#ffe6f1"):
    im = QImage(W, h, QImage.Format.Format_RGB32)
    p = QPainter(im)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing)
    g = QLinearGradient(0, 0, W, h)
    g.setColorAt(0, QColor(a))
    g.setColorAt(1, QColor(b))
    p.fillRect(im.rect(), g)
    return im, p


def text(p, rect, s, px, colour="#5b4a86", bold=True):
    f = QFont(FONT)
    f.setPixelSize(px)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(QColor(colour))
    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, s)


def save(name, frames, quality=62):
    ims = []
    for q in frames:
        q = q.convertToFormat(QImage.Format.Format_RGB888)
        ims.append(Image.frombytes("RGB", (q.width(), q.height()), q.constBits().asstring(q.sizeInBytes()), "raw", "RGB", q.bytesPerLine()))
    path = os.path.join(OUT, name + ".webp")
    ims[0].save(path, save_all=True, append_images=ims[1:], duration=1000 // FPS, loop=0, quality=quality, method=4)
    print(name, len(ims), "frames", os.path.getsize(path) // 1024, "KB")


def advance(rig):
    for _ in range(SUB):
        rig.step(1 / FPS / SUB)


def hero():
    h, k = 420, 0.235
    rig = new_rig(k)
    x0, x1, ground = 130.0, 660.0, 392.0
    T_START, T_FLY, T_END = 0.7, 3.2, 6.6
    frames = []
    px, py = x0, ground
    for i in range(int(11.6 * FPS)):
        t = i / FPS
        want = ("idle" if t < T_START else "jetpack_start" if t < T_FLY else "jetpack_fly" if t < T_END
                else "jetpack_end" if t < T_END + 2.6 else "wave")
        if want != rig.action and not (want == "wave" and t > T_END + 5.0):
            rig.set_action(want)
        u = min(1.0, max(0.0, (t - T_FLY) / (T_END - T_FLY)))
        e = u * u * (3 - 2 * u)
        nx, ny = x0 + (x1 - x0) * e, ground - 30 * math.sin(math.pi * e)
        rig.fly_v = (max(-1.0, min(1.0, (nx - px) * FPS / 220)), max(-1.0, min(1.0, (py - ny) * FPS / 220)))
        px, py = nx, ny
        rig.talk_level = random.choice((0.0, 0.3, 0.6, 0.9)) if T_END + 2.8 < t < T_END + 4.6 and i % 2 else 0.0
        advance(rig)
        im, p = canvas(h, "#2b2350", "#5a3f78")
        p.setPen(Qt.PenStyle.NoPen)
        for s in range(40):
            rr = random.Random(s)
            p.setBrush(QColor(255, 255, 255, int(70 + 60 * math.sin(t * 2 + s))))
            p.drawEllipse(QPointF(rr.random() * W, rr.random() * h * 0.8), 1.4, 1.4)
        text(p, QRectF(0, 12, W, 56), "哈Gemi", 46, "#ffffff")
        text(p, QRectF(0, 66, W, 30), "会看屏幕、会吐槽的 Gemini 桌宠", 21, "#d9cdf5", False)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 26))
        p.drawRect(QRectF(0, ground, W, h - ground))
        place(p, rig, px, py, k)
        b = min(1.0, max(0.0, (t - T_END - 2.7) / 0.2))
        if b > 0:
            p.setOpacity(b)
            r = QRectF(326, 190, 214, 62)
            p.setBrush(QColor("#ffffff"))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(r, 18, 18)
            p.drawPolygon([QPointF(r.right() - 6, 212), QPointF(r.right() + 16, 224), QPointF(r.right() - 6, 234)])
            text(p, r, "又在摸鱼？被我抓到了！", 17, "#4a3d70")
        p.end()
        frames.append(im)
    save("hero", frames, 66)


def strip(name, cells, h=330, secs=4.0, k=0.235):
    """cells: (label, rig options, action)"""
    rigs = [new_rig(k, **o) for _, o, _ in cells]
    cw = W / len(cells)
    frames = []
    for i in range(int(secs * FPS)):
        im, p = canvas(h)
        for c, (label, _o, act) in enumerate(cells):
            r = rigs[c]
            if i == 3 and act:
                r.set_action(act)
            if act and r.action_length(act) and r.action == act and r.action_t >= r.action_length(act) - 0.05:
                r.set_action("idle")
            advance(r)
            place(p, r, cw * (c + 0.5), h - 46, k)
            text(p, QRectF(cw * c, h - 38, cw, 30), label, 18)
        p.end()
        frames.append(im)
    save(name, frames)


def main(names):
    app = QApplication.instance() or QApplication([])   # noqa: F841 (keeps Qt alive)
    for f in ("msyh.ttc", "msyhbd.ttc", "seguisym.ttf"):
        QFontDatabase.addApplicationFont(os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", f))
    os.makedirs(OUT, exist_ok=True)
    random.seed(7)
    pal = dict(PRESETS)
    jobs = {
        "hero": hero,
        "palette": lambda: strip("palette", [("原版", {}, None)] + [(n, {"palette": pal[n]}, None) for n in ("樱花", "黑猫", "RGB 炫彩")], secs=9.0),
        "gestures": lambda: strip("gestures", [("比心", {}, "heart"), ("石头剪刀布", {}, "rps"), ("打游戏", {}, "game"), ("吃爆米花", {}, "popcorn")]),
        "outfits": lambda: strip("outfits", [("猫耳耳机", {"hat": "headphones"}, None), ("圣诞帽 + 围巾", {"hat": "hat_santa", "scarf": True}, "wave"),
                                             ("生日帽", {"hat": "hat_birthday"}, "hips"), ("星星睡帽", {"hat": "nightcap"}, "rub_eye")]),
    }
    for n in names or jobs:
        jobs[n]()


if __name__ == "__main__":
    main(sys.argv[1:])
