"""Recolouring for the real-time rig: hair, clothes and each eye can take another colour or cycle
through the rainbow ("rgb"). Works on the display-sized textures; shading, outlines, skin, white
cloth and gold trims stay as drawn."""
from __future__ import annotations

import colorsys
import math
import re

import numpy as np
from PyQt6.QtGui import QImage, QPixmap

RGB = "rgb"
GROUPS = ("hair", "eye_R", "eye_L", "clothes")
# Typical colour of each group as drawn (h, s, v): a picked colour replaces this one
BASE = {"hair": (0.665, 0.50, 0.90), "eye_R": (0.95, 0.70, 0.75), "eye_L": (0.105, 0.80, 0.90),
        "clothes": (0.69, 0.62, 0.42)}
GRADIENT = 0.35              # share of the drawn hue gradient kept (hair tips differ from the roots)
RGB_PERIOD = 9.0             # seconds per turn of the rainbow
RGB_SPREAD = 0.45 / 1152.0   # hue offset per canvas px downwards: the rainbow flows down her

# How much of (b, g, r) a hue takes away. Cosines instead of the usual hexagon: that one lingers at
# red, green and blue and rushes through the colours between, which looks like stuttering.
_LUT_N = 4096
_LUT = np.stack([0.5 - 0.5 * np.cos(2 * np.pi * (np.arange(_LUT_N) / _LUT_N - c)) for c in (2 / 3, 1 / 3, 0.0)],
                axis=1).astype(np.float32)

_HAIR = re.compile(r"^(tail_|back_hair|head_fin|hair_side|hair_bun|bangs|ahoge|ear_|brow_)")
_CLOTHES = re.compile(r"^(torso|skirt_|collar|neck|leg_|arm_|hand_|foot_|thigh_|shin_|body_|wave_|cheer_|hip_|heart$"
                      r"|chin_|shy_|point_|rock_|paper_|scissors_|rub_|poke_|hold_|puff_|fore_|joint_|cover_)")
_EYE = re.compile(r"^(?:eye_(R|L|near|far)_(?:iris|half|shock|star|heart|disgust|smirk|teary|guilty)|iris_(R|L)_small)$")


def clean(palette) -> dict:
    """Only known groups with "#rrggbb" or "rgb"."""
    out = {}
    if isinstance(palette, dict):
        for g in GROUPS:
            v = str(palette.get(g) or "").strip().lower()
            if v == RGB or re.fullmatch(r"#[0-9a-f]{6}", v):
                out[g] = v
    return out


def group_of(pid: str):
    """Group of a texture key such as "torso", "S:back_hair" or "G:S:body_hug" (None: never tinted)."""
    name = pid.split(":")[-1]
    if ":O:" in pid or ":P:" in pid:
        return None                                   # things she wears or holds keep their colours
    m = _EYE.match(name)
    if m:
        return "eye_R" if (m.group(1) or m.group(2)) in ("R", "near") else "eye_L"
    if _HAIR.match(name):
        return "hair"
    return "clothes" if _CLOTHES.match(name) else None


def other_eye(group):
    return {"eye_R": "eye_L", "eye_L": "eye_R"}.get(group, group)


def _near(h, centre, half, soft):
    d = np.abs((h - centre + 0.5) % 1.0 - 0.5)
    return np.clip((half - d) / soft, 0.0, 1.0)


