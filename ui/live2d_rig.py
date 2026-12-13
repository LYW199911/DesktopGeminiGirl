"""
Native Qt layered-part renderer for the 哈Gemi character pack (prototype).

Draws the RGBA layers of the 哈Gemi pack in real time with QPainter:
breathing, blinking, gaze follow (iris clipped by the eye white), head turn via layer
parallax, spring-driven hair / tail / ears, mouth open for speech, and a head-pat
reaction. No browser engine is involved, so the memory cost is just the part textures,
pre-scaled to the size they are shown at.

The pack's rig.json is used only for part placement (bounds, pivots, z-order).

Two pack layouts are understood:
- v1 (assets/live2d_rig/hagemi): 24 layers, body / arms / tail / back hair in one piece each.
- v2 (assets/live2d_rig/hagemi_v2, built by tools/rig_proto/import_parts.py): torso, front and
  back skirt, two legs, arms as shoulder -> elbow -> wrist chains, a three-segment tail and back
  hair split into centre / left / right, plus overlays such as a blush.
"""
from __future__ import annotations

import json
import math
import os
import random

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QTransform

_RIG_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "live2d_rig")
PACK_DIR_V1 = os.path.join(_RIG_ROOT, "hagemi")
PACK_DIR_V2 = os.path.join(_RIG_ROOT, "hagemi_v2")
# Side view (3/4, facing +x) used while walking, built by tools/rig_proto/import_side_parts.py
PACK_DIR_SIDE = os.path.join(_RIG_ROOT, "hagemi_side")
SIDE_ACTIONS = ("walk", "walk_slow", "ninja_run")
# Default ground speed (canvas px/s) of the walks at the default pet size; the widget
# reports the real one in HagemiRig.ground_speed. Leg length (hip to sole) for the stride maths.
SIDE_WALK_SPEED = {"walk": 660.0, "walk_slow": 240.0, "ninja_run": 1650.0}
SIDE_LEG_LEN = 350.0
PACK_DIR_DEFAULT = PACK_DIR_V2 if os.path.exists(os.path.join(PACK_DIR_V2, "rig.json")) else PACK_DIR_V1

# Canvas-space box that contains the whole character (rig canvas is 864x1152).
CHAR_BOX = QRectF(44, 24, 794, 1106)
FEET_Y = 1124.0

# Head-turn parallax depth per layer (canvas px of shift at full turn). Positive moves
# with the turn direction (closer to the viewer), negative moves against it.
DEPTH_X = {
    "back_hair": -5.0, "head_fin_L": 4.0, "head_fin_R": 4.0, "face_base": 0.0,
    "eye": 16.0, "brow": 16.0, "mouth": 11.0, "hair_bangs": 20.0,
    "bun": -3.0, "hair_side": 15.0, "ahoge": 8.0,
}
DEPTH_Y = {
    "back_hair": -6.0, "head_fin_L": 0.0, "head_fin_R": 0.0, "face_base": 0.0,
    "eye": 6.0, "brow": 7.0, "mouth": 4.0, "hair_bangs": 9.0,
    "bun": -6.0, "hair_side": 6.0, "ahoge": -4.0,
}
# v2 expressions: which eye / mouth / brow overlay each one shows (None = the resting part)
EXPRESSIONS = {
    "happy": {"eye": "happy", "mouth": "smile_open", "brow": None, "blush": 1.0},
    "shock": {"eye": "shock", "mouth": "shock", "brow": "up", "sweat": 1.0},
    "surprised": {"eye": None, "iris": "small", "mouth": "o", "brow": "up"},
    "worry": {"eye": None, "mouth": "pout", "brow": "worry", "sweat": 1.0},
    "angry": {"eye": "half", "mouth": "pout", "brow": "angry"},
    "sleepy": {"eye": "half", "mouth": None, "brow": None},
    "shy": {"eye": "half", "mouth": "pout", "brow": "worry", "blush": 1.0},
}
EXPRESSIONS["think"] = {"eye": None, "mouth": "pout", "brow": None}
EXPRESSIONS["yawn"] = {"eye": None, "mouth": "o", "brow": None}
EXPRESSIONS["asleep"] = {"eye": None, "mouth": None, "brow": None}
EXPRESSIONS["effort"] = {"eye": "half", "mouth": "pout", "brow": "angry", "sweat": 1.0}
EXPRESSIONS["helpless"] = {"eye": "half", "mouth": "pout", "brow": "worry", "sweat": 1.0}
VISEMES = ("a", "o", "e", "i", "u")

# Actions the rig can play instead of the old frame packs: name -> length in seconds
# (None = loops until the caller switches away).
ACTIONS = {"idle": None, "happy": 2.2, "shocked": 1.9, "thinking": None, "dangling": None,
           "peek_enter": 2.6, "peek": None, "peek_exit": 1.0,
           "walk": None, "walk_slow": None, "ninja_run": None,
           "sleep_enter": 2.8, "sleep_loop": None, "sleep_wake": 2.2,
           "push_start": 1.4, "push_loop": None, "push_end": 1.3}
# Peek: horizontal body offsets (canvas px). The old peek packs put the body centre at logical
# x 570 while peeking and 532 when coming out (see dynamic_pet_widget), i.e. this many canvas px
# right of the idle centre at the pet's 301 px / 1086 canvas px scale.
_CANVAS_PER_LOGICAL = (1120.0 - 34.0) / 301.0
PEEK_X = 250.0 * _CANVAS_PER_LOGICAL
PEEK_EXIT_X = 212.0 * _CANVAS_PER_LOGICAL
PEEK_ENTER_X = 200.0 * _CANVAS_PER_LOGICAL
PEEK_HIDE_X = 390.0 * _CANVAS_PER_LOGICAL
FX_SIZE = 190.0  # canvas px
VISEME_WEIGHTS = (0.34, 0.2, 0.2, 0.14, 0.12)
# Whole-head follow on top of the parallax. Everything pivots on the neck so the chin stays on
# the collar: a shear (top of the head leans toward the gaze), a slight vertical stretch for a
# nod, and a tilt (deg). The face base itself has no parallax for the same reason.
HEAD_TURN_SHEAR, HEAD_NOD_STRETCH, HEAD_TILT = 0.032, 0.022, 3.5

FACE_LAYERS = {
    "eye_R_lashes_upper": "eye", "eye_L_lashes_upper": "eye",
    "eye_R_closed": "eye", "eye_L_closed": "eye",
    "brow_R": "brow", "brow_L": "brow",
    "mouth_cavity": "mouth", "mouth_tongue": "mouth", "mouth_closed": "mouth",
}
HEAD_LAYERS = {"back_hair", "head_fin_L", "head_fin_R", "face_base", "hair_bangs"} | set(FACE_LAYERS)


class Spring:
    """Critically-ish damped 1D spring (semi-implicit Euler)."""

    __slots__ = ("x", "v", "k", "c")

    def __init__(self, k: float, c: float):
        self.x = 0.0
        self.v = 0.0
        self.k = k
        self.c = c

    def step(self, target: float, dt: float, force: float = 0.0) -> float:
        a = self.k * (target - self.x) - self.c * self.v + force
        self.v += a * dt
        self.x += self.v * dt
        return self.x


def _about(px: float, py: float, rot: float = 0.0, sx: float = 1.0, sy: float = 1.0) -> QTransform:
    """Transform rotating (deg) / scaling around a canvas pivot."""
    t = QTransform()
    t.translate(px, py)
    if rot:
        t.rotate(rot)
    if sx != 1.0 or sy != 1.0:
        t.scale(sx, sy)
    t.translate(-px, -py)
    return t


def _move(dx: float, dy: float) -> QTransform:
    return QTransform.fromTranslate(dx, dy)


def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def _smooth(cur: float, target: float, rate: float, dt: float) -> float:
    return cur + (target - cur) * (1.0 - math.exp(-rate * dt))


