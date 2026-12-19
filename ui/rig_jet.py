"""Jetpack fire, sparks and smoke for the real-time rig, drawn as shapes so they stretch and bend
with how fast she really flies. Everything is in rig canvas px."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QRadialGradient, QTransform

# (width share, length share, colour at the nozzle, colour at the tip, opacity)
_LAYERS = ((1.45, 1.06, QColor(255, 120, 40, 70), QColor(255, 80, 60, 0), 1.0),
           (1.0, 1.0, QColor(255, 150, 45), QColor(250, 84, 48, 150), 1.0),
           (0.68, 0.78, QColor(255, 214, 84), QColor(255, 164, 52, 210), 1.0),
           (0.36, 0.50, QColor(255, 255, 236), QColor(255, 240, 150, 220), 1.0))
_N = 11


def _hash(n: float) -> float:
    v = math.sin(n * 127.1 + 11.7) * 43758.5453
    return v - math.floor(v)


def _tongue(half: float, length: float, bend: float, t: float, seed: float) -> QPainterPath:
    """Flame outline from the nozzle at (0, 0) down: bulges, then whips to a point."""
    left, right = [], []
    for i in range(_N + 1):
        s = i / _N
        w = half * (0.62 + 0.75 * math.sin(math.pi * min(1.0, s * 1.55)) * (1.0 - s)) * (1.0 - s ** 2.2)
        lick = half * 0.34 * s
        x = bend * s * s + half * 0.55 * s * math.sin(6.6 * s - 17.0 * t + seed)
        y = length * s
        left.append(QPointF(x - w - lick * math.sin(13.0 * s - 23.0 * t + seed * 1.7) * (1.0 - s), y))
        right.append(QPointF(x + w + lick * math.sin(12.0 * s - 21.0 * t + seed * 2.3 + 2.0) * (1.0 - s), y))
    pts = left + right[::-1]
    path = QPainterPath(pts[0])
    for a, b in zip(pts[1:], pts[2:]):
        path.quadTo(a, (a + b) / 2.0)
    path.lineTo(pts[-1])
    path.closeSubpath()
    return path


def draw_flame(p: QPainter, tf: QTransform, x: float, y: float, thrust: float, bend: float, t: float,
               seed: float, size: float = 1.0):
    """Fire from a nozzle at (x, y). thrust 0..1 sets its length, `bend` how far the tip trails off."""
    if thrust <= 0.02:
        return
    flick = 1.0 + 0.07 * math.sin(31.0 * t + seed) + 0.05 * math.sin(47.0 * t + 2.0 * seed)
    length = (90.0 + 290.0 * thrust) * flick * size
    half = (26.0 + 20.0 * min(1.0, thrust * 1.6)) * size
    p.save()
    p.setTransform(QTransform.fromTranslate(x, y) * tf)
    p.setPen(Qt.PenStyle.NoPen)
    for wide, long_, hot, cool, op in _LAYERS:
        g = QLinearGradient(0.0, 0.0, 0.0, length * long_)
        g.setColorAt(0.0, hot)
        g.setColorAt(0.55, hot)
        g.setColorAt(1.0, cool)
        p.setOpacity(op * min(1.0, thrust * 6.0))
        p.setBrush(QBrush(g))
        p.drawPath(_tongue(half * wide, length * long_, bend * long_ * long_, t, seed))
    # Sparks torn off the sides
    for i in range(6):
        life = t * (1.5 + 0.5 * _hash(i + seed)) + _hash(i * 3.3 + seed)
        n, v = math.floor(life), life - math.floor(life)
        dx = (_hash(n + i * 7.0 + seed) - 0.5) * half * 4.2
        sx = dx * (0.35 + 0.9 * v) + bend * v
        sy = length * (0.35 + 0.8 * v)
        r = (5.0 + 3.0 * _hash(n + i)) * (1.0 - v) * size
        p.setOpacity(min(1.0, thrust * 2.0) * (1.0 - v))
        p.setBrush(QColor(255, 226, 120) if i % 2 else QColor(255, 170, 70))
        p.drawEllipse(QPointF(sx, sy), r, r)
    p.restore()


def draw_puff(p: QPainter, tf: QTransform, x: float, y: float, age: float, size: float, seed: float):
    """One cloud of smoke, `age` 0..1: pops up, swells, drifts up and thins out."""
    if not 0.0 < age < 1.0:
        return
    grow = 1.0 - (1.0 - age) ** 2.6
    p.save()
    p.setTransform(QTransform.fromTranslate(x, y - 34.0 * age * size) * tf)
    p.setPen(Qt.PenStyle.NoPen)
    p.setOpacity(0.92 * min(1.0, age / 0.08) * (1.0 - age) ** 0.8)
    blobs = [(math.cos(a) * 30.0, math.sin(a) * 13.0, 19.0 + 8.0 * _hash(seed + i))
             for i, a in enumerate(seed + k * 2.0 * math.pi / 5.0 for k in range(5))] + [(0.0, -6.0, 27.0)]
    shade = QPainterPath()
    light = QPainterPath()
    shade.setFillRule(Qt.FillRule.WindingFill)
    light.setFillRule(Qt.FillRule.WindingFill)
    s = size * (0.35 + 0.95 * grow)
    for bx, by, r in blobs:
        r *= s * (1.0 - 0.35 * age)
        shade.addEllipse(QPointF(bx * s, by * s), r, r)
        light.addEllipse(QPointF(bx * s - 0.07 * r, by * s - 0.16 * r), r * 0.86, r * 0.86)
    p.setBrush(QColor(176, 168, 208))
    p.drawPath(shade)
    p.setBrush(QColor(242, 240, 250))
    p.drawPath(light)
    p.restore()


def draw_glow(p: QPainter, tf: QTransform, x: float, y: float, r: float, amount: float):
    if amount <= 0.02:
        return
    g = QRadialGradient(QPointF(x, y), r)
    g.setColorAt(0.0, QColor(255, 190, 90, int(120 * min(1.0, amount))))
    g.setColorAt(1.0, QColor(255, 140, 60, 0))
    p.setTransform(tf)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(QPointF(x, y), r, r)
