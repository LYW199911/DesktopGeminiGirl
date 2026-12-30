"""Cut the 3/4 mood eyes for "she is being stroked" out of close-ups of her side face and add them to the
gesture pack, leaving everything else in it alone. Run it again after import_gesture_parts.py, which
rebuilds the pack without them.

    python tools/rig_proto/import_touch_parts.py --reference face_side.png          the close-up to have edited
    python tools/rig_proto/import_touch_parts.py FOLDER [--preview out.png]         FOLDER/side_eyes_<mood>.png

A close-up is canvas (400, 230)-(700, 530) of the resting side figure, 1024x1024, on flat green, with nothing
changed but the eyes. Needs numpy + Pillow + PyQt6 (the figure it is compared with is drawn by the rig itself).
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageChops, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_gesture_parts import OUT, ROOT, blobs, fill_from, flood, grow, shrink  # noqa: E402

MOODS = ("happy", "heart", "dizzy", "squeeze")
OPEN = ("heart", "dizzy")               # only what lies inside the eye is new: lashes and outline stay the rig's own
BOX, SIZE = (400, 230, 700, 530), 1024
K = SIZE / (BOX[2] - BOX[0])
SKIN = (255.0, 241.0, 231.0)
EYES = {"near": (450, 362, 548, 452), "far": (590, 364, 644, 452)}      # canvas boxes the eyes lie in


def figure(until=None, eyes=True):
    """The close-up drawn by the rig's own parts; `until`: only the layers below that one."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, ROOT)
    from PyQt6.QtGui import QColor, QImage, QPainter, QTransform
    from PyQt6.QtWidgets import QApplication
    figure.app = QApplication.instance() or QApplication([])
    from ui.live2d_rig import HagemiRig
    rig = HagemiRig()
    rig.prepare(K)
    im = QImage(SIZE, SIZE, QImage.Format.Format_RGB888)
    im.fill(QColor(0, 255, 0))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    base = QTransform.fromScale(K, K)
    base.translate(-BOX[0], -BOX[1])
    overlays = {x["id"] for x in rig.side["parts"] if x["overlay"]}
    for pid in rig.side_order:
        if pid == until:
            break
        if pid in overlays or pid.endswith("_closed") or (not eyes and pid.startswith("eye_")):
            continue
        rig._draw(p, "S:" + pid, base)
    p.end()
    ptr = im.constBits(); ptr.setsize(im.sizeInBytes())
    return np.frombuffer(ptr, np.uint8).reshape(SIZE, im.bytesPerLine())[:, :SIZE * 3].reshape(SIZE, SIZE, 3).astype(float)