class HagemiRig:
    def __init__(self, pack_dir: str = PACK_DIR_DEFAULT):
        with open(os.path.join(pack_dir, "rig.json"), encoding="utf-8") as f:
            rig = json.load(f)
        self.rig = rig
        self.pack_dir = pack_dir
        self.parts = {p["id"]: p for p in rig["parts"] if p.get("visible", True)}
        self.order = [p["id"] for p in sorted(self.parts.values(), key=lambda p: p["zIndex"])]
        self.overlays = {pid for pid, p in self.parts.items() if p.get("overlay")}
        self.neck = QPointF(*rig["neckPivot"])
        self._paths = {pid: os.path.join(pack_dir, "parts", pid + ".png") for pid in self.order}
        # Side-view pack (only with the v2 front pack, whose proportions it matches). Its parts
        # share the texture caches under "S:<id>" keys.
        self.side = None
        self.side_order = []
        side_dir = os.path.join(os.path.dirname(pack_dir), "hagemi_side")
        if "leg_L" in self.parts and os.path.exists(os.path.join(side_dir, "rig.json")):
            with open(os.path.join(side_dir, "rig.json"), encoding="utf-8") as f:
                self.side = json.load(f)
            self.side_parts = {p["id"]: p for p in self.side["parts"]}
            self.side_order = [p["id"] for p in sorted(self.side["parts"], key=lambda p: p["zIndex"])]
            for pid in self.side_order:
                self._paths["S:" + pid] = os.path.join(side_dir, "parts", pid + ".png")
        self._walk_ph = 0.0
        self._walk_speed = 0.0
        self.ground_speed = 0.0        # canvas px/s the window is moving (set by the widget)
        self._src = {}      # id -> QImage at full resolution (released after scaling)
        self._pix = {}      # id -> QPixmap pre-scaled to the current pixel scale
        self._pix_scale = 0.0
        self._eye_buf = {}  # side -> QImage scratch buffer

        # --- inputs ---
        self.gaze_target = (0.0, 0.0)  # x: +right on screen, y: +up, each in [-1, 1]
        self.talk_level = 0.0          # 0..1 mouth opening request
        self.facing_left = False

        # --- state ---
        self.t = 0.0
        self.gx = self.gy = 0.0        # smoothed iris gaze
        self.hx = self.hy = 0.0        # smoothed head turn
        self.blink = 1.0               # eye openness 0..1
        self._next_blink = 1.2
        self._blink_t = -1.0
        self._double_blink = False
        self.mouth = 0.0
        self._pat_t = -1.0
        self._ear_twitch_t = -1.0
        self._ear_side = 1
        self._next_twitch = 4.0
        self.hair = Spring(55.0, 7.0)
        self.bangs = Spring(90.0, 9.0)
        self.tail = Spring(28.0, 3.2)
        self.ear_l = Spring(160.0, 11.0)
        self.ear_r = Spring(160.0, 11.0)
        self.roll = Spring(40.0, 9.0)
        # v2 extras: side locks of the back hair, tail segments, skirt
        self.hair_l = Spring(38.0, 4.5)
        self.hair_r = Spring(38.0, 4.5)
        self.tail2 = Spring(34.0, 3.6)
        self.tail3 = Spring(40.0, 3.8)
        self.skirt = Spring(60.0, 6.0)
        self.leg_l_angle = 0.0   # hip rotation (deg), driven by actions such as dangling / walking
        self.leg_r_angle = 0.0
        self.blush_level = 0.0
        self.ahoge = Spring(70.0, 4.5)
        self.expression = None          # key of EXPRESSIONS, or None
        self._expr_left = -1.0          # seconds until the expression clears (<0: held)
        self.viseme = "a"
        self._talk_prev = 0.0
        self.breath = 0.0
        self.sway = 0.0
        self.pat_amt = 0.0
        # actions
        self.action = "idle"
        self.action_t = 0.0
        self._tail_ph = 0.0
        self._side_settle_t = 0.0
        self._side_settle_dur = 0.44
        self._side_settle_from_ninja = False
        self.pose = self._rest_pose()
        self._fx_src = {}
        self._fx_pix = {}
        self._load_images()

    # ------------------------------------------------------------------ assets
    def _load_images(self):
        for pid, path in self._paths.items():
            img = QImage(path)
            if img.isNull():
                raise FileNotFoundError(pid)
            self._src[pid] = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        fx_dir = os.path.join(self.pack_dir, "fx")
        if os.path.isdir(fx_dir):
            for fn in os.listdir(fx_dir):
                if fn.endswith(".png"):
                    img = QImage(os.path.join(fx_dir, fn))
                    if not img.isNull():
                        self._fx_src[fn[:-4]] = img

    def prepare(self, pixel_scale: float):
        """Pre-scale textures to `pixel_scale` device px per canvas px (cached)."""
        pixel_scale = min(1.0, max(0.05, pixel_scale))
        if abs(pixel_scale - self._pix_scale) < 0.02 and self._pix:
            return
        self._pix_scale = pixel_scale
        self._pix.clear()
        for pid, path in self._paths.items():
            src = self._src.get(pid)
            if src is None:  # textures were released; reload this one
                src = QImage(path).convertToFormat(
                    QImage.Format.Format_ARGB32_Premultiplied)
            w = max(1, round(src.width() * pixel_scale))
            h = max(1, round(src.height() * pixel_scale))
            scaled = src.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                Qt.TransformationMode.SmoothTransformation)
            self._pix[pid] = QPixmap.fromImage(scaled)
        self._src.clear()  # keep only the display-sized copies in memory
        self._eye_buf.clear()
        self._fx_pix.clear()
        fx_px = max(8, round(FX_SIZE * pixel_scale))
        for name, img in self._fx_src.items():
            self._fx_pix[name] = QPixmap.fromImage(img.scaled(
                fx_px, fx_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def texture_bytes(self) -> int:
        return sum(p.width() * p.height() * 4 for p in list(self._pix.values()) + list(self._fx_pix.values()))

    # ------------------------------------------------------------------ actions
    @staticmethod
    def action_length(name: str):
        return ACTIONS.get(name)

    def set_action(self, name: str):
        """Play an action pose (see ACTIONS); unknown names fall back to idle."""
        name = name if name in ACTIONS else "idle"
        if name != self.action:
            if name == "idle" and self.action in SIDE_ACTIONS and self.side is not None:
                self._side_settle_from_ninja = self.action == "ninja_run"
                self._side_settle_dur = 0.44 if self._side_settle_from_ninja else 0.24
                self._side_settle_t = self._side_settle_dur
            else:
                self._side_settle_t = 0.0
            self.action = name
            self.action_t = 0.0

    @staticmethod
    def _rest_pose() -> dict:
        return {"dx": 0.0, "hop": 0.0, "squash": 0.0, "lean": 0.0, "tilt": 0.0,
                "arm": {"L": (0.0, 0.0, 0.0), "R": (0.0, 0.0, 0.0)},  # (raise outward, elbow, wrist) deg
                "legs": (0.0, 0.0), "lift": (0.0, 0.0), "plant": 0.0, "side": False, "tail_amp": 1.0, "tail_freq": 1.0, "ear": 0.0,
                "expr": None, "gaze": None, "gaze_c": None, "closed": 0.0, "fx": []}

    def _action_pose(self) -> dict:
        p = self._rest_pose()
        a, u, t = self.action, self.action_t, self.t
        if a == "happy":
            env = _ease(u / 0.25) * _ease((2.2 - u) / 0.35)
            k = (u - 0.2) / 0.55            # three hops
            spread = 0.0
            if 0.0 <= k < 3.0:
                f = k - int(k)
                p["hop"] = 70.0 * math.sin(math.pi * f) * (1.0 - 0.18 * int(k))
                p["squash"] = 0.07 * max(0.0, 1.0 - f / 0.18) + 0.05 * max(0.0, (f - 0.85) / 0.15)
                if 0.10 < f < 0.90:
                    air_u = (f - 0.10) / 0.80
                    spread = 11.0 * (math.sin(math.pi * air_u) ** 1.1) * (1.0 - 0.15 * int(k))
            wave = math.sin(u * 13.0)
            p["arm"] = {"L": (60.0 * env, -25.0 * env, 12.0 * wave * env),
                        "R": (60.0 * env, -25.0 * env, -12.0 * wave * env)}
            p["legs"] = (-spread, spread)   # closed on takeoff/landing, open in mid-air
            p["tail_amp"], p["tail_freq"] = 1.0 + 1.3 * env, 1.0 + 1.6 * env
            p["ear"] = -6.0 * env
            p["expr"] = "happy"
            p["fx"] = [("fx_heart", 650.0 + 18.0 * math.sin(u * 5.0), 330.0 - 90.0 * u, env, 0.9 + 0.2 * env),
                       ("fx_sparkle", 230.0, 300.0 - 60.0 * u, env * (0.5 + 0.5 * math.sin(u * 9.0)), 0.7)]
        elif a == "shocked":
            jolt = _ease(u / 0.12)
            settle = _ease((u - 0.5) / 0.6)
            p["squash"] = 0.09 * max(0.0, 1.0 - abs(u - 0.06) / 0.07)
            if 0.1 <= u < 0.48:
                p["hop"] = 48.0 * math.sin(math.pi * (u - 0.1) / 0.38)
            p["lean"] = (-5.0 * jolt) * (1.0 - 0.6 * settle)
            shake = 2.0 * math.sin(u * 40.0) * max(0.0, 1.0 - u / 0.6)
            raise_ = 75.0 * jolt - 35.0 * settle
            p["arm"] = {"L": (raise_, -40.0 * jolt + 15.0 * settle, shake),
                        "R": (raise_, -40.0 * jolt + 15.0 * settle, -shake)}
            p["tilt"] = shake
            p["tail_amp"], p["tail_freq"] = 0.35, 2.5
            p["ear"] = -14.0 * jolt * (1.0 - 0.5 * settle)
            p["expr"] = "shock"
            pop = _ease(u / 0.15) * _ease((1.9 - u) / 0.3)
            p["fx"] = [("fx_exclaim", 610.0, 150.0 - 10.0 * _ease(u / 0.2), pop, 0.6 + 0.5 * _ease(u / 0.12))]
        elif a == "thinking":
            env = _ease(u / 0.4)
            p["tilt"] = 7.0 * env
            p["lean"] = 1.2 * math.sin(t * 0.9) * env
            p["gaze"] = (-0.45, 0.75)
            # Arms sit behind the torso, so a hand-to-chin pose would vanish: one hand lifts
            # a little at the side instead, tapping slowly.
            p["arm"] = {"L": (6.0 * env, 0.0, 0.0),
                        "R": (14.0 * env, -38.0 * env, (-14.0 + 6.0 * math.sin(t * 3.0)) * env)}
            p["tail_amp"], p["tail_freq"] = 0.7, 0.7
            p["expr"] = "think"
            bob = 8.0 * math.sin(t * 2.2)
            p["fx"] = [("fx_question", 150.0, 140.0 + bob, env * (0.8 + 0.2 * math.sin(t * 1.6)), 1.35)]
        elif a == "dangling":
            env = _ease(u / 0.25)
            kick = math.sin(t * 7.5)
            p["legs"] = (-(6.0 + 5.0 * kick) * env, (6.0 - 5.0 * kick) * env)  # alternate, never crossing
            flail = math.sin(t * 9.0)
            p["arm"] = {"L": ((35.0 + 14.0 * flail) * env, -20.0 * env, 10.0 * flail),
                        "R": ((35.0 - 14.0 * flail) * env, -20.0 * env, -10.0 * flail)}
            p["squash"] = -0.010 * env  # gentle hanging stretch without thinning chibi proportions
            p["tail_amp"], p["tail_freq"] = 1.6, 1.8
            p["ear"] = 8.0 * env
            p["expr"] = "helpless"
        elif a == "peek_enter":
            if u < 1.1:
                k = _ease(u / 1.1)
                p["dx"] = PEEK_ENTER_X + (PEEK_HIDE_X - PEEK_ENTER_X) * k
                step = math.sin(u * 13.0)
                p["hop"] = 4.0 * abs(step)
                p["lift"] = (14.0 * max(0.0, step), 14.0 * max(0.0, -step))
                p["plant"] = 1.0
            elif u < 1.7:
                p["dx"] = PEEK_HIDE_X
            else:
                k = _ease((u - 1.7) / 0.9)
                p["dx"] = PEEK_HIDE_X + (PEEK_X - PEEK_HIDE_X) * k
                p["lean"] = -6.0 * k
                p["tilt"] = -5.0 * k
        elif a == "peek":
            p["dx"] = PEEK_X
            p["lean"] = -6.0 + 1.5 * math.sin(t * 1.2)
            p["tilt"] = -5.0 + 2.0 * math.sin(t * 0.8 + 1.0)
            p["arm"] = {"L": (0.0, 0.0, 0.0), "R": (-12.0, -30.0, 0.0)}
            p["tail_amp"] = 0.6
        elif a == "peek_exit":
            k = _ease(u / 0.9)
            p["dx"] = PEEK_X + (PEEK_EXIT_X - PEEK_X) * k
            p["lean"] = -6.0 * (1.0 - k)
            p["tilt"] = -5.0 * (1.0 - k)
            p["hop"] = 22.0 * math.sin(math.pi * min(1.0, u / 0.9))
            step = math.sin(u * 13.0) * (1.0 - k)
            p["lift"] = (14.0 * max(0.0, step), 14.0 * max(0.0, -step))
        elif a in ("walk", "walk_slow", "ninja_run"):
            # Front-facing trot fallback (when side pack is absent); _paint_side renders the
            # real 3/4 walk/sprint when the side pack is loaded.
            slow = a == "walk_slow"
            ninja = a == "ninja_run"
            env = _ease(u / 0.2 if ninja else u / 0.3)
            ph = t * 2 * math.pi * (2.8 if ninja else (1.15 if slow else 1.75))
            st = math.sin(ph)
            lift = (34.0 if ninja else (16.0 if slow else 26.0)) * env
            p["lift"] = (lift * max(0.0, st), lift * max(0.0, -st))
            p["legs"] = (-4.0 * max(0.0, st) * env, 4.0 * max(0.0, -st) * env)
            p["hop"] = (6.0 if ninja else (2.5 if slow else 4.5)) * abs(st) * env
            p["plant"] = 1.0
            p["lean"] = (14.0 if ninja else (2.0 if slow else 3.5)) * env
            sw = (7.0 if slow else 11.0) * st * env
            p["arm"] = (
                {"L": (-45.0 * env, 0.0, 0.0), "R": (-45.0 * env, 0.0, 0.0)}
                if ninja else {"L": (sw, -6.0 * env, 0.0), "R": (-sw, -6.0 * env, 0.0)}
            )
            p["tilt"] = (0.8 if ninja else 1.5) * math.sin(ph) * env
            p["gaze_c"] = (0.65 if ninja else 0.55, -0.05)
            p["tail_amp"], p["tail_freq"] = (1.6, 2.2) if ninja else (1.2, 1.4)
            p["side"] = self.side is not None  # drawn by _paint_side when the side pack exists
        elif a == "sleep_enter":
            yawn = _ease(u / 0.5) * _ease((1.6 - u) / 0.4)          # 0.0 - 1.6 s
            drop = _ease((u - 1.3) / 1.4)                           # head droops, eyes close
            p["arm"] = {"L": (25.0 * yawn, -35.0 * yawn, 0.0), "R": (25.0 * yawn, -35.0 * yawn, 0.0)}
            p["hop"] = 8.0 * yawn
            p["closed"] = max(0.75 * yawn, drop)
            p["tilt"] = 9.0 * drop
            p["gaze"] = (0.0, -0.9 * drop) if drop > 0 else None
            p["ear"] = 10.0 * drop
            p["tail_amp"], p["tail_freq"] = 1.0 - 0.7 * drop, 1.0 - 0.6 * drop
            p["expr"] = "yawn" if yawn > 0.3 else ("asleep" if drop > 0.5 else None)
        elif a == "sleep_loop":
            br = math.sin(t * 2 * math.pi / 4.2)
            p["closed"] = 1.0
            p["tilt"] = 9.0 + 1.5 * br
            p["gaze"] = (0.0, -0.9)
            p["squash"] = 0.008 * br
            p["lean"] = 0.8 * br
            p["ear"] = 10.0
            p["tail_amp"], p["tail_freq"] = 0.3, 0.4
            p["expr"] = "asleep"
            z = (t * 0.45) % 1.0
            p["fx"] = [("fx_zzz", 640.0 + 50.0 * z, 260.0 - 120.0 * z, math.sin(math.pi * z), 0.7 + 0.5 * z)]
        elif a == "sleep_wake":
            wake = _ease(u / 0.5)                                   # eyes open, head lifts
            stretch = _ease((u - 0.35) / 0.45) * _ease((1.9 - u) / 0.5)
            p["closed"] = 1.0 - wake
            p["tilt"] = 9.0 * (1.0 - wake)
            p["gaze"] = (0.0, -0.9 * (1.0 - wake) + 0.5 * stretch)
            p["arm"] = {"L": (95.0 * stretch, -15.0 * stretch, 10.0 * stretch),
                        "R": (95.0 * stretch, -15.0 * stretch, 10.0 * stretch)}
            p["hop"] = 14.0 * stretch
            p["squash"] = -0.03 * stretch
            p["ear"] = 10.0 * (1.0 - wake) - 6.0 * stretch
            p["expr"] = "happy" if stretch > 0.4 else None
        elif a in ("push_start", "push_loop", "push_end"):
            # She faces the window (canvas +x), leans in and holds out the arm on that side.
            if a == "push_start":
                k = _ease(u / 1.2)
                strain = _ease((u - 0.9) / 0.5)
            elif a == "push_loop":
                k, strain = 1.0, 1.0
            else:
                k = 1.0 - _ease(u / 0.9)
                strain = 1.0 - _ease(u / 0.4)
            shake = 1.4 * math.sin(t * 15.0) * strain
            p["lean"] = 7.0 * k + shake
            p["arm"] = {"L": (82.0 * k + 3.0 * math.sin(t * 15.0) * strain, -12.0 * k, -18.0 * k),
                        "R": (12.0 * k, -10.0 * k, 0.0)}
            if a == "push_loop":
                ph = t * 2 * math.pi * 0.9
                st = math.sin(ph)
                p["lift"] = (14.0 * max(0.0, st), 14.0 * max(0.0, -st))
            p["legs"] = (-4.0 * k, 9.0 * k)          # back leg braced
            p["gaze_c"] = (0.7, -0.05)
            p["tail_amp"], p["tail_freq"] = 1.0 + 0.4 * strain, 1.0 + 0.8 * strain
            p["ear"] = -6.0 * strain
            if strain > 0.3:
                p["expr"] = "effort"
            elif a == "push_end" and u > 0.5:
                p["expr"] = "happy"
        return p

    # ------------------------------------------------------------------ events
    def pat(self):
        self._pat_t = 0.0

    def set_expression(self, name: str | None, seconds: float | None = None):
        """Show a v2 expression (see EXPRESSIONS) for `seconds`, or until cleared with None."""
        self.expression = name if name in EXPRESSIONS else None
        self._expr_left = -1.0 if seconds is None else max(0.0, seconds)

    def bump(self, vx: float, vy: float):
        """Feed window motion (px/s, screen space) into the hair/tail springs."""
        f = max(-1.0, min(1.0, vx / 900.0))
        self.ahoge.v -= f * 16.0
        self.hair_l.v -= f * 11.0
        self.hair_r.v -= f * 11.0
        self.tail2.v -= f * 10.0
        self.tail3.v -= f * 12.0
        self.skirt.v -= f * 6.0
        self.hair.v -= f * 9.0
        self.bangs.v -= f * 5.0
        self.tail.v -= f * 14.0
        self.ear_l.v -= f * 12.0
        self.ear_r.v -= f * 12.0
        self.hair.v += max(-1.0, min(1.0, vy / 900.0)) * 3.0

    # ------------------------------------------------------------------ update
    def step(self, dt: float):
        dt = max(0.0, min(dt, 0.1))
        self.t += dt
        t = self.t

        # Action pose for this frame
        self.action_t += dt
        pz = self.pose = self._action_pose()
        # Legs only ever swing outward from the hips (leg_L: <= 0 deg, leg_R: >= 0 deg) so the
        # feet never cross, whatever an action asks for.
        self.leg_l_angle = min(0.0, pz["legs"][0])
        self.leg_r_angle = max(0.0, pz["legs"][1])

        # Side-view walk cycle: cadence and stride follow how fast the window moves, so the
        # foot on the ground roughly keeps pace with it (no moonwalking).
        if pz["side"]:
            default = SIDE_WALK_SPEED[self.action]
            target = self.ground_speed if self.ground_speed > 20.0 else default
            self._walk_speed = _smooth(self._walk_speed or target, target, 3.0, dt)
            self._walk_ph += dt * 2 * math.pi * self._walk_freq()
        elif self._side_settle_t > 0.0:
            self._side_settle_t = max(0.0, self._side_settle_t - dt)
            self._walk_speed = _smooth(self._walk_speed, 0.0, 9.0, dt)
            if self._walk_speed > 80.0:
                self._walk_ph += dt * 2 * math.pi * self._walk_freq() * 0.35
        else:
            self._walk_speed = 0.0

        # Gaze: irises lead, head follows more slowly with a smaller range.
        if pz["gaze_c"] is not None:  # canvas-space look direction (toward where she faces)
            pz["gaze"] = (pz["gaze_c"][0] * (-1.0 if self.facing_left else 1.0), pz["gaze_c"][1])
        tx, ty = pz["gaze"] if pz["gaze"] is not None else self.gaze_target
        self.gx = _smooth(self.gx, tx, 14.0, dt)
        self.gy = _smooth(self.gy, ty, 14.0, dt)
        self.hx = _smooth(self.hx, tx * 0.75 + 0.06 * math.sin(t * 0.7), 3.2, dt)
        self.hy = _smooth(self.hy, ty * 0.6 + 0.05 * math.sin(t * 0.9 + 1.0), 3.2, dt)

        # Blink (0.16 s close-open, occasional double blink).
        if self._blink_t < 0:
            self.blink = 1.0
            self._next_blink -= dt
            if self._next_blink <= 0:
                self._blink_t = 0.0
                self._double_blink = random.random() < 0.18
        else:
            self._blink_t += dt
            p = self._blink_t / 0.16
            if p >= 1.0:
                self._blink_t = -1.0
                self.blink = 1.0
                if self._double_blink:
                    self._double_blink = False
                    self._next_blink = 0.07
                else:
                    self._next_blink = random.uniform(2.2, 5.5)
            else:
                self.blink = abs(1.0 - 2.0 * p) ** 0.7

        # Head pat: happy closed eyes, ears flatten, little head bob.
        pat_amt = 0.0
        if self._pat_t >= 0:
            self._pat_t += dt
            if self._pat_t > 1.3:
                self._pat_t = -1.0
            else:
                u = self._pat_t
                pat_amt = min(1.0, u / 0.12) * min(1.0, (1.3 - u) / 0.3)

        # Ear twitch now and then.
        if self._ear_twitch_t < 0:
            self._next_twitch -= dt
            if self._next_twitch <= 0:
                self._ear_twitch_t = 0.0
                self._ear_side = random.choice((-1, 1))
        twitch = 0.0
        if self._ear_twitch_t >= 0:
            self._ear_twitch_t += dt
            twitch = math.sin(min(1.0, self._ear_twitch_t / 0.22) * math.pi)
            if self._ear_twitch_t > 0.22:
                self._ear_twitch_t = -1.0
                self._next_twitch = random.uniform(4.0, 9.0)

        # Mouth. Each new syllable (talk level rising through a threshold) picks a mouth shape.
        self.mouth = _smooth(self.mouth, self.talk_level, 22.0, dt)
        if self.talk_level > 0.12 >= self._talk_prev:
            self.viseme = random.choices(VISEMES, VISEME_WEIGHTS)[0]
        self._talk_prev = self.talk_level
        if self._expr_left >= 0:
            self._expr_left -= dt
            if self._expr_left < 0:
                self.expression = None

        # Breath and idle sway.
        self.breath = 0.5 + 0.5 * math.sin(t * (2 * math.pi / 3.6) - math.pi / 2)
        self.sway = math.sin(t * (2 * math.pi / 6.0))
        # idle sway, plus a slight tilt toward where she is looking (screen space)
        roll_target = 2.2 * self.sway + HEAD_TILT * self.hx + pz["tilt"] * (-1.0 if self.facing_left else 1.0)
        if self._pat_t >= 0:
            roll_target += pat_amt * 4.0 * math.sin(self._pat_t * 9.0)
        self.roll.step(roll_target, dt)

        # Springs: hair lags the head roll; tail sways on its own.
        self.hair.step(-self.roll.x * 0.55 + 0.6 * math.sin(t * 1.3), dt)
        self.bangs.step(-self.roll.x * 0.25, dt)
        self._tail_ph += dt * (2 * math.pi / 2.8) * pz["tail_freq"]
        self.tail.step(pz["tail_amp"] * (7.0 * math.sin(self._tail_ph) + 3.0 * math.sin(t * 1.1 + 0.6)), dt)
        ear_base = pat_amt * 14.0 + pz["ear"]
        walk_ear_n = 5.5 * math.sin(2.0 * self._walk_ph - 0.55) if pz["side"] else 0.0
        walk_ear_f = 4.5 * math.sin(2.0 * self._walk_ph - 0.85) if pz["side"] else 0.0
        self.ear_l.step(ear_base + walk_ear_n + (12.0 * twitch if self._ear_side > 0 else 0.0), dt)
        self.ear_r.step(-ear_base - walk_ear_f - (12.0 * twitch if self._ear_side < 0 else 0.0), dt)
        # v2: side locks swing a little out of phase; tail segments follow the root with a lag
        # (whip); the skirt lags the body sway.
        self.hair_l.step(-self.roll.x * 0.45 + 0.9 * math.sin(t * 1.15 + 0.4), dt)
        self.hair_r.step(-self.roll.x * 0.45 + 0.9 * math.sin(t * 1.15 + 2.0), dt)
        self.tail2.step(self.tail.x * 0.85, dt)
        self.tail3.step(self.tail2.x * 0.95, dt)
        self.skirt.step(-0.6 * self.sway, dt)
        self.ahoge.step(-self.roll.x * 0.9 + 2.0 * math.sin(t * 1.7), dt)
        self.pat_amt = pat_amt

    def _walk_freq(self) -> float:
        if self.action == "ninja_run":
            return min(3.1, 2.35 + self._walk_speed / 2200.0)
        return min(1.30, 0.62 + self._walk_speed / 950.0)

    def _walk_stride(self) -> float:
        """Hip swing amplitude (deg) for the current walking speed."""
        f = self._walk_freq()
        k = min(0.5, self._walk_speed / (4.0 * SIDE_LEG_LEN * f))
        if self.action == "ninja_run":
            return max(22.0, min(28.0, 1.35 * math.degrees(math.asin(k))))
        return max(5.0, min(20.0, 1.25 * math.degrees(math.asin(k))))

    # ------------------------------------------------------------------ draw
    def _part_rect(self, pid: str) -> QRectF:
        b = (self.side_parts[pid[2:]] if pid.startswith("S:") else self.parts[pid])["bounds"]
        return QRectF(b["x"], b["y"], b["w"], b["h"])

    def _draw(self, painter: QPainter, pid: str, tf: QTransform, opacity: float = 1.0):
        if opacity <= 0.003:
            return
        pix = self._pix[pid]
        painter.setTransform(tf)
        if opacity < 1.0:
            painter.setOpacity(opacity)
        painter.drawPixmap(self._part_rect(pid), pix, QRectF(pix.rect()))
        if opacity < 1.0:
            painter.setOpacity(1.0)

    def _eye_rect(self, side: str) -> QRectF:
        """Canvas rect of the eye buffer: the eye white plus the iris at rest."""
        return self._part_rect("eye_%s_sclera" % side).united(self._part_rect("eye_%s_iris" % side))

    def _eye_base(self, side: str) -> QImage:
        """Eye-shaped backdrop: the eye white, extended to the resting iris outline.

        The drawn iris pokes out above the eye white (under the lashes). Clipping the
        moving iris to the eye white alone would cut its top edge flat, so the clip
        shape is the union of both, painted in the eye-white colour.
        """
        key = "base_" + side
        img = self._eye_buf.get(key)
        if img is not None:
            return img
        k = self._pix_scale
        er = self._eye_rect(side)
        size = (max(1, round(er.width() * k)), max(1, round(er.height() * k)))
        img = QImage(size[0], size[1], QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)

        def at(pid):
            r = self._part_rect(pid).translated(-er.x(), -er.y())
            return QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k)

        iris = "eye_%s_iris" % side
        sil = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
        sil.fill(0)
        p = QPainter(sil)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(at(iris), self._pix[iris], QRectF(self._pix[iris].rect()))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(sil.rect(), QColor(255, 251, 253))
        p.end()

        sclera = "eye_%s_sclera" % side
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(at(sclera), self._pix[sclera], QRectF(self._pix[sclera].rect()))
        p.drawImage(0, 0, sil)
        p.end()
        self._eye_buf[key] = img
        return img

    def _eye_image(self, side: str, gx: float, gy: float, iris: str | None = None) -> QImage:
        """Eye backdrop with the iris and highlight clipped to it (canvas-space gaze)."""
        base = self._eye_base(side)
        buf = self._eye_buf.get(side)
        if buf is None or buf.size() != base.size():
            buf = QImage(base.size(), QImage.Format.Format_ARGB32_Premultiplied)
            self._eye_buf[side] = buf
        k = self._pix_scale
        er = self._eye_rect(side)
        p = QPainter(buf)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawImage(0, 0, base)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        ox, oy = gx * 11.0, -gy * 7.5
        iris = iris or "eye_%s_iris" % side
        for pid, par in ((iris, 1.0), ("eye_%s_highlight_main" % side, 1.0)):
            if pid not in self._pix:
                continue  # v2 irises have the highlight painted in
            r = self._part_rect(pid).translated(ox * par - er.x(), oy * par - er.y())
            p.drawPixmap(QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k),
                         self._pix[pid], QRectF(self._pix[pid].rect()))
        p.end()
        return buf

    def _side_legs(self, body: QTransform, stride_scale: float = 1.0, is_ninja: bool = False) -> dict:
        """Leg chains of the side walk (canvas transforms, before `base`).

        Compensates for the resting tilt of each drawn leg, scales the far leg slightly
        for 3/4 perspective, and uses two-phase knee/ankle curves for a symmetric gait.
        """
        j = self.side["joints"]
        a = self._walk_stride() * stride_scale
        # True vertical-stance compensation shifted equally -1.5 deg forward so both legs
        # pass vertical and land symmetrically at 180-deg half-cycle intervals.
        hip_bias = {"near": -7.5 * stride_scale, "far": 3.0 * stride_scale}
        out = {}
        for side, ph in (("near", self._walk_ph), ("far", self._walk_ph + math.pi)):
            persp = 0.98 if side == "far" else 1.0
            a_side = a * persp
            fwd = math.sin(ph)
            swing = math.cos(ph)                          # swing > 0: leg advancing forward
            hip = hip_bias[side] - a_side * fwd           # negative = forward (canvas +x)
            # Clean swing-only knee clearance (zero landing dip asymmetry)
            knee = (
                1.50 * a_side * (max(0.0, swing) ** 1.25)
                if is_ninja
                else 1.30 * a_side * (max(0.0, swing) ** 1.4)
            )
            # Ankle roll: flat stance + gentle push-off; mild trail in swing
            if swing <= 0.0:
                foot = -(hip + knee) + 4.0 * (max(0.0, -fwd) ** 2.0)
            else:
                foot = -(hip + knee) * 0.45
            foot = max(-20.0, min(20.0, foot))
            th = _about(*j["hip_" + side], rot=hip) * body
            sh = _about(*j["knee_" + side], rot=knee) * th
            out[side] = {
                "thigh": th,
                "shin": sh,
                "foot": _about(*j["ankle_" + side], rot=foot) * sh,
                "fwd": fwd,
            }
        return out

    def _paint_side(self, painter: QPainter, base: QTransform):
        """Side-view (3/4, facing canvas +x) walk, drawn from the side pack."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        j = self.side["joints"]
        settling = (not self.pose["side"]) and (self._side_settle_t > 0.0)
        rem = (self._side_settle_t / max(1e-3, self._side_settle_dur)) if settling else 1.0
        # First ~68% of settle smoothly brakes to upright side-standing; remaining ~32% holds cleanly
        move_k = _ease((rem - 0.32) / 0.68) if settling else 1.0
        ninja = (self.action == "ninja_run") or (settling and self._side_settle_from_ninja)
        a = self._walk_stride()
        if ninja:
            lean = (16.5 + 1.1 * math.cos(2.0 * self._walk_ph)) * move_k
            bob_amp = min(14.0, SIDE_LEG_LEN * (1.0 - math.cos(math.radians(a))) * 0.55) * move_k
        else:
            lean = (0.3 + 0.025 * a + 0.30 * math.cos(2.0 * self._walk_ph)) * move_k
            bob_amp = min(10.0, SIDE_LEG_LEN * (1.0 - math.cos(math.radians(a))) * 0.55) * move_k
        # Symmetric double-frequency pendulum bob: highest (-bob_amp) at passing (ph=0, pi),
        # lowest (0.0) at contact (ph=pi/2, 3pi/2) — guarantees identical bounce on both steps.
        dy = -bob_amp * (0.5 + 0.5 * math.cos(2.0 * self._walk_ph))
        body = _about(432.0, FEET_Y, rot=lean) * _move(self.side.get("offsetX", 0.0), dy)
        legs = self._side_legs(body, stride_scale=move_k, is_ninja=ninja)
        # Keep the soles on the ground: walking always has a foot down, so the foot nearest its
        # floor line is pinned to it; the sprint may leave the ground but never sinks below it.
        # Each foot has its own floor line (where it stands at rest): in 3/4 view the far foot
        # stands higher on the picture, and one shared line would make her limp.
        gap = min(max(py for _, py in self.side["soles"][s])
                  - max(legs[s]["foot"].map(QPointF(px, py)).y() for px, py in self.side["soles"][s])
                  for s in ("near", "far"))
        fix = min(0.0, gap) if ninja else gap
        if abs(fix) > 0.01:
            body = body * _move(0.0, fix)
            legs = self._side_legs(body, stride_scale=move_k, is_ninja=ninja)

        if ninja:
            # Classic anime ninja sprint: both arms swept straight back with wind flutter,
            # easing smoothly down into calm side-standing arms as move_k -> 0.
            flut = 3.5 * math.sin(2.0 * self._walk_ph) * move_k
            arm_n = _about(*j["shoulder_near"], rot=58.0 * move_k + flut) * body
            fore_n = _about(*j["elbow_near"], rot=6.0 * move_k) * arm_n
            hand_n = _about(*j["wrist_near"], rot=8.0 * move_k) * fore_n
            arm_f = _about(*j["shoulder_far"], rot=14.0 + 82.0 * move_k - flut) * body
            fore_f = _about(*j["elbow_far"], rot=10.0 * move_k) * arm_f
            hand_f = _about(*j["wrist_far"], rot=8.0 * move_k) * fore_f
            head = _about(*j["neck"], rot=0.4 * self.roll.x - lean * 0.72 + (1.2 + 0.6 * math.sin(2.0 * self._walk_ph)) * move_k) * body
            t1 = _about(*j["tail_1"], rot=14.0 * move_k - self.tail.x * 0.4) * body
            t2 = _about(*j["tail_2"], rot=4.0 * move_k - self.tail2.x * 0.5) * t1
            t3 = _about(*j["tail_3"], rot=3.0 * move_k - self.tail3.x * 0.6) * t2
            skirt = _about(455.0, 690.0, rot=8.0 * move_k + 0.5 * self.skirt.x) * body
            back_hair_rot = 10.0 * move_k + self.hair.x * 0.4
            ahoge_rot = 12.0 * move_k + self.ahoge.x * 0.6
            ear_n_rot = 10.0 * move_k + self.ear_l.x * 0.5
            ear_f_rot = -8.0 * move_k + self.ear_r.x * 0.5
        else:
            # Arms swing against the leg on the same side.
            cn = 1.6 * a * legs["near"]["fwd"] * move_k
            cf = 14.0 + 0.95 * a * legs["far"]["fwd"] * move_k
            arm_n = _about(*j["shoulder_near"], rot=cn) * body
            fore_n = _about(*j["elbow_near"], rot=-(4.0 + 6.0 * max(0.0, -legs["near"]["fwd"])) * move_k) * arm_n
            hand_n = _about(*j["wrist_near"], rot=-3.0 * legs["near"]["fwd"] * move_k) * fore_n
            arm_f = _about(*j["shoulder_far"], rot=cf) * body
            fore_f = _about(*j["elbow_far"], rot=(2.0 - 2.0 * max(0.0, -legs["far"]["fwd"])) * move_k) * arm_f
            hand_f = _about(*j["wrist_far"], rot=2.0 * legs["far"]["fwd"] * move_k) * fore_f
            head = _about(*j["neck"], rot=0.4 * self.roll.x - lean * 0.75 - 1.2 * move_k + 0.5 * math.sin(2.0 * self._walk_ph) * move_k) * body
            t1 = _about(*j["tail_1"], rot=-self.tail.x * 0.6) * body
            t2 = _about(*j["tail_2"], rot=-self.tail2.x * 0.7) * t1
            t3 = _about(*j["tail_3"], rot=-self.tail3.x * 0.8) * t2
            skirt = _about(455.0, 690.0, rot=0.5 * self.skirt.x - 0.6 * legs["near"]["fwd"] * move_k) * body
            back_hair_rot = self.hair.x * 0.45
            ahoge_rot = self.ahoge.x
            ear_n_rot = self.ear_l.x
            ear_f_rot = self.ear_r.x

        # Subtle anime speed lines behind the character during ninja_run (fade out as she brakes)
        if ninja and move_k > 0.04:
            painter.save()
            painter.setTransform(base)
            line_a = move_k * move_k
            phase_u = (self._walk_ph / (2.0 * math.pi)) % 1.0
            for idx, (sy, length, col) in enumerate((
                (390.0, 170.0, QColor(150, 140, 235, int(130 * line_a))),
                (540.0, 210.0, QColor(195, 135, 240, int(120 * line_a))),
                (700.0, 160.0, QColor(135, 160, 245, int(115 * line_a))),
                (870.0, 190.0, QColor(180, 145, 245, int(110 * line_a))),
            )):
                shift = ((phase_u + idx * 0.27) % 1.0) * 140.0
                x1 = 290.0 - shift
                x0 = x1 - length
                painter.setPen(QPen(col, 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawLine(QPointF(x0, sy), QPointF(x1, sy))
            painter.restore()

        openness = min(self.blink, 1.0 - self.pat_amt, 1.0 - self.pose["closed"])
        mouth_open = max(0.0, min(1.0, self.mouth))
        expr = "happy" if self.pat_amt > 0.5 else (self.pose["expr"] or self.expression)
        happy = expr == "happy"
        o_mouth = expr in ("surprised", "yawn")
        blush = max(self.pat_amt, self.blush_level, EXPRESSIONS.get(expr, {}).get("blush", 0.0))
        closed = openness < 0.35
        half = expr in ("sleepy", "angry", "shy", "effort") or (not closed and openness < 0.72)

        tf = {
            "tail_1": t1, "tail_2": t2, "tail_3": t3,
            "back_hair": _about(*j["back_hair"], rot=back_hair_rot) * head,
            "ear_far": _about(*j["ear_far"], rot=ear_f_rot) * head,
            "ear_near": _about(*j["ear_near"], rot=ear_n_rot) * head,
            "arm_far": arm_f, "arm_far_lower": fore_f, "hand_far": hand_f,
            "ahoge": _about(*j["ahoge"], rot=ahoge_rot) * head,
            "thigh_far": legs["far"]["thigh"], "shin_far": legs["far"]["shin"], "foot_far": legs["far"]["foot"],
            "thigh_near": legs["near"]["thigh"], "shin_near": legs["near"]["shin"], "foot_near": legs["near"]["foot"],
            "skirt_back": skirt, "skirt_front": skirt, "neck": body, "collar": body, "torso": body,
            "arm_near_upper": arm_n, "arm_near_lower": fore_n, "hand_near": hand_n,
            "bangs_front": _about(*j["neck"], rot=0.3 * self.bangs.x) * head,
        }
        for pid in self.side_order:
            t = tf.get(pid, head)
            op = 1.0
            if pid in ("eye_near_sclera", "eye_near_iris", "eye_near_lashes"):
                if closed or half:
                    continue
            elif pid == "eye_near_closed":
                if not closed:
                    continue
            elif pid == "eye_near_half":
                if closed or not half:
                    continue
            elif pid in ("eye_far_sclera", "eye_far_iris", "eye_far_lashes"):
                if closed or half:
                    continue
            elif pid == "eye_far_closed":
                if not closed:
                    continue
            elif pid == "eye_far_half":
                if closed or not half:
                    continue
            elif pid == "blush":
                if blush <= 0.01:
                    continue
                op = 0.9 * blush
            elif pid == "mouth_closed":
                if mouth_open > 0.04 or happy or o_mouth:
                    continue
            elif pid == "mouth_o":
                if not o_mouth or mouth_open > 0.04:
                    continue
            elif pid == "mouth_a":
                if mouth_open <= 0.04:
                    continue
                t = _about(581.0, 460.0, sx=0.85 + 0.15 * mouth_open, sy=0.45 + 0.55 * mouth_open) * head
                op = min(1.0, mouth_open * 3.0)
            elif pid == "mouth_happy":
                if not happy or mouth_open > 0.04:
                    continue
            self._draw(painter, "S:" + pid, t * base, op)
        painter.restore()

    def paint(self, painter: QPainter, base: QTransform):
        """Draw the character. `base` maps rig canvas px to painter device coords."""
        if not self._pix:
            return
        if self.pose["side"] or self._side_settle_t > 0.0:
            self._paint_side(painter, base)
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        sign = -1.0 if self.facing_left else 1.0  # the image is mirrored by `base` when facing left
        gx_c = self.gx * sign                     # gaze in canvas space
        hx_c = max(-0.55, min(0.55, self.hx * sign))
        breath = self.breath

        pose = self.pose
        sq = pose["squash"]
        body_t = _about(432, FEET_Y, rot=0.5 * self.sway + pose["lean"],
                        sx=(1.0 + 0.004 * breath) * (1.0 + 0.6 * sq), sy=(1.0 + 0.011 * breath) * (1.0 - sq)) \
            * _move(pose["dx"], -pose["hop"])
        body = body_t * base
        # The head rides on the body transform, so it rises with the breath.
        # Looking around also turns / nods the whole head a little.
        nx, ny = self.neck.x(), self.neck.y()
        lean = QTransform()
        lean.translate(nx, ny)
        lean.shear(-hx_c * HEAD_TURN_SHEAR, 0.0)  # points above the neck (y < 0) move toward +hx
        lean.scale(1.0, 1.0 + self.hy * HEAD_NOD_STRETCH)
        lean.translate(-nx, -ny)
        head = lean * _about(nx, ny, rot=self.roll.x * sign) * body_t * base

        def head_layer(depth_key, extra: QTransform | None = None) -> QTransform:
            dx = hx_c * DEPTH_X[depth_key]
            dy = -self.hy * DEPTH_Y[depth_key]
            t = _move(dx, dy)
            if extra is not None:
                t = extra * t
            return t * head

        mouth_open = max(0.0, min(1.0, self.mouth))
        happy = self.pat_amt
        openness = min(self.blink, 1.0 - happy, 1.0 - pose["closed"])
        parts = self.parts
        chain = {}  # v2 joint chains: id -> canvas transform (before `base`)

        def piv(pid):
            return parts[pid]["pivot"]

        def arm_chain(side):
            s = 1.0 if side == "L" else -1.0
            ph = 0.0 if s > 0 else 1.7
            up, lo, hd = "arm_%s_upper" % side, "arm_%s_lower" % side, "hand_%s_open" % side
            raise_, elbow, wrist = pose["arm"][side]
            ru = s * (-1.2 * breath + 0.8 * math.sin(self.t * 1.05 + ph) - raise_)
            rl = s * (0.9 * math.sin(self.t * 1.05 + ph + 0.7) - 0.6 * breath - elbow)
            rh = s * (1.6 * math.sin(self.t * 1.05 + ph + 1.3) - wrist)
            u = _about(*piv(up), rot=ru) * _move(0, -2.0 * breath) * body_t
            l = _about(*piv(lo), rot=rl) * u
            chain[up], chain[lo], chain[hd] = u, l, _about(*piv(hd), rot=rh) * l

        if "tail_1" in parts:
            t1 = _about(*piv("tail_1"), rot=self.tail.x * 0.6) * body_t
            t2 = _about(*piv("tail_2"), rot=self.tail2.x * 0.7) * t1 if "tail_2" in parts else t1
            t3 = _about(*piv("tail_3"), rot=self.tail3.x * 0.8) * t2 if "tail_3" in parts else t2
            chain.update({"tail_1": t1, "tail_2": t2, "tail_3": t3})
        for side in ("L", "R"):
            if "arm_%s_upper" % side in parts:
                arm_chain(side)

        # v2 expression state
        expr = EXPRESSIONS.get("happy" if happy > 0.5 else (pose["expr"] or self.expression), {})
        eye_ov = expr.get("eye")
        if eye_ov and "eye_R_" + eye_ov not in parts:
            eye_ov = None
        iris_ov = expr.get("iris")
        talking = mouth_open > 0.04
        mouth_ov = None if talking else expr.get("mouth")
        if mouth_ov and "mouth_" + mouth_ov not in parts:
            mouth_ov = None
        v2_mouth = "mouth_a" in parts
        open_alpha = max(0.0, min(1.0, (openness - 0.22) / 0.12))
        closed_alpha = 1.0 - max(0.0, min(1.0, (openness - 0.16) / 0.12))
        if eye_ov == "happy":  # already a closed-eye arc: no blink, no open eye
            open_alpha = closed_alpha = 0.0

        def eye_squash(side):
            c = self.rig["eyeLCenter" if side == "L" else "eyeRCenter"]
            return _about(c[0], c[1] + 20.0, sy=max(0.05, openness))

        def overlay(pid):
            if pid == "blush":
                level = max(happy, self.blush_level, expr.get("blush", 0.0))
                if level > 0.01:
                    self._draw(painter, pid, head_layer("face_base"), 0.9 * level)
            elif pid == "sweat":
                if expr.get("sweat"):
                    drip = 4.0 * ((self.t * 0.8) % 1.0)
                    self._draw(painter, pid, head_layer("brow", _move(0, drip)))
            elif pid.startswith("eye_") and eye_ov and pid.endswith("_" + eye_ov):
                side = pid[4]
                if eye_ov == "happy":
                    self._draw(painter, pid, head_layer("eye"))
                else:
                    self._draw(painter, pid, head_layer("eye", eye_squash(side)), open_alpha)
            elif pid.startswith("brow_"):
                if expr.get("brow") and pid.endswith("_" + expr["brow"]):
                    self._draw(painter, pid, head_layer("brow"))
            elif pid.startswith("mouth_"):
                shape = pid[6:]
                if talking and shape == self.viseme:
                    top = parts[pid]["bounds"]["y"]
                    mc = self.rig["mouthCenter"]
                    sq = _about(mc[0], top, sx=0.85 + 0.15 * mouth_open, sy=0.45 + 0.55 * mouth_open)
                    self._draw(painter, pid, head_layer("mouth", sq), min(1.0, mouth_open * 3.0))
                elif not talking and shape == mouth_ov:
                    self._draw(painter, pid, head_layer("mouth"))
            # iris_*_small is drawn inside the eye buffer

        for pid in self.order:
            if pid in self.overlays:
                overlay(pid)
                continue
            if pid in chain:
                self._draw(painter, pid, chain[pid] * base)
            elif pid in ("back_hair_center", "back_hair_L", "back_hair_R"):
                raw_rot = self.hair.x + (
                    self.hair_l.x if pid == "back_hair_L" else
                    self.hair_r.x if pid == "back_hair_R" else 0.0
                )
                extra = _about(*piv(pid), rot=max(-3.2, min(3.2, 0.45 * raw_rot)))
                self._draw(painter, pid, head_layer("back_hair", extra))
            elif pid in ("leg_L", "leg_R"):
                ang = self.leg_l_angle if pid == "leg_L" else self.leg_r_angle
                lift = pose["lift"][0 if pid == "leg_L" else 1] - pose["plant"] * pose["hop"]
                self._draw(painter, pid, _move(0, -lift) * _about(*piv(pid), rot=ang) * body)
            elif pid in ("skirt_front", "skirt_back"):
                k = 1.0 if pid == "skirt_front" else 0.8
                self._draw(painter, pid, _about(*piv(pid), rot=self.skirt.x * k,
                                                sx=1.0 + 0.006 * breath) * body)
            elif pid in ("hair_side_L", "hair_side_R"):
                spring = self.hair_l if pid == "hair_side_L" else self.hair_r
                self._draw(painter, pid, head_layer("hair_side", _about(*piv(pid), rot=0.8 * spring.x)))
            elif pid in ("hair_bun_L", "hair_bun_R", "hair_clip_star"):
                self._draw(painter, pid, head_layer("bun"))
            elif pid == "ahoge":
                self._draw(painter, pid, head_layer("ahoge", _about(*piv(pid), rot=self.ahoge.x)))
            elif pid == "bangs_front":
                self._draw(painter, pid, head_layer("hair_bangs", _about(*piv(pid), rot=self.bangs.x)))
            elif pid in ("charm_skirt_L", "charm_skirt_R"):
                self._draw(painter, pid, _about(*piv(pid), rot=self.skirt.x * 3.0) * body)
            elif pid == "charm_thigh":
                self._draw(painter, pid, _about(*piv(pid), rot=self.skirt.x * 4.0) * _move(0, pose["plant"] * pose["hop"] - pose["lift"][1])
                           * _about(*piv("leg_R"), rot=self.leg_r_angle) * body)
            elif pid == "whale_tail":
                pv = self.parts[pid]["pivot"]
                self._draw(painter, pid, _about(pv[0], pv[1], rot=self.tail.x) * body)
            elif pid == "back_hair":
                pv = self.parts[pid]["pivot"]
                self._draw(painter, pid, head_layer("back_hair", _about(pv[0], pv[1], rot=self.hair.x)))
            elif pid in ("arm_L", "arm_R"):
                pv = self.parts[pid]["pivot"]
                s = 1.0 if pid == "arm_L" else -1.0
                rot = s * (-1.2 * breath + 0.8 * math.sin(self.t * 1.05 + (0.0 if s > 0 else 1.7))
                           - pose["arm"]["L" if s > 0 else "R"][0])
                self._draw(painter, pid, _about(pv[0], pv[1], rot=rot) * _move(0, -2.0 * breath) * body)
            elif pid == "body_inner":
                self._draw(painter, pid, body)
            elif pid in ("head_fin_L", "head_fin_R"):
                pv = self.parts[pid]["pivot"]
                spring = self.ear_l if pid == "head_fin_L" else self.ear_r
                base_y = self.parts[pid]["bounds"]["y"] + self.parts[pid]["bounds"]["h"]
                px = pv[0] - 24.0 if pid == "head_fin_L" else pv[0] + 24.0
                self._draw(painter, pid, head_layer(pid, _about(px, base_y - 12, rot=spring.x)))
            elif pid == "face_base":
                self._draw(painter, pid, head_layer("face_base"))
            elif pid.endswith("_sclera"):
                side = pid[4]
                # Blink squashes the open eye toward the lower lid, then the closed line takes over.
                sq = eye_squash(side)
                if open_alpha > 0 and not eye_ov:
                    iris = "iris_%s_small" % side if iris_ov == "small" and "iris_%s_small" % side in parts else None
                    img = self._eye_image(side, gx_c, self.gy, iris)
                    tf = head_layer("eye", sq)
                    painter.setTransform(tf)
                    painter.setOpacity(open_alpha)
                    painter.drawImage(self._eye_rect(side), img, QRectF(img.rect()))
                    painter.setOpacity(1.0)
            elif "_iris" in pid or "_highlight" in pid:
                continue  # drawn inside the eye buffer
            elif pid.endswith("_lashes_upper"):
                if not eye_ov:
                    self._draw(painter, pid, head_layer("eye", eye_squash(pid[4])), open_alpha)
            elif pid.endswith("_closed") and pid.startswith("eye"):
                # Happy (pat) eyes on v1: flip the closed line into an upward arc.
                extra = None
                if happy > 0.5 and not eye_ov:
                    r = self._part_rect(pid)
                    extra = _about(r.center().x(), r.center().y(), sy=-1.0)
                self._draw(painter, pid, head_layer("eye", extra), closed_alpha)
            elif pid.startswith("brow"):
                if not expr.get("brow"):
                    lift = -3.0 * happy
                    self._draw(painter, pid, head_layer("brow", _move(0, lift)))
            elif pid == "mouth_closed":
                if not mouth_ov:
                    self._draw(painter, pid, head_layer("mouth"), 1.0 - min(1.0, mouth_open * 3.0))
            elif pid in ("mouth_cavity", "mouth_tongue"):
                if mouth_open > 0.04:
                    top = self.parts["mouth_cavity"]["bounds"]["y"]
                    mc = self.rig["mouthCenter"]
                    sq = _about(mc[0], top, sx=0.75 + 0.25 * mouth_open, sy=0.25 + 0.75 * mouth_open)
                    self._draw(painter, pid, head_layer("mouth", sq), min(1.0, mouth_open * 3.0))
            elif pid == "hair_bangs":
                pv = self.parts[pid]["pivot"]
                self._draw(painter, pid, head_layer("hair_bangs", _about(pv[0], pv[1], rot=self.bangs.x)))
            else:
                self._draw(painter, pid, body)
        # Expression brows sit under the bangs; show them faintly through the hair as well
        # (the usual anime trick), otherwise worry / angry brows are hidden.
        if expr.get("brow") and "bangs_front" in parts:
            for side in ("R", "L"):
                pid = "brow_%s_%s" % (side, expr["brow"])
                if pid in parts:
                    self._draw(painter, pid, head_layer("brow"), 0.5)
        # Effect icons (heart, "!", "?") float by the head; drawn upright even when mirrored.
        for name, fx, fy, alpha, scale in pose["fx"]:
            pix = self._fx_pix.get(name)
            if pix is None or alpha <= 0.01:
                continue
            c = head.map(QPointF(fx, fy))
            k = math.sqrt(abs(head.determinant())) / max(1e-6, self._pix_scale) * scale
            w, h = pix.width() * k, pix.height() * k
            painter.setTransform(QTransform())
            painter.setOpacity(min(1.0, alpha))
            painter.drawPixmap(QRectF(c.x() - w / 2, c.y() - h / 2, w, h), pix, QRectF(pix.rect()))
            painter.setOpacity(1.0)
        painter.restore()
