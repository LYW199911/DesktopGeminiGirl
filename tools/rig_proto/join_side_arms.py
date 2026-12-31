"""Side view: closes the armpit, seats the far arm at its shoulder and tidies the edges that show.

    python tools/rig_proto/join_side_arms.py        # changes assets/live2d_rig/hagemi_side in place, once

The body had a hollow where the near arm hangs, seen whenever the arm swings away, and the far
arm sat so far in that its cuff seemed to grow out of her chest. A second step (tidy) puts the far
hand into its cuff, takes the faded corners off the near sleeve's elbow and the stray wing off the neck.
"""
import json
import os
import sys

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

PACK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "live2d_rig", "hagemi_side")
FAR_BY = (14, 2)
FAR = (("arm_far", "arm_far_lower", "hand_far"), ("shoulder_far", "elbow_far", "wrist_far"))
CLEAR = QColor(0, 0, 0, 0)
MODE = QPainter.CompositionMode


def path(start, *curves):
    p = QPainterPath(QPointF(*start))
    for c in curves:
        if len(c) == 2:
            p.lineTo(QPointF(*c))
        else:
            p.cubicTo(*[QPointF(*c[i:i + 2]) for i in (0, 2, 4)])
    return p


class Part:
    """A part's picture, painted on in canvas coordinates."""

    def __init__(self, rig, pid):
        self.file = os.path.join(PACK, "parts", pid + ".png")
        self.box = next(p["bounds"] for p in rig["parts"] if p["id"] == pid)
        self.im = QImage(self.file).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)

    def paint(self, mode=MODE.CompositionMode_SourceOver):
        p = QPainter(self.im)
        p.setRenderHints(QPainter.RenderHint.Antialiasing)
        p.setCompositionMode(mode)
        p.scale(self.im.width() / self.box["w"], self.im.height() / self.box["h"])
        p.translate(-self.box["x"], -self.box["y"])
        p.setPen(Qt.PenStyle.NoPen)
        return p

    def save(self):
        self.im.convertToFormat(QImage.Format.Format_ARGB32).save(self.file)


def main():
    name = os.path.join(PACK, "rig.json")
    with open(name, encoding="utf-8") as f:
        text = f.read()
    rig = json.loads(text)
    if not rig.get("armsJoined"):
        join(rig)
    if not rig.get("sideTidied"):
        tidy(rig)
    with open(name, "w", encoding="utf-8", newline="\n") as f:
        json.dump(rig, f, ensure_ascii=False, indent=1)


def tidy(rig):
    def cut(pid, *shapes):
        part = Part(rig, pid)
        p = part.paint(MODE.CompositionMode_DestinationOut)
        p.setBrush(QColor(0, 0, 0))
        for q in shapes:
            p.drawPath(path(*q))
        p.end()
        part.save()
        return part
    # Each half of the sleeve fades out over the other one; bent, the ends of the fade stood out as brush marks
    cut("arm_near_upper", ((330, 720), (330, 688), (345, 688), (347, 698, 353, 707, 364, 720)),
        ((480, 720), (480, 688), (459, 688), (458, 698, 452, 707, 442, 720)))
    cut("arm_near_lower", ((330, 660), (330, 692), (352, 692), (352, 684, 356, 674, 366, 660)),
        ((490, 660), (490, 692), (454, 692), (451, 684, 444, 674, 430, 660)))
    neck = cut("neck", ((508.5, 526), (509, 536, 511, 546, 514, 556), (514, 600), (545, 600), (545, 520)))
    p = neck.paint()
    p.setPen(QPen(QColor(86, 62, 62), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path((507.6, 526), (508, 536, 510, 546, 513, 556)))
    p.end()
    neck.save()
    z = {p["id"]: p for p in rig["parts"]}
    hand, sleeve = z["hand_far"], z["arm_far_lower"]
    hand["zIndex"], sleeve["zIndex"] = sleeve["zIndex"], hand["zIndex"]
    hand["bounds"]["x"] += 8
    hand["bounds"]["y"] += 6
    rig["sideTidied"] = True


def join(rig):

    torso = Part(rig, "torso")
    p = torso.paint(MODE.CompositionMode_DestinationOut)        # the hollow's pale rim, or it stays as a line
    p.setPen(QPen(QColor(0, 0, 0), 4.0))
    p.drawPath(path((430, 562), (435, 575, 438, 588, 436, 604), (434, 618, 426, 630, 413, 635)))
    p.end()
    side = path((425, 547), (407, 556, 401.5, 590, 401.5, 636))
    fill = QPainterPath(side)
    for q in ((412, 645), (436, 645), (456, 600)):
        fill.lineTo(QPointF(*q))
    shade = QLinearGradient(QPointF(425, 612), QPointF(414, 640))
    shade.setColorAt(0.0, QColor(255, 240, 227))
    shade.setColorAt(1.0, QColor(238, 190, 178))
    p = torso.paint(MODE.CompositionMode_DestinationOver)
    p.setPen(QPen(QColor(122, 28, 45), 2.4))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(side)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shade)
    p.drawPath(fill)
    p.end()
    torso.save()

    arm = Part(rig, "arm_far")
    p = arm.paint(MODE.CompositionMode_DestinationOut)
    corner = QPainterPath()
    corner.addRect(QRectF(460, 540, 35, 30))
    keep = QPainterPath()
    keep.addEllipse(QPointF(495, 575), 27, 29)
    p.setBrush(QColor(0, 0, 0))
    p.drawPath(corner.subtracted(keep))                         # its pointed end stuck out behind her back
    p.end()
    hem = path((519, 672), (524, 681, 536, 684, 549, 684))      # the sleeve's lower corner faded away
    low = QPainterPath(hem)
    for q in ((549, 700), (505, 700), (505, 672)):
        low.lineTo(QPointF(*q))
    p = arm.paint(MODE.CompositionMode_SourceAtop)
    p.setPen(QPen(QColor(27, 22, 70), 5.0))
    p.drawPath(hem)
    p.end()
    p = arm.paint(MODE.CompositionMode_DestinationOut)
    p.setBrush(QColor(0, 0, 0))
    p.drawPath(low)
    p.end()
    arm.save()

    collar = Part(rig, "collar")
    p = collar.paint(MODE.CompositionMode_Clear)                # a stray speck
    p.setBrush(QColor(0, 0, 0))
    p.drawRect(QRectF(538, 580, 14, 10))
    p.end()
    collar.save()

    for part in rig["parts"]:
        if part["id"] in FAR[0]:
            part["bounds"]["x"] += FAR_BY[0]
            part["bounds"]["y"] += FAR_BY[1]
    for j in FAR[1]:
        rig["joints"][j] = [rig["joints"][j][0] + FAR_BY[0], rig["joints"][j][1] + FAR_BY[1]]
    rig["armsJoined"] = True


if __name__ == "__main__":
    main()