def cut_eye(img, bare, front, box):
    """(RGBA picture, canvas box). `bare`: the face without eyes, `front`: where hair lies over the face."""
    x0, y0, x1, y1 = (round((v - o) * K) for v, o in zip(box, BOX[:2] * 2))
    img, bare, front = img[y0:y1, x0:x1], bare[y0:y1, x0:x1], front[y0:y1, x0:x1]
    # against the best of a few small shifts, so that a line redrawn a pixel aside does not count
    diff = np.min([np.abs(img - np.roll(bare, (dy, dx), (0, 1))).max(2) for dy in (-3, 0, 3) for dx in (-3, 0, 3)], axis=0)
    hair = grow(front, 3)
    beyond = grow(np.abs(bare - SKIN).max(2) > 30, 1)       # the line of her cheek and the hair past it
    start = np.zeros_like(beyond); start[-4:, start.shape[1] // 3] = True
    beyond = ~flood(start, ~beyond) & ~front
    m = blobs((diff > 10) & ~hair & ~beyond, 60)
    big = blobs(m, 900)
    m = big | (m & grow(big, 34))                          # the eye, and the crease above it
    edge = np.zeros_like(m); edge[0] = edge[-1] = True; edge[:, 0] = edge[:, -1] = True
    # small gaps only: what a squeezed eye encloses is skin
    inside = ~flood(edge, ~m) & ~m
    m |= inside & ~blobs(inside, 400)
    # full colour where the difference is as large as it gets nearby; the rim is that colour thinned with skin
    most = np.asarray(Image.fromarray(np.clip(diff, 0, 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9))).astype(float)
    solid = m & (shrink(m, 4) | (diff > 0.85 * most))
    under = grow(m, 9) & hair                              # goes on a little under the hair
    ink = fill_from(img, solid, grow(m, 9) | under)
    way = ink - bare
    al = np.clip(((img - bare) * way).sum(2) / np.maximum((way ** 2).sum(2), 1.0), 0.0, 1.0) * (grow(m, 1) & ~beyond)
    al[solid | under] = 1.0
    rgb = np.where(solid[..., None], img, ink)
    # onto the canvas grid
    full = np.zeros((SIZE, SIZE, 4))
    full[y0:y1, x0:x1] = np.dstack([rgb * al[..., None], al * 255.0])
    n = BOX[2] - BOX[0]
    small = np.dstack([np.asarray(Image.fromarray(full[..., c].astype(np.float32)).resize((n, n), Image.LANCZOS)) for c in range(4)])
    a = np.clip(small[..., 3], 0, 255)
    a[a < 3] = 0
    rgb = np.clip(small[..., :3] / np.maximum(a / 255.0, 1e-3)[..., None], 0, 255)
    ys, xs = np.nonzero(a)
    b = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
    px = np.dstack([rgb, a])[b[1]:b[3], b[0]:b[2]]
    px[px[..., 3] == 0] = 0
    return Image.fromarray(px.round().astype(np.uint8), "RGBA"), tuple(int(v) + o for v, o in zip(b, BOX[:2] * 2))


def own_eye(img, eye, mood):
    """Her own open eye with the inside taken from the drawing: she blinks in and out of it without a jump."""
    side = os.path.join(ROOT, "assets", "live2d_rig", "hagemi_side")
    with open(os.path.join(side, "rig.json"), encoding="utf-8") as f:
        bounds = {p["id"]: p["bounds"] for p in json.load(f)["parts"]}
    n = BOX[2] - BOX[0]
    def part(name):
        pid = "eye_%s_%s" % (eye, name)
        im = Image.new("RGBA", (n, n))
        im.paste(Image.open(os.path.join(side, "parts", pid + ".png")).convert("RGBA"), (bounds[pid]["x"] - BOX[0], bounds[pid]["y"] - BOX[1]))
        return im
    white, iris, lashes = part("sclera"), part("iris"), part("lashes")
    new = Image.fromarray(img.astype(np.uint8)).resize((n, n), Image.LANCZOS).convert("RGBA")
    if mood == "heart":                                    # inside her iris, away from its rim
        a = np.asarray(iris)[..., 3] > 250
        inside = np.asarray(Image.fromarray((shrink(a, 2) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))) / 255.0
    else:                                                  # the spirals: the dark lines on the white
        inside = 1.0 - np.asarray(new.convert("L")) / 240.0
        near = grow(np.asarray(iris)[..., 3] > 8, 3) & (np.maximum(np.asarray(white)[..., 3], np.asarray(iris)[..., 3]) > 250)
        inside = np.clip(inside * near, 0.0, 1.0)
    new.putalpha(Image.fromarray((inside * 255).astype(np.uint8)))
    whole = ImageChops.lighter(white.getchannel("A"), iris.getchannel("A"))      # (the iris reaches past the white)
    ball = Image.new("RGBA", (n, n), (255, 255, 255, 255))
    ball.alpha_composite(white)
    for layer in ((iris, new) if mood == "heart" else (new,)):
        ball.alpha_composite(layer)
    ball.putalpha(whole)
    ball.alpha_composite(lashes)
    b = ball.getchannel("A").point(lambda v: 255 if v > 2 else 0).getbbox()
    return ball.crop(b), tuple(v + o for v, o in zip(b, BOX[:2] * 2))


def main():
    if "--reference" in sys.argv:
        Image.fromarray(figure().astype(np.uint8)).save(sys.argv[sys.argv.index("--reference") + 1])
        return
    bare, below = figure(eyes=False), figure(until="mouth_closed", eyes=False)
    front = np.abs(bare - below).max(2) > 12
    with open(os.path.join(OUT, "rig.json"), encoding="utf-8") as f:
        rig = json.load(f)
    made = []
    for mood in MOODS:
        img = np.asarray(Image.open(os.path.join(sys.argv[1], "side_eyes_%s.png" % mood)).convert("RGB")).astype(float)
        skin = (np.abs(bare - bare[790, 500]).max(2) < 3) & (np.abs(img - bare).max(2) < 8)
        img = np.clip(img - np.median((img - bare)[skin], axis=0), 0, 255)      # the drawing tool's colour drift
        for eye, box in EYES.items():
            im, b = own_eye(img, eye, mood) if mood in OPEN else cut_eye(img, bare, front, box)
            pid, file = "S:eye_%s_%s" % (eye, mood), "side_eye_%s_%s" % (eye, mood)
            im.save(os.path.join(OUT, "parts", file + ".png"), optimize=True)
            part = {"id": pid, "file": file, "pivot": [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2],
                    "bounds": {"x": b[0], "y": b[1], "w": b[2] - b[0], "h": b[3] - b[1]}}
            rig["parts"] = [p for p in rig["parts"] if p["id"] != pid] + [part]
            made.append(im)
            print(pid, part["bounds"])
    with open(os.path.join(OUT, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=1)
    if "--preview" in sys.argv:
        sheet = Image.new("RGB", (len(MOODS) * 640, 800), (90, 170, 110))
        sheet.paste((40, 30, 60), (0, 400, sheet.width, 800))
        for i, im in enumerate(made):
            im = im.resize((im.width * 4, im.height * 4), Image.LANCZOS)
            for y in (10, 410):
                sheet.paste(im, (i // 2 * 640 + i % 2 * 400, y), im)
        sheet.save(sys.argv[sys.argv.index("--preview") + 1])


if __name__ == "__main__":
    main()