class Tint:
    """One texture, taken apart once so it can be repainted cheaply."""

    def __init__(self, pix: QPixmap, group: str, whole: bool, top: float, height: float, mood: bool = False):
        self.original, self.group, self.phase, self._rgb = pix, group, None, None
        q = pix.toImage().convertToFormat(QImage.Format.Format_ARGB32)
        self.h_px, self.w_px = q.height(), q.width()
        a = np.frombuffer(q.constBits().asstring(q.sizeInBytes()), np.uint8).reshape(self.h_px, -1, 4)[:, :self.w_px]
        self.buf = a.copy()
        f = a[..., :3].astype(np.float32) / 255.0
        b, g, r = f[..., 0], f[..., 1], f[..., 2]
        mx, mn = f.max(-1), f.min(-1)
        d = mx - mn
        dd = np.where(d == 0, 1.0, d)
        h = np.where(mx == r, ((g - b) / dd) % 6.0, np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) / 6.0
        s = d / np.where(mx == 0, 1.0, mx)
        if group == "hair":
            w = _near(h, 0.72, 0.20, 0.04)            # blue to pink; not the inside of the ears
            w = w * np.clip(np.maximum((s - 0.10) / 0.10, (0.80 - mx) / 0.10), 0.0, 1.0)     # nor their white fluff
        elif group == "clothes":
            w = _near(h, 0.70, 0.17, 0.04) * np.clip((s - 0.14) / 0.10, 0.0, 1.0)
        elif whole:
            w = np.ones_like(h)
        else:                                         # eye drawings with lids: only the iris in them
            hue = _near(h, BASE[group][0], 0.11, 0.04) * np.clip((mx - 0.18) / 0.12, 0, 1)
            w = hue * np.clip((s - 0.35) / 0.12, 0, 1)
            iris = np.nonzero((w > 0.9) & (s > 0.5) & (mx > 0.45) & (a[..., 3] > 200)) if mood else ((),)
            if len(iris[0]):                          # mood eyes: down to the pale foot of the iris, but
                y0, y1 = np.percentile(iris[0], (1, 99))                  # not the red lash tips beside it
                x0, x1 = np.percentile(iris[1], (3, 97))
                yy, xx = np.mgrid[0:self.h_px, 0:self.w_px]
                e = np.hypot((xx - (x0 + x1) / 2) / max(1.0, (x1 - x0) * 0.60), (yy - (y0 + y1) / 2) / max(1.0, (y1 - y0) * 0.72))
                w = hue * np.clip((s - 0.13) / 0.12, 0, 1) * np.clip((1.0 - e) / 0.08, 0, 1)
        w = np.where(a[..., 3] > 0, w, 0.0)
        self.idx = np.nonzero(w > 0.01)
        self.w = w[self.idx].astype(np.float32)[:, None]
        self.rgb0 = f[self.idx]                       # (b, g, r)
        self.dh = ((h[self.idx] - BASE[group][0] + 0.5) % 1.0 - 0.5).astype(np.float32) * GRADIENT
        self.s, self.v = s[self.idx].astype(np.float32), mx[self.idx].astype(np.float32)
        self.y = (top + height * self.idx[0] / max(1, self.h_px)).astype(np.float32)

    def _paint(self, h, s, v) -> QPixmap:
        h6 = (h % 1.0) * 6.0
        out = np.empty((len(h6), 3), np.float32)
        for c, n in ((2, 5.0), (1, 3.0), (0, 1.0)):   # r, g, b
            k = (n + h6) % 6.0
            out[:, c] = v - v * s * np.clip(np.minimum(k, 4.0 - k), 0.0, 1.0)
        out = self.rgb0 + (out - self.rgb0) * self.w
        self.buf[self.idx[0], self.idx[1], :3] = (out * 255.0 + 0.5).astype(np.uint8)
        q = QImage(self.buf.data, self.w_px, self.h_px, self.w_px * 4, QImage.Format.Format_ARGB32)
        return QPixmap.fromImage(q.copy())

    def solid(self, colour: str) -> QPixmap:
        self.phase = None
        if not len(self.w):
            return self.original
        ht, st, vt = colorsys.rgb_to_hsv(*(int(colour[i:i + 2], 16) / 255.0 for i in (1, 3, 5)))
        _, sb, vb = BASE[self.group]
        if st <= sb:
            s = self.s * (st / sb)
        else:                                         # more vivid, without flattening the shading
            s = 1.0 - (1.0 - self.s) ** min(3.0, math.log(max(0.02, 1.0 - st)) / math.log(1.0 - sb))
        if vt <= vb:
            v = self.v * max(0.16, vt / vb)
        else:
            v = self.v ** max(0.3, math.log(min(0.99, vt)) / math.log(vb))
        return self._paint(ht + self.dh, s, v)

    def rainbow(self, phase: float) -> QPixmap:
        """Repainted with the rainbow `phase` turns on (any fraction: the colours move continuously)."""
        self.phase = phase
        if not len(self.w):
            return self.original
        if self._rgb is None:                         # everything but the hue, worked out once
            s, v = self.s ** 0.8, self.v
            if self.group == "clothes":               # the dark dress needs some light to show colour
                v = v ** 0.65
            buf = self.buf.copy()
            alpha = buf[..., 3:].astype(np.uint16)    # premultiplied: no conversion on every repaint
            buf[..., :3] = (buf[..., :3] * alpha + 127) // 255
            flat = self.idx[0] * self.w_px + self.idx[1]
            a = buf.reshape(-1, 4)[flat, 3:].astype(np.float32)
            lit = v[:, None] * self.w * a
            base = self.rgb0 * (1.0 - self.w) * a + lit + 0.5
            turn = (self.dh - self.y * RGB_SPREAD) % 1.0 * _LUT_N
            self._rgb = (buf, flat, base.astype(np.float32), (lit * s[:, None]).astype(np.float32), turn.astype(np.int32),
                         np.empty((len(flat), 4), np.uint8))
            self._rgb[5][:, 3] = buf.reshape(-1, 4)[flat, 3]
        buf, flat, base, depth, turn, px = self._rgb
        px[:, :3] = base - depth * _LUT[(turn + int(phase % 1.0 * _LUT_N)) & (_LUT_N - 1)]
        buf.reshape(-1).view(np.uint32)[flat] = px.reshape(-1).view(np.uint32)
        q = QImage(buf.data, self.w_px, self.h_px, self.w_px * 4, QImage.Format.Format_ARGB32_Premultiplied)
        return QPixmap.fromImage(q.copy())            # its own copy: `buf` is reused and may go first
