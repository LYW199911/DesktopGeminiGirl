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
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QTransform

from app_paths import ASSETS_DIR
from lang import fonts, original, tr
from ui.hidpi import Job

_RIG_ROOT = os.path.join(ASSETS_DIR, "live2d_rig")
PACK_DIR_V1 = os.path.join(_RIG_ROOT, "hagemi")
PACK_DIR_V2 = os.path.join(_RIG_ROOT, "hagemi_v2")
# Side view (3/4, facing +x) used while walking, built by tools/rig_proto/import_side_parts.py
PACK_DIR_SIDE = os.path.join(_RIG_ROOT, "hagemi_side")
# Whole arms (and ears, tail, seated bodies) drawn in poses the joints cannot reach, built by
# tools/rig_proto/import_gesture_parts.py. Optional: without it the joints do their best.
PACK_DIR_GESTURE = os.path.join(_RIG_ROOT, "hagemi_gesture")
SIDE_ACTIONS = ("walk", "walk_slow", "ninja_run", "push_start", "push_loop", "push_end",
                "sit_enter", "sit_loop", "sit_exit")
# Default ground speed (canvas px/s) of the walks at the default pet size; the widget
# reports the real one in HagemiRig.ground_speed. Leg length (hip to sole) for the stride maths.
SIDE_WALK_SPEED = {"walk": 660.0, "walk_slow": 240.0, "ninja_run": 1650.0,
                   "push_start": 0.0, "push_loop": 240.0, "push_end": 0.0,
                   "sit_enter": 0.0, "sit_loop": 0.0, "sit_exit": 0.0}
SIDE_LEG_LEN = 350.0
# The side reference is drawn with a faint blush; the side face keeps it at this level.
SIDE_BLUSH_BASE = 0.45
# Sitting (side pack), fully seated joint angles (deg, + = clockwise), skirt squash and
#   hair: how far the long hair hangs from straight down (+: toward her back),
#   drop: how far (canvas px) the hips sink, so her seat lands on the sit line,
#   line: how far the sit line (the window edge or floor) is above FEET_Y once seated.
# "edge": on a window's top or bottom edge, seat on the edge, lower legs dangling and swinging.
# "floor": on the ground, legs stretched out flat in front of her.
SIT_STYLES = {
    "edge": {"lean": -4.0, "thigh": -90.0, "far_thigh": 4.0, "knee": 92.0, "swing": 17.0, "foot": -6.0,
             "head": 3.0, "arm_n": 12.0, "fore_n": -14.0, "hand_n": 40.0, "arm_f": 26.0, "fore_f": -10.0,
             "hand_f": 30.0, "tail": -44.0, "skirt": -38.0, "skirt_sy": 0.75, "hair": -2.0,
             "drop": 166.0, "line": 134.0},
    "floor": {"lean": -9.0, "thigh": -90.0, "far_thigh": 3.0, "knee": 0.0, "swing": 0.0, "foot": 0.0,
              "head": 2.0, "arm_n": 28.0, "fore_n": -6.0, "hand_n": 45.0, "arm_f": 36.0, "fore_f": -6.0,
              "hand_f": 40.0, "tail": 52.0, "skirt": -44.0, "skirt_sy": 0.7, "hair": -2.0,
              "drop": 306.0, "line": 0.0},
}
# On the floor with her whole body below the neck swapped for a drawn one once she is down:
# hugging her knees, or typing on a laptop. Cut from drawings made over the "floor" pose.
SIT_STYLES["floor_hug"] = dict(SIT_STYLES["floor"], body="S:body_hug")
SIT_STYLES["floor_laptop"] = dict(SIT_STYLES["floor"], body="S:body_laptop")
SIT_BODY_LEAN = -0.33      # breathing lean (deg) the drawings were made at
# Parts the drawn body replaces
SIDE_LOCK = QRectF(255.0, 520.0, 205.0, 140.0)       # canvas px of the side drawing: the lock of hair over her near shoulder
SIT_BODY_HIDES = {"arm_far", "arm_far_lower", "hand_far", "foot_far", "thigh_far", "shin_far", "foot_near",
                  "thigh_near", "shin_near", "skirt_back", "neck", "torso", "skirt_front", "collar",
                  "arm_near_lower", "arm_near_upper", "hand_near"}
# Gestures: the drawn arm for each side ("both": one drawing of both arms); where it is layered
# ("mid": behind the head and the side locks, "top": in front of everything); how far the jointed
# arm swings out toward it before the swap (deg); how much it rides with the head (0 body, 1 head).
GESTURES = {
    "wave": {"L": "wave_L", "slot": "top", "swing": 60.0, "head": 0.0},
    "wave_out": {"R": "wave_L", "slot": "top", "swing": 60.0, "head": 0.0, "mirror": True},     # with the other hand, from behind an edge
    "cheer": {"L": "cheer_L", "R": "cheer_R", "slot": "mid", "swing": 80.0, "head": 0.0},
    "hips": {"L": "hip_L", "R": "hip_R", "slot": "mid", "swing": 22.0, "head": 0.0},
    "heart": {"both": "heart", "slot": "mid", "swing": 22.0, "head": 0.0},
    "chin": {"R": "chin_R", "slot": "top", "swing": 35.0, "head": 0.55},
    "shy": {"L": "shy_L", "R": "shy_R", "slot": "top", "swing": 35.0, "head": 0.6},
    "point": {"R": "point_R", "slot": "mid", "swing": 60.0, "head": 0.0},
    "rps": {"R": "rock_R", "slot": "top", "swing": 50.0, "head": 0.0},
    "rub": {"R": "rub_R", "slot": "top", "swing": 35.0, "head": 0.8},
    "cover": {"L": "cover_L", "R": "cover_R", "slot": "top", "swing": 35.0, "head": 0.85},
    "goggles": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0},
    "poke": {"R": "poke_R", "slot": "top", "swing": 55.0, "head": 0.0},
    # Holding something: "both hands" props sit between her fists, the others stick out of one fist
    "sign": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:sign", 432.0, 622.0)},
    "game": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:gamepad", 432.0, 662.0)},
    "read": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:diary", 432.0, 652.0)},
    "popcorn": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:popcorn", 432.0, 660.0)},
    "tea": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:cup", 440.0, 655.0)},
    "fish": {"L": "hold_L", "R": "hold_R", "slot": "top", "swing": 25.0, "head": 0.0, "prop": ("P:fish", 432.0, 645.0)},
    "flag": {"R": "rock_R", "slot": "top", "swing": 50.0, "head": 0.0, "prop": ("P:flag", 0.0, 0.0)},
    "inspect": {"R": "rock_R", "slot": "top", "swing": 50.0, "head": 0.0, "prop": ("P:magnifier", 0.0, 0.0)},
}
# What she can wear: head item -> (front layer it is drawn before, side layer it is drawn before).
# The nightcap goes behind ears and hair, the rest sits on top. The scarf is worn with any of them.
HEADWEAR = {"nightcap": ("head_fin_R", "ear_far"), "hat_birthday": ("ahoge", "hair_bun_near"),
            "hat_santa": ("ahoge", "hair_bun_near"), "headphones": ("ahoge", "hair_clip_star")}
# Props with a handle: the point of the drawing she grips, the turn (deg) that lines its handle up
# with the hollow of the fist (which leans 12 deg to her right), flipped or not
FIST = (277.0, 600.0)                 # middle of the hollow in "rock_R"
GRIPS = {"P:magnifier": (-45.0, 46.0, -46.0, False), "P:flag": (40.0, 62.0, -20.0, True)}
SIGN_TEXTS = ("喵~", "加油!", "摸鱼中", "看我!", "休息一下")
# Jetpack: hover height, when the engines catch and when her soles touch down again, nozzles (canvas)
FLY_HOP = 46.0
JET_IGNITE, JET_LIFT, JET_TOUCH = 1.25, 1.65, 0.62
# The body's round shoulder below a raised arm (her right one, canvas px): not there in these drawings
SHOULDER_ENDS = {
    "cheer": ((326.0, 594.0), (340.0, 599.0), (350.0, 604.0), (357.0, 611.0), (357.8, 616.5), (355.8, 619.5), (326.0, 619.5)),
    "point": ((330.0, 602.0), (343.0, 602.0), (360.3, 601.0), (359.6, 608.0), (357.8, 616.5), (355.8, 619.5), (330.0, 619.5)),
}
CHEER_HAND = QRectF(640.0, 320.0, 120.0, 137.0)    # canvas px of "cheer_L": the open hand and its cuff
HIPS_IN = (6.0, 3.0)        # canvas px her arms are set nearer to her body and lower than drawn (the shoulders looked too broad)
# (x, y, angle): the fire splays away from her legs and skirt
JET_NOZZLES = {"front": ((252.0, 752.0, 7.0), (612.0, 752.0, -7.0)), "side": ((282.0, 752.0, 17.0),)}
JET_WIDE = 1.26                       # front: the rockets stand out past her sleeves
JET_BACK = -56.0                      # side: the pack sits further off her back
HANDS_FACE, HANDS_CHEST = 418.0, 655.0   # rows of her hands when she holds the goggles there
RPS_SHOW = 1.5                        # rock-paper-scissors: when the hand is shown
SNEEZE_AT = 1.15
GESTURE_IN, GESTURE_OUT = 0.24, 0.2   # seconds to swing into / out of a gesture
# 3/4 face (side pack): the near eye is narrowed toward its outer corner so it reads as turned,
# the irises follow the gaze inside the eye whites (the far one barely moves sideways), and the
# closed "w" mouth is foreshortened: near lobe full size, far lobe narrowed to SIDE_MOUTH_FAR.
SIDE_NEAR_EYE_SX = 1.0
SIDE_NEAR_EYE_PIVOT = (540.0, 412.0)   # inner corner of the near eye (toward the nose)
SIDE_GAZE = {"near": (1.0, 0.9), "far": (0.25, 0.8)}   # x, y share of the front gaze travel
SIDE_MOUTH_FAR = 1.0
LAP_EYES, LAP_HEAD = 1.7, 9.0          # looking at a laptop on her lap: more travel of the irises, head bent (deg)
# The star hair clip is on her left. Facing right (the side art) that is her far side, where the
# art shows it peeking past the head. Facing left her left side is the near one: the side art's
# clip is hidden and the front clip is drawn on the near temple instead (canvas x, y of its
# pivot, its scale, and its 3/4 horizontal squeeze).
SIDE_NEAR_CLIP = (392.0, 352.0, 0.8, 0.85)
MIRROR_X = QTransform(-1.0, 0.0, 0.0, 1.0, 864.0, 0.0)   # canvas mirror about x = 432
# Sprint flight hop (canvas px) and its phase offset from the legs' widest spread
SPRINT_HOP = 16.0
SPRINT_HOP_PHASE = -0.6
SPRINT_SAMPLES = 24  # phases sampled over a stride to find the lowest safe sprint height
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
    "angry": {"eye": None, "mouth": "pout", "brow": "angry"},
    "sleepy": {"eye": None, "mouth": None, "brow": None},
    "shy": {"eye": None, "mouth": "pout", "brow": "worry", "blush": 1.0},
}
# Expressions with lowered lids: how open the eyes stay (the lid itself moves, see _lid_frame)
EXPRESSIONS["cry"] = {"eye": None, "mouth": "cry", "brow": "worry", "blush": 0.8}
EXPRESSIONS["sneeze"] = {"eye": "squeeze", "mouth": "sneeze", "brow": None, "blush": 0.8}
EXPRESSIONS["drowsy"] = {"eye": None, "mouth": None, "brow": None}
LID_OPEN = {"cry": 0.72, "drowsy": 0.45, "sleepy": 0.5, "angry": 0.66, "shy": 0.62, "effort": 0.6, "helpless": 0.68}
LID_LEVELS = 24                        # steps between open and shut (cached per eye)
BLINK_DUR = 0.2
EXPRESSIONS["think"] = {"eye": None, "mouth": "pout", "brow": None}
EXPRESSIONS["yawn"] = {"eye": None, "mouth": "o", "brow": None}
EXPRESSIONS["asleep"] = {"eye": None, "mouth": None, "brow": None}
EXPRESSIONS["effort"] = {"eye": None, "mouth": "pout", "brow": "angry", "sweat": 1.0}
# Moods kept on her face for a whole line: open eyes, so that she still looks around and blinks
EXPRESSIONS["glad"] = {"eye": None, "mouth": "smile_open", "brow": None, "blush": 0.8}
EXPRESSIONS["smug"] = {"eye": None, "mouth": "smile_open", "brow": "up"}
EXPRESSIONS["curious"] = {"eye": None, "mouth": "o", "brow": "up"}
EXPRESSIONS["idea"] = {"eye": None, "mouth": "smile_open", "brow": "up"}
EXPRESSIONS["sad"] = {"eye": None, "mouth": "cry", "brow": "worry"}
LID_OPEN.update({"smug": 0.64, "sad": 0.7})
# Eyes drawn whole for a mood (gesture pack): how open her own eyes are at that height. She changes
# into and out of them behind a blink, and blinks with her own lids from there.
DRAWN_EYES = {"star": 1.0, "heart": 1.0, "disgust": 0.6, "smirk": 0.62, "teary": 0.88, "guilty": 0.88, "dizzy": 1.0}
EXPRESSIONS["star"] = {"eye": "star", "mouth": "smile_open", "brow": "up", "blush": 0.6}
EXPRESSIONS["heart"] = {"eye": "heart", "mouth": "smile_open", "brow": None, "blush": 1.0}
EXPRESSIONS["disgust"] = {"eye": "disgust", "mouth": "disgust", "brow": None}
EXPRESSIONS["smirk"] = {"eye": "smirk", "mouth": "smirk", "brow": None}
EXPRESSIONS["teary"] = {"eye": "teary", "mouth": "teary", "brow": "worry", "blush": 0.6}
EXPRESSIONS["puffed"] = {"eye": None, "mouth": "puffed", "brow": "angry", "cheeks": True}
EXPRESSIONS["guilty"] = {"eye": "guilty", "mouth": "guilty", "brow": "worry"}
EXPRESSIONS["dizzy"] = {"eye": "dizzy", "mouth": "dizzy", "brow": "worry"}
EXPRESSIONS["drool"] = {"eye": None, "mouth": "drool", "brow": "up", "blush": 0.6}
LID_OPEN.update(DRAWN_EYES)
LID_OPEN["puffed"] = 0.8
# At her usual size brows alone do not tell the moods apart: a sign by her head does, and where she looks
MOOD_FX = {"glad": "fx_note", "smug": "fx_sparkle", "curious": "fx_question", "surprised": "fx_exclaim",
           "helpless": "fx_sweat_drops", "puffed": "fx_anger", "star": "fx_sparkle", "heart": "fx_heart", "idea": "fx_bulb",
           "sleepy": "fx_zzz", "guilty": "fx_sweat_drops", "drool": "fx_heart"}
MOOD_FX_SCALE = {"fx_sparkle": 1.0, "fx_sweat_drops": 1.25, "fx_anger": 1.15}
MOOD_GAZE = {"shy": (0.75, -0.5), "sad": (-0.3, -0.7), "guilty": (0.6, -0.1)}
EXPRESSIONS["helpless"] = {"eye": None, "mouth": "pout", "brow": "worry", "sweat": 1.0}
# The same moods in the side view. Its own mouths where there is one: front mouth -> (part, size); the others are
# the front drawings, narrowed for the turned face and put where her mouth is there.
SIDE_MOUTHS = {"smile_open": ("mouth_happy", 1.0), "o": ("mouth_o", 1.0), "shock": ("mouth_o", 1.3)}
SIDE_MOUTH_AT = (577.0, 473.0, 0.68, 0.95)       # middle of the front mouths there, width, height
SIDE_BROWS = {"up": (0.0, 0.0, -15.0), "worry": (-15.0, 15.0, -6.0), "angry": (32.0, -20.0, 9.0)}    # turn (deg) of the near and the far one, lower (px)
SIDE_CHEEK = (486.0, 462.0, 334.0, 482.0)        # middle of the near puffed cheek, and in the front drawing
SIDE_SWEAT = (452.0, 318.0)                      # from here the drop runs down
SIDE_TEARS = ((492.0, 0.0), (524.0, 0.55), (611.0, 0.3))
SIDE_SIGN = (748.0, 222.0)                       # by her forehead (FRONT_SIGN when she faces us)
FRONT_SIGN = (735.0, 235.0)
VISEMES = ("a", "o", "e", "i", "u")

# Actions the rig can play instead of the old frame packs: name -> length in seconds
# (None = loops until the caller switches away).
ACTIONS = {"idle": None, "happy": 2.2, "shocked": 1.9, "thinking": None, "dangling": None,
           "peek_enter": 2.6, "peek": None, "peek_exit": 1.3,
           "walk": None, "walk_slow": None, "ninja_run": None,
           "sleep_enter": 2.8, "sleep_loop": None, "sleep_wake": 2.2,
           "push_start": 1.4, "push_loop": None, "push_end": 1.3,
           "sit_enter": 0.9, "sit_loop": None, "sit_exit": 0.7,
           "wave": 2.4, "hips": 2.8, "heart": 2.8, "shy": 3.0, "point": 2.4,
           "jetpack_start": 2.5, "jetpack_fly": None, "jetpack_end": 2.6,
           "rps": 3.6, "rub_eye": 2.8, "hide": 3.4, "poke": 2.2, "cry": 4.5, "sneeze": 2.6,
           "sign": 6.0, "game": 12.0, "read": 12.0, "popcorn": 10.0, "tea": 9.0, "fish": 6.0, "flag": 4.0, "inspect": 5.0}
# Peek: horizontal body offsets (canvas px, toward the edge she hides behind). The edge is 320 logical px
# right of the idle centre (the window reaches 15 px past it); she is about 214 logical px wide (-105 .. +109
# around her centre, the head -90 .. +90). The frame packs put the body centre at logical x 570 while
# peeking and 532 when coming out (see dynamic_pet_widget), i.e. 250 and 212 px right of the idle centre.
_CANVAS_PER_LOGICAL = (1120.0 - 34.0) / 301.0
PEEK_EXIT_X = 212.0 * _CANVAS_PER_LOGICAL       # where coming out ends (the widget moves her window by this)
PEEK_ENTER_X = 200.0 * _CANVAS_PER_LOGICAL      # where going in starts
PEEK_HIDE_X = 440.0 * _CANVAS_PER_LOGICAL       # all of her behind the edge, standing up straight
# While she peeks: (offset, body lean, head tilt), leaning out so that mostly her head shows.
# "half": about half her face (an eye, an ear, some hair); "tuck": only the tip of an ear and her ahoge.
PEEK_HALF = (370.0 * _CANVAS_PER_LOGICAL, -26.0, -8.0)
PEEK_TUCK = (436.0 * _CANVAS_PER_LOGICAL, -34.0, -8.0)
PEEK_MORE = (320.0 * _CANVAS_PER_LOGICAL, -22.0, -5.0)      # all of her face, while the mouse is on her (peek_out)
PEEK_X = PEEK_HALF[0]
PEEK_WAIST = 760.0              # canvas row she bends at while she leans out (her legs go in behind the edge)
PEEK_STAY = (8.0, 18.0)         # s she peeks out before she may tuck in again (at random within)
PEEK_TUCK_CHANCE = 0.5          # ... and the chance that she does then (else she only looks about)
PEEK_TUCKED = (3.0, 7.0)        # s she stays tucked in
PEEK_IN, PEEK_OUT = 1.0, 1.6    # s to tuck in, and to come out again (the head first)
PEEK_EXTRAS = {"wave": (0.25, 1.9), "tail": (0.2, 2.3)}      # s from when to when, while she is farther out for the mouse
TAIL_IN, TAIL_SEC = 130.0, 0.22         # deg her tail is turned in behind the edge; s it takes to come and to go
PEEK_NOTICE = 2.0               # s after the mouse was on her before she may tuck in by herself
PEEK_QUICK = 0.25               # s she takes to come out of that for the mouse
PEEK_UNBEND = 0.45              # s to straighten up when pulled out of a peek
# Texture px per screen px. Every part is drawn turned and moved by fractions of a pixel, which smears
# textures of just the screen's size: at 1.5 the outlines stay as crisp as in the drawings.
FINER = 1.5
RGB_FRAMES = 4   # frames in which the rainbow colours get round to every part once
FX_SIZE = 190.0  # canvas px
FX_HALO = ("fx_question",)  # effect icons drawn with a white rim so they read against her hair
VISEME_WEIGHTS = (0.34, 0.2, 0.2, 0.14, 0.12)
# Whole-head follow on top of the parallax. Everything pivots on the neck so the chin stays on
# the collar: a shear (top of the head leans toward the gaze), a slight vertical stretch for a
# nod, and a tilt (deg). The face base itself has no parallax for the same reason.
HEAD_TURN_SHEAR, HEAD_NOD_STRETCH, HEAD_TILT = 0.032, 0.022, 3.5
FACE_TURN = 0.95                       # how far her head goes with the user's (0.55 is her own most)

FACE_LAYERS = {
    "eye_R_lashes_upper": "eye", "eye_L_lashes_upper": "eye",
    "eye_R_closed": "eye", "eye_L_closed": "eye",
    "brow_R": "brow", "brow_L": "brow",
    "mouth_cavity": "mouth", "mouth_tongue": "mouth", "mouth_closed": "mouth",
}
HEAD_LAYERS = {"back_hair", "head_fin_L", "head_fin_R", "face_base", "hair_bangs"} | set(FACE_LAYERS)
# Looking about by herself: while nothing gives her something to look at (gaze_target stays (0, 0)) she
# glances somewhere now and then, stays there, and looks back. Seconds, drawn at random within these.
GLANCE_ACTIONS = ("idle", "sit_loop", "peek")
GLANCE_FIRST, GLANCE_REST = (2.5, 6.0), (5.0, 12.0)      # before the first one, between two
GLANCE_HOLD = (0.8, 2.2)
GLANCE_FAR = 0.55                      # from here on her head goes a little with it, and she may blink
GLANCE_HEAD = 0.3                      # share of the glance her head turns (0.75 when she watches the mouse)
# Jumps: hair, skirt and tail are pressed down on the way up, float up on the way down, and swing once when she
# lands. They follow how fast she rises or falls (canvas px/s); the little bounces of other actions are too slow.
AIR_FROM, AIR_FULL = 95.0, 340.0
AIR_MAX = 1.15
# Being touched (part_at, touch). What she does with her whole body, and how long it takes (s); see _reaction.
# Only while she stands there doing nothing: otherwise just her face, ears, tail and hair answer.
REACTIONS = {"squint": 0.55, "puff": 1.9, "ear_shake": 1.0, "wave": 2.0, "tap": 1.5, "cheer": 1.7, "tickle": 1.3,
             "squirm": 1.9, "stomp": 1.1, "tuck": 1.0, "tail_look": 1.3, "tail_off": 1.8, "glance": 1.0,
             "no": 1.8, "no_more": 2.4, "no_angry": 3.2}
NO = ("no", "no_more", "no_angry")     # hands off: she only moves away and refuses, more firmly each time
TOUCH_AGAIN = 4.0                      # s within which another click counts as "again"
NO_AGAIN = 10.0                        # s she remembers that she said no
STROKE_GAP = 0.35                      # s without a stroke after which the hand has stopped
TAIL_ENOUGH = 4.0                      # s of stroking her tail puts up with
TAIL_WAG = {"front": (27.0, 19.0, 19.0), "side": (20.0, 15.0, 15.0)}     # deg each piece swings to both sides
TAIL_WAG_LAG = 0.75                    # rad each piece is behind the one before it
TAIL_WAG_TIME = 2.6                    # s it takes to calm down
TAIL_CROSS = 3.5                       # s the tail stays put away once she is cross
TAIL_AWAY = {"front": (-125.0, -12.0, -10.0), "side": (105.0, 12.0, 10.0)}      # put away: up behind her back and hair
TOUCH_IGNORED = ("sleep_enter", "sleep_loop", "sleep_wake", "dangling")
CALM_ACTIONS = ("idle", "sit_loop", "sleep_loop", "thinking", "peek")      # see lively()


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


class _Air(Spring):
    """How far hair, skirt and tail are up (+) or down (-) in a jump: 0 and still outside of one."""

    __slots__ = ()

    def step(self, target: float, dt: float, force: float = 0.0) -> float:
        if target == 0.0 and abs(self.x) < 0.004 and abs(self.v) < 0.06:
            self.x = self.v = 0.0
            return 0.0
        n = max(1, math.ceil(dt * 90.0))               # (stiff: long frames in small steps)
        for _ in range(n):
            super().step(target, dt / n, force)
        return self.x

    def at(self) -> float:
        return AIR_MAX * math.tanh(self.x / AIR_MAX) if self.x else 0.0


def _region(pid: str, x: float, y: float):
    """What a drawing is of at a point of it (canvas px as drawn): a name of HagemiRig.part_at, or None to look
    at what is below it (things she wears or holds)."""
    side, pid = pid.startswith("S:") or ":S:" in pid, pid.replace("G:", "").replace("S:", "")
    if pid.startswith(("P:", "J:pack", "J:strap", "O:scarf", "sweat", "tears")):
        return None
    if pid.startswith("O:"):
        return "head"
    if pid.startswith(("tail", "whale_tail")):
        return "tail"
    if pid.startswith(("head_fin_", "ear_")):
        return "ear_R" if pid.endswith(("_R", "_far")) else "ear_L"
    if pid.startswith("back_hair"):
        return "head" if y < 300.0 else "hair"
    if pid.startswith(("bangs", "hair_bangs")):
        if y < 335.0:
            return "head"
        return "face" if y < 510.0 and (430.0 < x < 640.0 if side else 290.0 < x < 575.0) else "hair"
    if pid.startswith(("ahoge", "hair_clip")):
        return "head"
    if pid.startswith("hair_"):
        return "hair"
    if side and pid == "face_base" and y > 535.0:
        return "keep_off"                      # (this drawing has her neck as well)
    if pid.startswith(("face", "eye", "brow", "mouth", "cheeks", "blush", "J:goggles")):
        return "face"
    if pid == "body_hug":
        return "leg" if x > 555.0 and y > 1000.0 else "hand" if 440.0 < x < 650.0 and 870.0 < y < 1000.0 else "keep_off"
    if pid == "body_laptop":
        if x > 600.0 and y < 1040.0:
            return ""                          # the laptop
        return "leg" if x > 620.0 else "hand" if y > 880.0 and x < 650.0 and y < 1035.0 - max(0.0, 480.0 - x) * 0.3 else "keep_off"
    if pid.startswith(("skirt", "torso", "neck", "collar", "body", "charm")):
        return "belly" if 645.0 < y < 710.0 and 368.0 < x < 500.0 and not pid.startswith("charm") else "keep_off"
    if pid.startswith(("leg", "thigh", "shin", "foot")):
        return "leg" if y > 940.0 else "keep_off"
    return "hand"                              # arms, hands and the drawn gestures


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


def _mix(a: QTransform, b: QTransform, k: float) -> QTransform:
    """Transform part of the way (k) from a to b; fine for the few degrees the head moves."""
    if k <= 0.0:
        return a
    def m(f):
        return f(a) + (f(b) - f(a)) * k
    return QTransform(m(QTransform.m11), m(QTransform.m12), m(QTransform.m21), m(QTransform.m22),
                      m(QTransform.dx), m(QTransform.dy))


class _Swap:
    """Eases between drawings: `name` is the one being shown, `k` (0..1) how far it is in. A change
    first takes the current drawing out, then brings the new one in."""

    __slots__ = ("name", "k")

    def __init__(self):
        self.name, self.k = None, 0.0

    def step(self, want, dt: float, t_in: float = GESTURE_IN, t_out: float = GESTURE_OUT):
        if self.name is not None and want != self.name:
            self.k = max(0.0, self.k - dt / t_out)
            if self.k <= 0.0:
                self.name = None
        if self.name is None and want is not None:
            self.name, self.k = want, 0.0
        if self.name is not None and want == self.name:
            self.k = min(1.0, self.k + dt / t_in)

    def new(self) -> float:
        """Opacity of the swapped-in drawing. It is solid before the old one starts to go, so she
        is never see-through in between."""
        return _ease((self.k - 0.35) / 0.2) if self.name is not None else 0.0

    def old(self) -> float:
        return 1.0 - _ease((self.k - 0.5) / 0.15) if self.name is not None else 1.0


class _ArmSwap(_Swap):
    """Arms are cut from one drawing to the other while they move: raised and hanging ones lie far
    apart, so faded into each other she would have four of them."""

    __slots__ = ()

    def new(self) -> float:
        return 1.0 if self.name is not None and self.k >= 0.45 else 0.0

    def old(self) -> float:
        return 1.0 - self.new()



# Her eyes are odd-coloured (right eye red, left eye gold). Mirroring the drawing to face left
# would swap them over, so when mirrored each iris is drawn as its partner: the front irises are
# the same size, so the partner's own art is used (pre-flipped, so its highlights stay put); the
# side irises differ in shape, so the side ones are repainted in the partner's colours.
IRIS_SWAP = {"eye_R_iris": "eye_L_iris", "eye_L_iris": "eye_R_iris",
             "iris_R_small": "iris_L_small", "iris_L_small": "iris_R_small",
             # whole-eye drawings with the iris painted in (half-open, shocked)
             "eye_R_half": "eye_L_half", "eye_L_half": "eye_R_half",
             "eye_R_shock": "eye_L_shock", "eye_L_shock": "eye_R_shock",
             "S:eye_near_iris": "S:eye_far_iris", "S:eye_far_iris": "S:eye_near_iris"}
for _n in DRAWN_EYES:
    IRIS_SWAP["G:eye_R_" + _n], IRIS_SWAP["G:eye_L_" + _n] = "G:eye_L_" + _n, "G:eye_R_" + _n
# Side half-open eyes have the iris painted in and differ in shape from each other: only their
# iris pixels are recoloured, from (own iris, partner iris).
SIDE_IRIS_TINT = {"S:eye_near_half": ("S:eye_near_iris", "S:eye_far_iris"),
                  "S:eye_far_half": ("S:eye_far_iris", "S:eye_near_iris")}


def _recolor_like(img: QImage, ref: QImage) -> QImage:
    """`img` repainted in `ref`'s colours, shade for shade: each pixel takes the colour that `ref`
    has at the same brightness rank, so highlights stay highlights and the dark rim stays dark."""
    import numpy as np

    def arr(q):
        q = q.convertToFormat(QImage.Format.Format_ARGB32)
        a = np.frombuffer(q.constBits().asstring(q.sizeInBytes()), np.uint8).reshape(q.height(), q.bytesPerLine() // 4, 4)
        return a[:, :q.width()].astype(float)              # B, G, R, A

    def luma(a):
        return 0.114 * a[..., 0] + 0.587 * a[..., 1] + 0.299 * a[..., 2]

    a, b = arr(img), arr(ref)
    mb = b[..., 3] > 128
    ref_px = b[mb][:, :3]
    order = np.argsort(luma(b[mb]))
    ref_px = ref_px[order]
    bins = 64                                           # colour at each brightness rank, smoothed
    edges = np.linspace(0, len(ref_px), bins + 1).astype(int)
    lut = np.array([ref_px[edges[k]:max(edges[k] + 1, edges[k + 1])].mean(0) for k in range(bins)])
    ma = a[..., 3] > 0
    la = luma(a)
    vals = np.sort(la[a[..., 3] > 128]) if (a[..., 3] > 128).any() else np.sort(la[ma])
    rank = np.searchsorted(vals, la) / max(1, len(vals))   # 0..1 brightness rank within the iris
    pos = np.clip(rank * bins - 0.5, 0, bins - 1)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, bins - 1)
    f = (pos - lo)[..., None]
    out = a.copy()
    out[..., :3] = lut[lo] * (1 - f) + lut[hi] * f
    out[~ma] = a[~ma]
    buf = np.ascontiguousarray(np.clip(out, 0, 255).astype(np.uint8))
    q = QImage(buf.data, buf.shape[1], buf.shape[0], buf.shape[1] * 4, QImage.Format.Format_ARGB32)
    return q.copy().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def _recolor_iris_pixels(img: QImage, own_iris: QImage, ref_iris: QImage) -> QImage:
    """Recolour only the iris inside a whole-eye drawing (lashes, lids and eye white untouched):
    pixels near `own_iris`'s hue take `ref_iris`'s colours, shade for shade."""
    import numpy as np

    def arr(q):
        q = q.convertToFormat(QImage.Format.Format_ARGB32)
        a = np.frombuffer(q.constBits().asstring(q.sizeInBytes()), np.uint8).reshape(q.height(), q.bytesPerLine() // 4, 4)
        return a[:, :q.width()].astype(float)              # B, G, R, A

    def hsv(a):
        r, g, b = a[..., 2] / 255.0, a[..., 1] / 255.0, a[..., 0] / 255.0
        mx, mn = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
        d = mx - mn
        dd = np.where(d == 0, 1.0, d)
        h = np.where(mx == r, ((g - b) / dd) % 6.0, np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0)) / 6.0
        return np.where(d == 0, 0.0, h) % 1.0, np.where(mx == 0, 0.0, d / np.where(mx == 0, 1.0, mx)), mx

    a, own = arr(img), arr(own_iris)
    m_own = own[..., 3] > 128
    h_own, s_own, _ = hsv(own[m_own])
    hue0 = math.atan2(np.sin(2 * math.pi * h_own[s_own > 0.25]).mean(), np.cos(2 * math.pi * h_own[s_own > 0.25]).mean()) / (2 * math.pi) % 1.0
    h, sat, val = hsv(a)
    dh = np.abs(((h - hue0 + 0.5) % 1.0) - 0.5)
    # soft mask: iris-coloured (hue within ~40 deg), saturated, not the near-black lash line
    w = (np.clip((0.11 - dh) / 0.04, 0, 1) * np.clip((sat - 0.2) / 0.12, 0, 1)
         * np.clip((val - 0.18) / 0.12, 0, 1) * (a[..., 3] > 0))
    if not w.any():
        return img
    # brightness rank measured against the own iris, colour taken at that rank in the partner iris
    def luma(x):
        return 0.114 * x[..., 0] + 0.587 * x[..., 1] + 0.299 * x[..., 2]
    ref = arr(ref_iris)
    ref_px = ref[ref[..., 3] > 128][:, :3]
    ref_px = ref_px[np.argsort(luma(ref_px))]
    bins = 64
    edges = np.linspace(0, len(ref_px), bins + 1).astype(int)
    lut = np.array([ref_px[edges[k]:max(edges[k] + 1, edges[k + 1])].mean(0) for k in range(bins)])
    vals = np.sort(luma(own[m_own][:, :3]))
    rank = np.searchsorted(vals, luma(a)) / max(1, len(vals))
    pos = np.clip(rank * bins - 0.5, 0, bins - 1)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, bins - 1)
    f = (pos - lo)[..., None]
    tinted = lut[lo] * (1 - f) + lut[hi] * f
    out = a.copy()
    out[..., :3] = a[..., :3] * (1.0 - w[..., None]) + tinted * w[..., None]
    buf = np.ascontiguousarray(np.clip(out, 0, 255).astype(np.uint8))
    q = QImage(buf.data, buf.shape[1], buf.shape[0], buf.shape[1] * 4, QImage.Format.Format_ARGB32)
    return q.copy().convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def _foreshorten_x(img: QImage, far: float) -> QImage:
    """Squeeze `img` toward its left (near) edge: the left keeps its scale, the right end is
    drawn at `far` of it (smoothly in between). Same size out; the freed right part is empty."""
    import numpy as np
    q = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    w, h = q.width(), q.height()
    a = np.frombuffer(q.constBits().asstring(q.sizeInBytes()), np.uint8).reshape(h, q.bytesPerLine() // 4, 4)[:, :w].astype(np.float32)
    k = (1.0 - far) / 2.0                     # g(u) = u - k u^2: slope 1 at u=0, `far` at u=1
    out_w = w * (1.0 - k)
    ox = np.arange(w, dtype=np.float32) + 0.5
    inside = ox < out_w
    u = (1.0 - np.sqrt(np.maximum(0.0, 1.0 - 4.0 * k * np.minimum(ox, out_w) / w))) / (2.0 * k)
    sx = np.clip(u * w - 0.5, 0.0, w - 1.0)
    x0 = np.floor(sx).astype(int)
    x1 = np.minimum(x0 + 1, w - 1)
    f = (sx - x0)[None, :, None]
    out = a[:, x0] * (1.0 - f) + a[:, x1] * f
    out[:, ~inside] = 0.0
    buf = np.ascontiguousarray(np.clip(out, 0, 255).astype(np.uint8))
    res = QImage(buf.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied)
    return res.copy()


def _with_halo(img: QImage, r: int) -> QImage:
    """`img` on a white rim `r` px wide (the icon stamped in white around a circle, then itself)."""
    white = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(white)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(white.rect(), QColor(255, 255, 255))
    p.end()
    out = QImage(img.width() + 2 * r, img.height() + 2 * r, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for i in range(16):
        ang = i * math.pi / 8.0
        p.drawImage(QPointF(r + r * math.cos(ang), r + r * math.sin(ang)), white)
    p.drawImage(QPointF(r, r), img)
    p.end()
    return out

def _ease(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def _smooth(cur: float, target: float, rate: float, dt: float) -> float:
    return cur + (target - cur) * (1.0 - math.exp(-rate * dt))


# Changing action eases from the pose she was in (as shown, so an interrupted blend carries on
# smoothly) to the new action's pose over this long (s). Startles stay snappy.
POSE_BLEND = {"shocked": 0.08, "dangling": 0.12, "happy": 0.16, "sleep_enter": 0.45, "sleep_wake": 0.3}
POSE_BLEND_DEFAULT = 0.3
_BLEND_SCALARS = ("hop", "squash", "lean", "lean_at", "tilt", "plant", "tail_amp", "tail_freq", "ear", "closed", "fly")
_BLEND_PAIRS = ("legs", "lift")
# Turning between the front and the side view: both views squeeze toward the body's centre
# line and cross-fade around the midpoint, with a small dip, like a quick turn on the spot.
TURN_DUR = 0.3
TURN_SQUEEZE = 0.42
TURN_DIP = 0.018


def _blend_pose(src: dict, dst: dict, w: float) -> dict:
    """dst with its continuous joint values moved back toward src by (1 - w)."""
    out = dict(dst)
    for k in _BLEND_SCALARS:
        out[k] = src[k] + (dst[k] - src[k]) * w
    for k in _BLEND_PAIRS:
        out[k] = tuple(a + (b - a) * w for a, b in zip(src[k], dst[k]))
    out["arm"] = {s: tuple(a + (b - a) * w for a, b in zip(src["arm"][s], dst["arm"][s])) for s in ("L", "R")}
    return out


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
        # Gesture pack: texture cache keys "G:<id>"
        self.gest = {}
        gest_dir = os.path.join(os.path.dirname(pack_dir), "hagemi_gesture")
        if "leg_L" in self.parts and os.path.exists(os.path.join(gest_dir, "rig.json")):
            with open(os.path.join(gest_dir, "rig.json"), encoding="utf-8") as f:
                for part in json.load(f)["parts"]:
                    path = os.path.join(gest_dir, "parts", part["file"] + ".png")
                    if os.path.exists(path):
                        self.gest[part["id"]] = part
                        self._paths["G:" + part["id"]] = path
        self._walk_ph = 0.0
        self._walk_speed = 0.0
        self.ground_speed = 0.0        # canvas px/s the window is moving (set by the widget)
        self._src = {}      # id -> QImage at full resolution (released after scaling)
        self._pix = {}      # id -> QPixmap pre-scaled to the current pixel scale
        self._job = Job()   # makes them for another screen or size
        self._edged = {}    # id -> (key of its texture, *what _with_edge gives)
        self._pix_swap = {}  # iris id -> recoloured like the other eye (drawn when mirrored)
        self._pix_scale = 0.0
        self._eye_buf = {}  # side -> QImage scratch buffer

        # --- inputs ---
        self.gaze_target = (0.0, 0.0)  # x: +right on screen, y: +up, each in [-1, 1]
        self.talk_level = 0.0          # 0..1 mouth opening request
        self.facing_left = False
        self._iris_small_k = 0.0       # 0 normal iris -> 1 shrunk (surprised), eased both ways
        self._lid_expr = 1.0           # lid height asked for by the expression (LID_OPEN), eased
        self._arc_k = 0.0              # 0..1 open eye -> lids shut -> smiling arcs
        self.lid = 1.0                 # resulting openness: blink, expression, sleep and smile
        self._eye_ov_k = 0.0           # fade of a whole-eye drawing over the eye (shock)
        self._eye_ov_last = None
        self._cheeks_k = {"L": 0.0, "R": 0.0}    # puffed cheeks fading in and out
        self._eye_drawn = None         # key of DRAWN_EYES she is wearing
        self.sit_style = "edge"        # "edge" (window edge, legs dangling) or "floor" (legs out flat)
        self.sit_line = FEET_Y         # canvas row of what she sits on (see SIT_STYLES)
        self.carried = False           # picked up by the mouse while asleep: limbs dangle gently

        # --- state ---
        self.t = 0.0
        self.pace, self.depth = 1.0, 1.0        # of breathing and swaying when nothing happens; two pets differ in it
        self.phase = 0.0                        # s she is ahead in it
        self._carry_k = 0.0            # smoothed `carried`, 0..1
        self._push_step_k = 0.0        # smoothed "taking steps while pushing", 0..1
        self.gx = self.gy = 0.0        # smoothed iris gaze
        self.hx = self.hy = 0.0        # smoothed head turn
        self._down = 0.0               # 0..1 looking down at her lap (typing there)
        self.look_about = True         # her eyes wander while nothing gives her something to look at
        self._rng = random.Random()    # of her own: two pets do not look away together
        self._glance = None            # [from, to, s into it, s of the move, s to stay]; places as in gaze_target
        self._glance_in = None         # s until the next one
        self._gaze_gap = 0.0           # how far her eyes still have to go
        self.blink = 1.0               # eye openness 0..1
        self._next_blink = 1.2
        self._blink_t = -1.0
        self._double_blink = False
        self.mouth = 0.0
        self.face = None               # perception.face_track.Face while the user's face drives hers
        self._face_look = None
        self._face_k = 0.0
        self._face_talk = 0.0          # s for which speech keeps the mouth
        self._face_brows = None        # {"L": [shape, how much], "R": ...} while the user's face moves the brows
        self._face_mouth = None        # [wide, aside] while the user's face moves the mouth
        self.eye_open = {"L": 1.0, "R": 1.0}   # per eye (canvas side), on top of `lid`
        self._pat_t = -1.0
        self._ear_twitch_t = -1.0
        # Peeking (see _peek_step): how far tucked in (offset, lean), toward where, for how long still
        self._peek = {"d": 0.0, "l": 0.0, "to": 0.0, "wait": 10.0, "quick": False}
        self._peek_rng = random.Random()
        self._extra = None              # [which of PEEK_EXTRAS, for how long already]
        self._tail_out = 0.0            # 0..1: her tail is to be seen beside the edge
        self.peek_out = 0.0             # 0..1 from half her face to all of it (the pet moves this)
        self._peek_from = None          # (offset, lean, tilt) where coming out starts
        self.peek_caught = False        # coming out because her window went: startled, in a hurry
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
        # in a jump: light things, the long hair, the end of the tail
        self.air, self.air_hair, self.air_tail = _Air(210.0, 10.0), _Air(130.0, 8.0), _Air(110.0, 7.0)
        self._hop_was = 0.0
        # being touched
        self._drawn = []               # [(texture key, transform)] of the last picture, from the back to the front
        self._drawn_base = None
        self._masks = {}               # texture key -> (what is opaque in it, small; width, height)
        self._hand_at = 1.0            # -1 / 1: which side of what she is touched on (canvas)
        self._touched = False          # something of all this is still going on
        self._react = None             # [key of REACTIONS, s into it, side of the hand, turn (0, 1, ...)]
        self._react_pose = [0.0] * 6   # what it adds, eased: lean, tilt, dx, squash, lift of the legs
        self._clicks = {}              # part -> [how often in a row, self.t of the last time]
        self._no = [0, -99.0]          # the same for "hands off"
        self._stroke = None            # [part, s since the last stroke, s in all, way since the last frame (px), speed]
        self._ear_flick = {"L": -1.0, "R": -1.0}   # s into two quick twitches of one ear
        self._ear_fold = {"L": 0.0, "R": 0.0}      # 0..1 pressed down by the hand
        self._wink = {"L": 0.0, "R": 0.0}          # s an eye stays shut
        self._touch_blush = 0.0
        self._touch_heart = 0.0
        self._tail_sore = 0.0          # s for which her tail stays put away
        self._tail_away = 0.0          # 0..1: how far it is put away
        self._wag, self._wag_ph, self._wag_left = 0.0, 0.0, 0.0      # wagging: how much, where in the swing, s to go
        self.sweep = {"L": _Air(60.0, 5.0), "R": _Air(60.0, 5.0)}      # long hair pushed aside (deg)
        self.leg_l_angle = 0.0   # hip rotation (deg), driven by actions such as dangling / walking
        self.leg_r_angle = 0.0
        self.blush_level = 0.0
        self.ahoge = Spring(70.0, 4.5)
        self.expression = None          # key of EXPRESSIONS, or None
        self._expr_left = -1.0          # seconds until the expression clears (<0: held)
        self.mood = None                # key of EXPRESSIONS shown whenever nothing else is, or None
        self._mood_fx = [None, 0.0]     # sign being shown, how far it is in
        self._brow_side = [0.0, 0.0, 0.0, 0.0]    # brows in the side view: as SIDE_BROWS, and how much they show
        self._signs = None              # while she turns: view -> where its signs are (drawn once, on the way between)
        self.viseme = "a"
        self._talk_prev = 0.0
        self.breath = 0.0
        self.music = None                       # (how much, beats 0..2, s a beat): she sways with music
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
        self._blend_from = None        # pose shown when the action last changed
        self._blend_t = 0.0
        self._blend_dur = POSE_BLEND_DEFAULT
        self._view = "front"           # view being turned to (or shown)
        self._turn_u = 1.0             # 0..1 progress of the turn into _view; 1 = not turning
        self._side_still = False       # draw the side view standing still (turning away from it)
        self._gesture = _ArmSwap()     # arm drawing (GESTURES key)
        self._ear_shape = _Swap()      # "flat" / "droop"
        self._puff = _Swap()           # bristling tail
        self._sit_body = _Swap()       # drawn seated body
        self.headwear = None           # key of HEADWEAR, or None
        self.operator_mode = False     # True in Full Control operator mode (radio mic + LED + typing)
        self.operator_state = "idle"   # "idle" | "listening" | "running"
        self.scarf = False
        self.sleep_cap = True          # puts the nightcap on by herself while asleep
        self._hat = _Swap()            # headwear being shown
        self._scarf = _Swap()
        self.sign_text = ""            # what the sign says (empty: one of SIGN_TEXTS)
        self._rps = "rock"             # what she will show this round
        self.fly_v = (0.0, 0.0)        # flying speed (forward, up), each about -1..1, set by the widget
        self.fly_carry = False         # flying with a window held over her head
        self._fv = [0.0, 0.0]          # the same, smoothed
        self._fly_side = False         # flying mostly sideways: shown side-on
        self._jet = _Swap()            # jetpack on her back
        self._goggles = 0.0            # eased pose["goggles"]
        self._gog_at = 0.0             # where they are: 0 on her eyes, 1 held at her chest
        self._thrust = 0.0
        self.palette = {}              # colour group -> "#rrggbb" or "rgb" (see rig_palette)
        self._tints = {}               # (texture key, mirrored) -> rig_palette.Tint
        self._frame = 0                # frames painted (the rainbow repaints some of the parts in each)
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
        for fx_dir in (os.path.join(self.pack_dir, "fx"), os.path.join(os.path.dirname(self.pack_dir), "hagemi_gesture", "fx")):
            if not os.path.isdir(fx_dir):
                continue
            for fn in os.listdir(fx_dir):
                if fn.endswith(".png"):
                    img = QImage(os.path.join(fx_dir, fn))
                    if not img.isNull():
                        self._fx_src[fn[:-4]] = img

    def prepare(self, pixel_scale: float, wait: bool = True):
        """Pre-scale textures for `pixel_scale` device px per canvas px (cached). wait=False: another
        size is made in the background, and the textures there are stay in use until it is ready."""
        scale = min(1.0, max(0.05, pixel_scale * FINER))
        if self._pix and abs(scale - self._pix_scale) < 0.08 * scale:
            return
        if wait or not self._pix:
            self._use_textures(scale, self._scaled_parts(scale))
            return
        done = self._job.run(lambda: (scale, self._scaled_parts(scale)))
        if done:
            self._use_textures(*done)

    def _scaled_parts(self, pixel_scale: float) -> dict:
        """id -> picture at that scale. Also runs in a thread."""
        out = {}
        for pid, path in self._paths.items():
            src = self._src.get(pid)
            if src is None:  # textures were released; reload this one
                src = QImage(path).convertToFormat(
                    QImage.Format.Format_ARGB32_Premultiplied)
            w = max(1, round(src.width() * pixel_scale))
            h = max(1, round(src.height() * pixel_scale))
            out[pid] = src.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
        return out

    def _use_textures(self, pixel_scale: float, imgs: dict):
        self._pix_scale = pixel_scale
        self._pix = {pid: QPixmap.fromImage(img) for pid, img in imgs.items()}
        if "S:mouth_closed" in self._pix and SIDE_MOUTH_FAR < 0.99:
            try:
                self._pix["S:mouth_closed"] = QPixmap.fromImage(_foreshorten_x(self._pix["S:mouth_closed"].toImage(), SIDE_MOUTH_FAR))
            except Exception as e:
                print(f"[Live2DRig] mouth foreshortening failed: {e}")
        self._pix_swap = {}
        for pid, ref in IRIS_SWAP.items():
            if pid in imgs and ref in imgs:
                try:
                    if pid.startswith("S:"):
                        img = _recolor_like(imgs[pid], imgs[ref])
                    else:
                        img = imgs[ref].mirrored(True, False)
                    self._pix_swap[pid] = QPixmap.fromImage(img)
                except Exception as e:  # recolouring is cosmetic; never let it break the rig
                    print(f"[Live2DRig] iris recolour failed for {pid}: {e}")
        for pid, (own, ref) in SIDE_IRIS_TINT.items():
            if pid in imgs and own in imgs and ref in imgs:
                try:
                    self._pix_swap[pid] = QPixmap.fromImage(_recolor_iris_pixels(imgs[pid], imgs[own], imgs[ref]))
                except Exception as e:
                    print(f"[Live2DRig] iris recolour failed for {pid}: {e}")
        self._tints.clear()
        self._edged.clear()
        if self.palette:
            self._apply_palette()
        self._src.clear()  # keep only the display-sized copies in memory
        self._eye_buf.clear()
        self._fx_pix.clear()
        fx_px = max(8, round(FX_SIZE * pixel_scale))
        for name, img in self._fx_src.items():
            img = img.scaled(fx_px, fx_px, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            if name in FX_HALO:
                img = _with_halo(img, max(2, round(fx_px * 0.05)))
            self._fx_pix[name] = QPixmap.fromImage(img)

    # ------------------------------------------------------------------ colours
    def set_palette(self, palette):
        """{"hair" | "eye_R" | "eye_L" | "clothes": "#rrggbb" or "rgb"}; left out: as drawn."""
        from ui.rig_palette import clean
        new = clean(palette)
        if new != self.palette:
            self.palette = new
            if self._pix:
                self._apply_palette()

    def _apply_palette(self):
        from ui.rig_palette import RGB, Tint, group_of, other_eye
        try:
            for mirrored, table in ((False, self._pix), (True, self._pix_swap)):
                for pid in table:
                    own = group_of(pid)
                    group = other_eye(own) if mirrored else own
                    colour, tint = self.palette.get(group), self._tints.get((pid, mirrored))
                    if colour is None:
                        if tint is not None:
                            table[pid] = tint.original
                            del self._tints[(pid, mirrored)]
                        continue
                    if tint is None:
                        r = self._part_rect(pid)
                        tint = Tint(table[pid], group, "iris" in pid, r.y(), r.height(), pid.startswith("G:eye_"))
                        self._tints[(pid, mirrored)] = tint
                    table[pid] = tint.rainbow(self._rgb_phase()) if colour == RGB else tint.solid(colour)
        except Exception as e:  # colours are cosmetic; never let them break the rig
            print(f"[Live2DRig] recolouring failed: {e}")

    def _rgb_phase(self) -> float:
        from ui.rig_palette import RGB_PERIOD
        return self.t / RGB_PERIOD

    def _texture(self, pid: str) -> QPixmap:
        """Texture to draw now: mirrored eye colours, and the rainbow moved on if it is due."""
        mirrored = self.facing_left and pid in self._pix_swap
        table = self._pix_swap if mirrored else self._pix
        tint = self._tints.get((pid, mirrored)) if self._tints else None
        if tint is not None and tint.phase is not None:
            phase = self._rgb_phase()
            # A part of them in each frame: a few frames apart is far too little to see
            if phase != tint.phase and ((self._frame + len(pid)) % RGB_FRAMES == 0 or abs(phase - tint.phase) > 0.012):
                table[pid] = tint.rainbow(phase)
        return table[pid]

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
            if self.action in SIDE_ACTIONS and name not in SIDE_ACTIONS and self.side is not None:
                # Leaving a side-view action for any front one (idle, or "thinking" when she
                # arrives somewhere and starts a critique): brake to a stop side-on, then turn.
                self._side_settle_from_ninja = self.action == "ninja_run"
                self._side_settle_dur = 0.62 if self._side_settle_from_ninja else 0.32
                self._side_settle_t = self._side_settle_dur
            elif name in SIDE_ACTIONS:
                self._side_settle_t = 0.0
            # otherwise a settle already under way (idle -> thinking mid-brake) carries on
            if self.action == "dangling" and not name.startswith("sleep") and self._blink_t < 0:
                self._blink_t = 0.0             # put down: one blink, then the eyes open wide again
                self._double_blink = False
            self._blend_from = self.pose
            self._blend_t = 0.0
            self._blend_dur = POSE_BLEND.get(name, POSE_BLEND_DEFAULT)
            if self.action in ("peek_enter", "peek") and name != "peek_exit":
                self._blend_dur = max(self._blend_dur, PEEK_UNBEND)      # (pulled out while bent far over)
            if name == "peek_exit":
                self._peek_from = (self.pose["dx"], self.pose["lean"], self.pose["tilt"]) if self.action in ("peek", "peek_enter") else None
            elif name in ("peek_enter", "peek"):
                self.peek_caught = False
                self._peek.update(d=0.0, l=0.0, to=0.0, wait=self._peek_rng.uniform(*PEEK_STAY))
            self.action = name
            self.action_t = 0.0
            if name == "jetpack_start":
                self._fly_side = False
            if name == "rps":
                self._rps = random.choice(("rock", "paper", "scissors"))
            elif name == "sign" and not self.sign_text:
                self.sign_text = tr(random.choice(SIGN_TEXTS))

    # ------------------------------------------------------------------ peeking
    def _peek_now(self):
        """(offset, lean, tilt) of the held peek: between half her face out and tucked in, or farther out."""
        d, l = _ease(self._peek["d"]), _ease(self._peek["l"])
        return tuple(half + (tuck - half) * u + (more - half) * self.peek_out
                     for half, tuck, more, u in zip(PEEK_HALF, PEEK_TUCK, PEEK_MORE, (d, l, l)))

    def peek_notice(self):
        """The mouse is on her: tucked in, she comes out at once, and does not tuck in again just then."""
        if self.action == "peek":
            pk = self._peek
            pk["to"], pk["wait"], pk["quick"] = 0.0, max(pk["wait"], PEEK_NOTICE), True

    def peek_extra(self, name: str | None):
        """Beside an edge she waves, or shows her tail and wags it, once ("wave", "tail"); None: away with it at once."""
        self._extra = [name, 0.0] if name in PEEK_EXTRAS and self.action == "peek" else None

    def _extra_step(self, dt: float):
        if self._extra:
            self._extra[1] += dt
            if self.action != "peek" or self._extra[1] > PEEK_EXTRAS[self._extra[0]][1] + 0.3:
                self._extra = None
        out = self._extra_now() == "tail"
        self._tail_out = (0.0 if not self.action.startswith("peek") else
                          min(1.0, self._tail_out + dt / TAIL_SEC) if out else max(0.0, self._tail_out - dt / TAIL_SEC))

    def _extra_now(self):
        if self._extra:
            since, until = PEEK_EXTRAS[self._extra[0]]
            if since < self._extra[1] < until:
                return self._extra[0]
        return None

    def perk_up(self):
        """Hanging head down she notices the mouse: her ears twitch and her ahoge swings."""
        self._ear_flick = {"L": 0.0, "R": 0.0}
        self._touched = True
        self.ahoge.v += self._rng.choice((-1.0, 1.0)) * 70.0

    def _peek_step(self, dt: float):
        """Now and then she tucks in until only an ear and her ahoge show, and slowly peeks out again."""
        pk = self._peek
        pk["wait"] -= dt
        if pk["wait"] <= 0.0:
            rng = self._peek_rng
            if pk["to"] > 0.5:
                pk["to"], pk["wait"] = 0.0, rng.uniform(*PEEK_STAY)
            elif rng.random() < PEEK_TUCK_CHANCE:
                pk["to"], pk["wait"] = 1.0, rng.uniform(*PEEK_TUCKED) + PEEK_IN
            else:
                pk["wait"] = rng.uniform(*PEEK_STAY)
        # In: the body first, the head lingers out a moment. Out: the head first, the body follows.
        out = pk["to"] < 0.5
        for key, sec in (("d", PEEK_OUT if out else PEEK_IN * 0.8), ("l", PEEK_OUT * 0.55 if out else PEEK_IN)):
            step = dt / sec
            step *= sec / PEEK_QUICK if out and pk["quick"] else 1.0
            pk[key] = max(pk["to"], pk[key] - step) if out else min(pk["to"], pk[key] + step)
        pk["quick"] = pk["quick"] and max(pk["d"], pk["l"]) > 0.0

    def _peek_pose(self, p: dict, a: str, u: float, t: float):
        """Going behind an edge, peeking out from it, and coming out. Offsets toward the edge, leans away from it."""
        hx, hl, ht = PEEK_HALF
        p["lean_at"] = PEEK_WAIST
        if a == "peek_enter":                   # two careful steps, a duck behind it, then her head comes out first
            p["arm"] = {"L": (-8.0, -22.0, 0.0), "R": (-8.0, -22.0, 0.0)}      # hands drawn in, tiptoeing
            p["tail_amp"], p["ear"] = 0.5, 4.0
            near = PEEK_ENTER_X + 0.55 * (PEEK_HIDE_X - PEEK_ENTER_X)
            if u < 0.9:
                i, f = divmod(u / 0.45, 1.0)    # step i (0, 1), f into it
                go = _ease(f / 0.85)
                p["dx"] = PEEK_ENTER_X + (near - PEEK_ENTER_X) * (i + go) / 2.0
                lift = 18.0 * math.sin(math.pi * min(1.0, f / 0.85))
                p["lift"] = (lift, 0.0) if i == 0 else (0.0, lift)
                p["hop"] = 5.0 * math.sin(math.pi * min(1.0, f / 0.85))
                p["plant"] = 1.0
                p["lean"] = 3.0
                p["squash"] = 0.02 * math.sin(math.pi * min(1.0, f / 0.85))
            elif u < 1.3:                       # a little crouch and a quick duck behind it
                f = (u - 0.9) / 0.4
                p["dx"] = near + (PEEK_HIDE_X - near) * _ease((f - 0.25) / 0.75)
                p["squash"] = 0.05 * math.sin(math.pi * min(1.0, f / 0.5)) if f < 0.5 else 0.0
                p["hop"] = 12.0 * math.sin(math.pi * max(0.0, f - 0.3) / 0.7)
                p["lean"] = 3.0 + 4.0 * math.sin(math.pi * f)
            elif u < 1.75:
                p["dx"] = PEEK_HIDE_X
            else:
                k_head = _ease((u - 1.75) / 0.5)
                k_body = _ease((u - 1.9) / 0.7)
                p["dx"] = PEEK_HIDE_X + (hx - PEEK_HIDE_X) * k_body
                p["lean"] = hl * k_head
                p["tilt"] = ht * _ease((u - 1.85) / 0.55)
                p["arm"] = {"L": (-8.0 * (1 - k_body), -22.0 * (1 - k_body), 0.0), "R": (-8.0, -22.0 - 8.0 * k_body, 0.0)}
        elif a == "peek":
            dx, lean, tilt = self._peek_now()
            p["dx"] = dx
            p["lean"] = lean + 1.2 * math.sin(t * 0.9)
            p["tilt"] = tilt + 2.0 * math.sin(t * 0.7 + 1.0)
            p["arm"] = {"L": (0.0, 0.0, 0.0), "R": (-8.0, -30.0, 0.0)}
            p["tail_amp"] = 0.5
            p["ear"] = 3.0 * self._peek["l"] - 4.0 * self.peek_out
            if self._extra_now() == "wave":
                p["gesture"], p["expr"] = "wave_out", "happy"
        else:                                   # peek_exit: a look, a crouch, a little jump out, a soft landing
            fx, fl, ft = self._peek_from or (hx, hl, ht)
            caught = self.peek_caught
            look, crouch, up, down = (0.35, 0.47, 0.98, 1.3) if caught else (0.22, 0.4, 0.94, 1.3)
            hop_h = 52.0 if caught else 40.0
            # (still bent out where the jump starts: standing up there would put her back behind the edge)
            x1, l1, t1 = (fx, 0.4 * fl, 0.0) if caught else (fx - 22.0, fl - 3.0, ft)
            x2, l2 = x1 - 30.0, 0.75 * l1
            if u < look:                        # a look out (or frozen with fright)
                k = _ease(u / look)
                p["dx"] = fx + (x1 - fx) * k
                p["lean"] = fl + (l1 - fl) * k
                p["tilt"] = ft + (t1 - ft) * k
                if caught:
                    p["squash"] = 0.06 * max(0.0, 1.0 - abs(u - 0.05) / 0.06)
                    p["ear"], p["ears"], p["puff"], p["expr"] = -12.0, "flat", True, "shock"
                    p["arm"] = {"L": (48.0 * k, -10.0 * k, 0.0), "R": (48.0 * k, -10.0 * k, 0.0)}
                    p["fx"] = [("fx_exclaim", 610.0, 150.0, _ease(u / 0.1), 0.7)]
                else:
                    p["arm"] = {"L": (0.0, 0.0, 0.0), "R": (-8.0, -30.0, 0.0)}
                    p["ear"] = -4.0 * k
            elif u < crouch:                    # gathers herself: knees in, arms back
                f = _ease((u - look) / (crouch - look))
                p["dx"] = x1 + (x2 - x1) * f
                p["squash"] = 0.07 * f
                p["lean"] = l1 + (l2 - l1) * f
                p["tilt"] = t1 * (1.0 - f)
                p["arm"] = {"L": (-25.0 * f, 10.0, 0.0), "R": (-25.0 * f, 10.0, 0.0)}
                if caught:
                    p["ears"], p["puff"], p["expr"] = "flat", True, "shock"
            elif u < up:                        # in the air, along an arc
                f = (u - crouch) / (up - crouch)
                p["dx"] = x2 + (PEEK_EXIT_X - x2) * 0.5 * (f + _ease(f))        # (no fast middle: a leap)
                p["hop"] = hop_h * math.sin(math.pi * f)
                p["squash"] = -0.035 * math.sin(math.pi * f / 0.4) if f < 0.4 else 0.0
                p["lean"] = l2 * (1.0 - _ease(f / 0.7)) - 6.0 * math.sin(math.pi * f)
                tuck = 16.0 * math.sin(math.pi * f)
                p["lift"] = (tuck, 0.8 * tuck)
                p["plant"] = 1.0
                p["legs"] = (-5.0 * math.sin(math.pi * f), 5.0 * math.sin(math.pi * f))
                if caught:
                    flail = math.sin(u * 30.0)
                    p["arm"] = {"L": (44.0 + 12.0 * flail, -8.0, 10.0 * flail), "R": (44.0 - 12.0 * flail, -8.0, -10.0 * flail)}
                    p["ears"], p["puff"], p["expr"] = "flat", True, "shock"
                else:
                    p["arm"] = {"L": (36.0 * math.sin(math.pi * f), -6.0, 0.0), "R": (36.0 * math.sin(math.pi * f), -6.0, 0.0)}
                    p["expr"] = "happy"
            else:                               # lands: pressed down, springs back, settles
                f = (u - up) / (down - up)
                p["dx"] = PEEK_EXIT_X
                p["squash"] = (0.08 if caught else 0.06) * math.exp(-5.0 * f) * math.cos(math.pi * 2.2 * f)
                p["lean"] = 2.5 * math.exp(-4.0 * f) * math.sin(math.pi * 2.0 * f)
                settle = 1.0 - _ease(f)
                p["arm"] = {"L": (25.0 * settle, -12.0 * settle, 0.0), "R": (25.0 * settle, -12.0 * settle, 0.0)}
                if caught:
                    p["tilt"] = 4.0 * math.sin(f * 14.0) * settle
                    p["expr"] = "helpless"
                else:
                    p["expr"] = "happy" if f < 0.5 else None
            p["tail_amp"], p["tail_freq"] = (1.6, 2.2) if caught else (1.2, 1.4)

    @staticmethod
    def _rest_pose() -> dict:
        return {"dx": 0.0, "hop": 0.0, "squash": 0.0, "lean": 0.0, "lean_at": FEET_Y, "tilt": 0.0,
                "arm": {"L": (0.0, 0.0, 0.0), "R": (0.0, 0.0, 0.0)},  # (raise outward, elbow, wrist) deg
                "legs": (0.0, 0.0), "lift": (0.0, 0.0), "plant": 0.0, "side": False, "tail_amp": 1.0, "tail_freq": 1.0, "ear": 0.0,
                "expr": None, "gaze": None, "gaze_c": None, "down": 0.0, "closed": 0.0, "fx": [], "push": None, "sit": None,
                "gesture": None, "ears": None, "puff": False,
                # jetpack: how airborne, pack on, goggles (0 / 1) and where (see _gog_at), fire, smoke puffs
                "fly": 0.0, "jet": False, "goggles": 0.0, "gog_at": None, "thrust": 0.0, "smoke": []}

    def _sleep_carry(self, p: dict, k: float):
        """Carried while asleep: the dangling sway, but limp and slow, and she stays asleep."""
        env = self._carry_k * k
        if env <= 0.001:
            return
        t = self.t
        kick = math.sin(t * 3.4)
        p["legs"] = (-(4.0 + 3.0 * kick) * env, (4.0 - 3.0 * kick) * env)
        sway = math.sin(t * 3.0)
        aL, eL, wL = p["arm"]["L"]
        aR, eR, wR = p["arm"]["R"]
        p["arm"] = {"L": (aL + (12.0 + 7.0 * sway) * env, eL - 8.0 * env, wL + 6.0 * sway * env),
                    "R": (aR + (12.0 - 7.0 * sway) * env, eR - 8.0 * env, wR - 6.0 * sway * env)}
        p["squash"] -= 0.008 * env
        p["tail_amp"] += 0.6 * env
        p["tail_freq"] += 0.5 * env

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
            if 0.05 < u < 1.95:
                p["gesture"] = "cheer"
            p["legs"] = (-spread, spread)   # closed on takeoff/landing, open in mid-air
            p["tail_amp"], p["tail_freq"] = 1.0 + 1.3 * env, 1.0 + 1.6 * env
            p["ear"] = -6.0 * env
            p["expr"] = self.mood if self.mood in ("star", "heart") else "happy"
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
            raise_ = 54.0 * jolt - 24.0 * settle
            p["arm"] = {"L": (raise_, -10.0 * jolt + 4.0 * settle, shake),
                        "R": (raise_, -10.0 * jolt + 4.0 * settle, -shake)}
            p["tilt"] = shake
            p["tail_amp"], p["tail_freq"] = 0.35, 2.5
            p["ear"] = -14.0 * jolt * (1.0 - 0.5 * settle)
            p["expr"] = "shock"
            p["ears"], p["puff"] = "flat", True
            pop = _ease(u / 0.15) * _ease((1.9 - u) / 0.3)
            p["fx"] = [("fx_exclaim", 610.0, 150.0 - 10.0 * _ease(u / 0.2), pop, 0.6 + 0.5 * _ease(u / 0.12))]
        elif a == "thinking":
            env = _ease(u / 0.4)
            p["tilt"] = 7.0 * env
            p["lean"] = 1.2 * math.sin(t * 0.9) * env
            if "chin_R" in self.gest:
                # Chin in her hand, head leaning onto it
                p["gesture"] = "chin"
                p["tilt"] = (-4.0 + 1.5 * math.sin(t * 0.9)) * env
                p["arm"] = {"L": (6.0 * env, 0.0, 0.0), "R": (0.0, 0.0, 0.0)}
            else:
                # The jointed arms sit behind the torso, so a hand-to-chin pose would vanish: one
                # hand lifts a little at the side instead, tapping slowly.
                p["arm"] = {"L": (6.0 * env, 0.0, 0.0),
                            "R": (14.0 * env, -38.0 * env, (-14.0 + 6.0 * math.sin(t * 3.0)) * env)}
            p["tail_amp"], p["tail_freq"] = 0.7, 0.7
            p["expr"] = "think"
            # Eyes follow the cursor while it moves; otherwise she looks up, lost in thought
            p["gaze"] = None if self.gaze_target != (0.0, 0.0) else (-0.45, 0.75)
            # "?" pops in above-left of the head (clear of the ear and inside the window), then bobs
            bob = 7.0 * math.sin(t * 2.2)
            pop = 1.0 + 0.28 * math.sin(math.pi * min(1.0, u / 0.35)) if u < 0.35 else 1.0
            p["fx"] = [("fx_question", 112.0, 232.0 + bob, env, 1.3 * pop * (0.55 + 0.45 * env))]
        elif a == "dangling":
            env = _ease(u / 0.25)
            kick = math.sin(t * 7.5)
            p["legs"] = (-(6.0 + 5.0 * kick) * env, (6.0 - 5.0 * kick) * env)  # alternate, never crossing
            flail = math.sin(t * 9.0)
            p["arm"] = {"L": ((32.0 + 12.0 * flail) * env, -6.0 * env, 10.0 * flail),
                        "R": ((32.0 - 12.0 * flail) * env, -6.0 * env, -10.0 * flail)}
            p["squash"] = -0.010 * env  # gentle hanging stretch without thinning chibi proportions
            p["tail_amp"], p["tail_freq"] = 1.6, 1.8
            p["ear"] = 8.0 * env
            p["ears"] = "droop"
            p["expr"] = "helpless"
        elif a in ("peek_enter", "peek", "peek_exit"):
            self._peek_pose(p, a, u, t)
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
            self._sleep_carry(p, drop)
        elif a == "sleep_loop":
            br = math.sin((t * self.pace + self.phase) * 2 * math.pi / 4.2)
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
            self._sleep_carry(p, 1.0)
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
            if stretch > 0.25:
                p["gesture"] = "cheer"
        elif a in ("wave", "hips", "heart", "shy", "point"):
            # Held gestures: the drawn arms do the work, the body adds a little life
            length = ACTIONS[a]
            env = _ease(u / 0.3) * _ease((length - u) / 0.35)
            p["gesture"] = a if u < length - GESTURE_OUT - 0.05 else None
            if a == "wave":
                p["tilt"] = 4.0 * env
                p["arm"]["L"] = (40.0 * env, -20.0 * env, 14.0 * math.sin(u * 11.0) * env)
                p["squash"] = -0.012 * env * abs(math.sin(u * 5.5))
                p["tail_amp"], p["tail_freq"] = 1.0 + 0.8 * env, 1.0 + env
                p["expr"] = "happy" if 0.2 < u < length - 0.4 else None
            elif a == "hips":
                p["lean"] = -1.5 * env
                p["tilt"] = -4.0 * env
                p["squash"] = -0.02 * env * _ease(u / 0.4) + 0.03 * max(0.0, 1.0 - abs(u - 0.25) / 0.15)
                p["tail_amp"], p["tail_freq"] = 1.5, 1.5
                p["ear"] = -5.0 * env
            elif a == "heart":
                beat = max(0.0, math.sin(u * 7.0)) ** 2
                p["tilt"] = 5.0 * math.sin(u * 2.2) * env
                p["squash"] = -0.012 * beat * env
                p["expr"] = "happy" if 0.2 < u < length - 0.4 else None
                p["tail_amp"], p["tail_freq"] = 1.6, 1.8
                for i_, (x_, d_) in enumerate(((190.0, 0.4), (680.0, 0.8), (250.0, 1.25))):
                    v = (u - d_) / 1.15
                    if 0.0 < v < 1.0:
                        p["fx"].append(("fx_heart", x_ + 16.0 * math.sin(v * 6.0 + i_), 560.0 - 300.0 * v,
                                        _ease(v / 0.15) * _ease((1.0 - v) / 0.4), 0.45 + 0.3 * v))
            elif a == "shy":
                p["tilt"] = 4.0 * math.sin(u * 4.2) * env
                p["lean"] = 1.2 * math.sin(u * 4.2 + 0.6) * env
                p["squash"] = 0.018 * env
                p["expr"] = "shy"
                p["ears"] = "droop"
                p["tail_amp"], p["tail_freq"] = 1.3, 2.0
            else:
                p["lean"] = -2.0 * env
                p["tilt"] = -3.0 * env
                p["gaze_c"] = (-0.85, 0.0) if 0.1 < u < length - 0.3 else None
                p["ear"] = -6.0 * env
        elif a in ("rps", "rub_eye", "hide", "poke", "cry", "sneeze", "sign", "game", "read", "popcorn", "tea", "fish",
                   "flag", "inspect"):
            self._second_batch_pose(a, u, t, p)
        elif a in ("jetpack_start", "jetpack_fly", "jetpack_end"):
            self._jetpack_pose(a, u, t, p)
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
            # With the side pack she pushes side-on: (reach, strain, stepping) for _paint_side
            p["side"] = self.side is not None
            p["push"] = (k, strain, 1.0 if a == "push_loop" else 0.0)
        elif a in ("sit_enter", "sit_loop", "sit_exit"):
            if a == "sit_enter":
                k = _ease(u / 0.9)
            elif a == "sit_exit":
                k = 1.0 - _ease(u / 0.7)
            else:
                k = 1.0
            p["side"] = self.side is not None
            p["sit"] = k
            p["tail_amp"], p["tail_freq"] = 0.6, 0.6
            if a == "sit_loop" and self._sit_body.name == "S:body_laptop":
                # Eyes on the screen on her lap: far down, the head bent and the lids a little lower
                p["gaze_c"] = (0.45, -0.9)
                p["down"] = down = _ease(u / 0.5)
                p["closed"] = 0.2 * down
            elif a == "sit_loop" and self._sit_body.name == "S:body_hug":
                p["ears"] = "droop"
        return p

    def _jetpack_pose(self, a: str, u: float, t: float, p: dict):
        """Goggles down, ignition and lift-off; flying; touch-down and packing up."""
        def puffs(x, y, t0, dur, size, seed):
            v = (u - t0) / dur
            if 0.0 < v < 1.0:
                p["smoke"].append((x, y, v, size, seed))
        vx, vy = self._fv
        if a == "jetpack_start":
            p["jet"] = u > 0.12
            # Goggles held at her chest, then lifted to her eyes
            p["goggles"] = 1.0 if u > 0.3 else 0.0
            p["gog_at"] = 1.0 - _ease((u - 0.55) / 0.32)
            if 0.12 < u < 0.98:
                p["gesture"] = "goggles"
            p["closed"] = _ease((u - 0.6) / 0.12) * _ease((0.98 - u) / 0.14)
            up = _ease((u - JET_LIFT) / 0.7)
            crouch = _ease((u - 1.15) / 0.3) * (1.0 - _ease((u - JET_LIFT) / 0.15))
            p["hop"] = FLY_HOP * up
            p["fly"] = up
            p["squash"] = 0.05 * crouch + 0.03 * max(0.0, 1.0 - abs(u - 0.2) / 0.1) \
                - 0.035 * max(0.0, 1.0 - abs(u - JET_LIFT - 0.2) / 0.2)
            shake = _ease((u - JET_IGNITE) / 0.1) * (1.0 - up)
            p["dx"] = 2.0 * math.sin(u * 71.0) * shake
            p["thrust"] = (0.0 if u < JET_IGNITE else 0.22 + 0.08 * math.sin(u * 40.0) if u < JET_LIFT
                           else 1.0 - 0.35 * _ease((u - JET_LIFT - 0.35) / 0.4))
            p["arm"] = {s: (24.0 * _ease((u - 1.1) / 0.4), -8.0 * up, 0.0) for s in ("L", "R")}
            p["gaze"] = (0.0, 0.7) if u > 1.1 else (0.0, 0.0)
            p["ear"] = -6.0 * up
            for i in range(7):
                side = -1.0 if i % 2 else 1.0
                puffs(432.0 + side * (150.0 + 34.0 * (i // 2)), FEET_Y - 14.0, JET_IGNITE + 0.09 * i, 0.95, 1.5 + 0.15 * i, i * 1.3)
        elif a == "jetpack_fly":
            side = (abs(vx) > (0.4 if self._fly_side else 0.6) * math.hypot(vx, vy) and math.hypot(vx, vy) > 0.15
                    and self.side is not None and not self.fly_carry)
            self._fly_side = side
            p["side"] = side
            p["fly"], p["jet"], p["goggles"], p["gog_at"] = 1.0, True, 1.0, 0.0
            p["hop"] = FLY_HOP + 9.0 * math.sin(t * 2.7)
            p["thrust"] = max(0.28, min(1.0, 0.62 + 0.38 * vy + 0.12 * abs(vx) + 0.05 * math.sin(t * 5.3)))
            p["lean"] = 9.0 * vx + 1.2 * math.sin(t * 1.9)
            out = 26.0 - 14.0 * vy + 5.0 * math.sin(t * 3.1)
            p["arm"] = {"L": (out, -10.0, 6.0 * math.sin(t * 4.0)), "R": (out + 4.0 * math.sin(t * 2.3), -10.0, -6.0 * math.sin(t * 4.0))}
            if self.fly_carry:
                p["gesture"] = "cheer"                       # both hands up, under the window
            kick = math.sin(t * 3.6)
            p["legs"] = (-3.5 - 2.5 * kick, 3.5 - 2.5 * kick)
            p["lift"] = (12.0 + 9.0 * kick, 12.0 - 9.0 * kick)
            p["tilt"] = 2.0 * math.sin(t * 1.6)
            p["gaze_c"] = (0.7 * min(1.0, abs(vx) * 1.4), 0.65 * vy)
            p["tail_amp"], p["tail_freq"] = 1.3, 1.6
            p["ear"] = -8.0 * max(0.0, vy) + 8.0 * max(0.0, -vy)
        else:
            down = _ease(u / JET_TOUCH)
            p["hop"] = FLY_HOP * (1.0 - down)
            p["fly"] = 1.0 - down
            p["thrust"] = (0.55 - 0.2 * down) * (1.0 - _ease((u - JET_TOUCH) / 0.18))
            p["squash"] = 0.07 * max(0.0, 1.0 - abs(u - JET_TOUCH - 0.08) / 0.13)
            p["arm"] = {s: (26.0 * (1.0 - _ease((u - JET_TOUCH) / 0.3)), 0.0, 0.0) for s in ("L", "R")}
            # Takes the goggles in both hands, pulls them down off her face and puts them away
            if 0.8 < u < 1.85:
                p["gesture"] = "goggles"
            p["gog_at"] = _ease((u - 1.14) / 0.34)
            p["goggles"] = 1.0 if u < 1.66 else 0.0
            p["closed"] = _ease((u - 1.08) / 0.1) * _ease((1.5 - u) / 0.14)
            p["tilt"] = -2.5 * math.sin(math.pi * max(0.0, min(1.0, (u - 1.1) / 0.45)))
            if p["gog_at"] > 0.9:
                p["gaze"] = (0.0, -0.7)
            p["jet"] = u < 1.72
            if u < JET_TOUCH:
                p["gaze"] = (0.0, -0.4)
            p["expr"] = "happy" if 1.85 < u < 2.4 else None
            for i in range(6):
                side = -1.0 if i % 2 else 1.0
                puffs(432.0 + side * (130.0 + 34.0 * (i // 2)), FEET_Y - 14.0, JET_TOUCH - 0.2 + 0.07 * i, 0.85, 1.3 + 0.12 * i, i * 1.7)
            for i, x in enumerate((245.0, 619.0)):           # the pack goes up in a puff
                puffs(x, 640.0, 1.67 + 0.05 * i, 0.65, 1.9, 4.0 + i)

    def _second_batch_pose(self, a: str, u: float, t: float, p: dict):
        """Games, faces and things she holds (drawn arms and props, see GESTURES)."""
        length = ACTIONS[a]
        env = _ease(u / 0.3) * _ease((length - u) / 0.35)
        if u < length - GESTURE_OUT - 0.05:
            p["gesture"] = {"rub_eye": "rub", "hide": "cover", "cry": None, "sneeze": None}.get(a, a)

        def rise(name, x, y, t0, dur, size):
            v = (u - t0) / dur
            if 0.0 < v < 1.0:
                p["fx"].append((name, x, y - 60.0 * v, _ease(v / 0.15) * _ease((1.0 - v) / 0.3), size))
        if a == "rps":
            # Three shakes, then she shows her hand
            if u < RPS_SHOW:
                p["hop"] = 7.0 * max(0.0, -math.sin(u / RPS_SHOW * 3.0 * 2 * math.pi)) * env
                p["tilt"] = 2.0 * math.sin(u * 5.0) * env
            else:
                k = _ease((u - RPS_SHOW) / 0.15)
                p["lean"] = 2.0 * k * env
                p["tilt"] = -5.0 * k * env
                p["expr"] = "happy" if 0.5 < u - RPS_SHOW and u < length - 0.4 else None
            p["tail_amp"], p["tail_freq"] = 1.5, 1.8
        elif a == "rub_eye":
            p["tilt"] = (-4.0 + 1.5 * math.sin(u * 9.0)) * env
            p["expr"] = "drowsy"
            p["closed"] = 0.5 * env
            p["ears"] = "droop"
            p["tail_amp"], p["tail_freq"] = 0.5, 0.6
        elif a == "hide":
            look = _ease((u - 1.9) / 0.25) * _ease((length - u) / 0.3)      # then a peek between the hands
            p["tilt"] = 2.5 * math.sin(u * 3.5) * env
            p["squash"] = 0.02 * env * (1.0 - look)
            p["closed"] = 0.0 if u > 1.7 else _ease(u / 0.2)
            p["ears"] = "droop" if look < 0.5 else None
            p["tail_amp"], p["tail_freq"] = 1.3, 1.8
        elif a == "poke":
            jab = max(0.0, math.sin(u * 9.5)) ** 2 * env
            p["lean"] = 1.5 * jab
            p["squash"] = 0.012 * jab
            p["gaze"] = (0.0, 0.0)
            p["ear"] = -6.0 * jab
        elif a == "cry":
            p["expr"] = "cry"
            p["ears"] = "droop"
            p["tilt"] = 3.0 * math.sin(u * 2.2) * env
            p["squash"] = (0.015 + 0.01 * max(0.0, math.sin(u * 7.5))) * env        # sobs
            p["gaze"] = (0.0, -0.35)
            p["tail_amp"], p["tail_freq"] = 0.4, 0.5
        elif a == "sneeze":
            build = _ease(u / 0.9) * (1.0 if u < SNEEZE_AT else 0.0)         # head goes back, eyes half shut
            blow = _ease((u - SNEEZE_AT) / 0.05) * _ease((SNEEZE_AT + 0.7 - u) / 0.35)
            p["lean"] = -3.0 * build
            p["tilt"] = 5.0 * build - 8.0 * blow
            p["squash"] = -0.02 * build + 0.05 * blow
            if u < SNEEZE_AT:
                p["expr"] = "yawn" if u > 0.25 else None
                p["closed"] = 0.55 * build
            elif blow > 0.45:
                p["expr"] = "sneeze"
                p["ears"], p["puff"] = "flat", True
                p["fx"] = [("fx_sweat_drops", 735.0, 215.0 - 20.0 * blow, blow, 0.9)]
            else:
                p["expr"] = "drowsy" if u < length - 0.5 else None
        else:
            p["tail_amp"], p["tail_freq"] = 0.9, 0.9
            down = (0.0, -0.55)
            if a == "sign":
                p["tilt"] = 4.0 * math.sin(u * 2.6) * env
                p["hop"] = 5.0 * abs(math.sin(u * 5.2)) * env
                p["expr"] = "happy" if u % 3.0 < 1.2 and u < length - 0.4 else None
            elif a == "game":
                p["lean"] = 2.5 * math.sin(u * 2.1) * env
                p["tilt"] = -4.0 * math.sin(u * 2.1) * env
                p["gaze"] = down
                p["expr"] = "angry" if 3.0 < u < 6.5 else "happy" if 8.0 < u < length - 0.5 else None
                p["ear"] = -6.0 * env
                rise("fx_sparkle", 735.0, 235.0, 8.1, 1.6, 0.8)
            elif a == "read":
                p["tilt"] = 2.0 * math.sin(u * 0.9) * env
                p["gaze"] = (0.5 * math.sin(u * 2.0), -0.6)
                rise("fx_bulb", 735.0, 235.0, 6.5, 1.8, 0.8)
            elif a in ("popcorn", "fish"):
                p["gaze"] = down if u % 3.2 > 1.6 else None
                p["tilt"] = 2.5 * math.sin(u * 1.7) * env
                p["expr"] = "happy" if u % 3.2 < 1.4 and 0.4 < u < length - 0.4 else None
                rise("fx_heart", 735.0, 235.0, 0.9, 1.4, 0.6)
            elif a == "tea":
                sip = _ease((u % 4.5 - 1.2) / 0.5) * _ease((3.2 - u % 4.5) / 0.5) * env
                p["tilt"] = -2.0 * sip
                p["closed"] = 0.9 * sip
                p["gaze"] = None if sip > 0.1 else down
            elif a == "flag":
                p["hop"] = 12.0 * abs(math.sin(u * 5.0)) * env
                p["tilt"] = 4.0 * math.sin(u * 5.0) * env
                p["expr"] = "happy" if 0.2 < u < length - 0.4 else None
                p["tail_amp"], p["tail_freq"] = 1.8, 2.0
            elif a == "inspect":
                p["lean"] = (-2.0 + 2.0 * math.sin(u * 1.6)) * env
                p["tilt"] = -5.0 * env
                p["gaze"] = (-0.4 + 0.4 * math.sin(u * 1.6), -0.3)
                rise("fx_question", 735.0, 235.0, 0.7, 1.4, 0.8)
                rise("fx_exclaim", 735.0, 235.0, 3.2, 1.3, 0.8)

    # ------------------------------------------------------------------ events
    def pat(self):
        self._pat_t = 0.0

    # ------------------------------------------------------------------ touch
    def part_at(self, x: float, y: float) -> str:
        """What of her is at a point of the canvas (mirroring already undone), as she was last drawn: ear_L, ear_R, head,
        face, hair, hand, belly, tail, leg, keep_off, or "" beside her. L and R are sides of the drawing."""
        if self._drawn_base is None:
            return ""
        at = self._drawn_base.map(QPointF(x, y))
        found = self._hit(at)
        if not found:                          # the gaps between strands of hair are no gaps to a hand
            r = 9.0 * math.hypot(self._drawn_base.m11(), self._drawn_base.m12())
            for dx, dy in ((-r, 0.0), (r, 0.0), (0.0, -r), (0.0, r)):
                found = self._hit(QPointF(at.x() + dx, at.y() + dy))
                if found:
                    break
        return found

    def _hit(self, at: QPointF) -> str:
        for pid, tf in reversed(self._drawn):
            det = tf.m11() * tf.m22() - tf.m12() * tf.m21()
            if not det:
                continue
            dx, dy = at.x() - tf.dx(), at.y() - tf.dy()        # (affine: quicker than inverting each)
            lx, ly = (dx * tf.m22() - dy * tf.m21()) / det, (dy * tf.m11() - dx * tf.m12()) / det
            b = self._part_rect(pid)
            u, v = lx - b.x(), ly - b.y()
            if not (0.0 <= u < b.width() and 0.0 <= v < b.height()):
                continue
            part = _region(pid, lx, ly)
            if part is None or not self._opaque(pid, u / b.width(), v / b.height()):
                continue
            self._hand_at = 1.0 if lx > (545.0 if pid.startswith(("S:", "G:S:")) else 432.0) else -1.0
            return part
        return ""

    def _opaque(self, pid: str, u: float, v: float) -> bool:
        m = self._masks.get(pid)
        if m is None:
            pix = self._pix.get(pid)
            if pix is None or pix.isNull():
                return False
            b = self._part_rect(pid)
            img = pix.toImage().scaled(max(1, round(b.width() / 3.0)), max(1, round(b.height() / 3.0)), Qt.AspectRatioMode.IgnoreAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation).convertToFormat(QImage.Format.Format_Alpha8)
            w, h, line = img.width(), img.height(), img.bytesPerLine()
            data = img.constBits().asstring(img.sizeInBytes())
            m = self._masks[pid] = (b"".join(data[i * line:i * line + w] for i in range(h)), w, h)
        data, w, h = m
        return data[min(h - 1, int(v * h)) * w + min(w - 1, int(u * w))] > 70

    def touch(self, part: str, how: str, dx: float = 0.0, dy: float = 0.0) -> bool:
        """She is touched at `part` (see part_at, to be asked just before): how = "click", "stroke" (again and again, dx, dy: the way of the
        hand since the last time in canvas px) or "end". Returns whether she takes any notice."""
        if how == "end":
            self._stroke = None
            return True
        if not part or self.action in TOUCH_IGNORED or self.carried:
            return False
        free = self.action == "idle" and self._view == "front" and self.face is None
        if not free and part in ("hand", "belly", "leg") and self.action not in ("sit_loop", "idle"):
            return False
        self._touched = True
        if part == "keep_off":
            self._stroke = None                # stroking is no more than one touch
            self._refuse(how)
            return True
        r = self._react
        if r and r[0] in NO and r[1] < 0.75 * REACTIONS[r[0]]:
            self._stroke = None                # she does not want to be touched at all just now
        elif how == "click":
            self._clicked(part, free)
        else:
            st = self._stroke
            if st is None or st[0] != part:
                st = self._stroke = [part, 0.0, 0.0, 0.0, 0.0]
            st[1] = 0.0
            st[3] += dx if abs(dx) > abs(dy) * 0.3 else math.copysign(abs(dy) * 0.5, dx or 1.0)
        return True

    def touching(self) -> bool:
        """She is still busy with being touched."""
        return self._touched or self._pat_t >= 0

    def _refuse(self, how: str):
        r = self._react
        if r and r[0] in NO and r[1] < (0.7 if how == "click" else 1.0) * REACTIONS[r[0]]:
            return
        n = self._no[0] + 1 if self.t - self._no[1] < NO_AGAIN else 1
        self._no = [min(3, n), self.t]
        self._tail_sore = TAIL_CROSS
        self._start(NO[min(3, n) - 1], n)

    def _start(self, name: str, turn: int = 0):
        r = self._react
        if r and r[0] in NO and name not in NO:
            return                             # first she is done with saying no
        if r and r[0] == name and r[1] < 0.6 * REACTIONS[name]:
            return
        self._react = [name, 0.0, self._hand_at, turn]

    def _clicked(self, part: str, free: bool):
        n, last = self._clicks.get(part, (0, -99.0))
        n = n + 1 if self.t - last < TOUCH_AGAIN else 1
        self._clicks[part] = [n, self.t]
        s, rng = self._hand_at, self._rng
        if part in ("ear_L", "ear_R"):
            self._ear_flick[part[-1]] = 0.0
            if n % 3 == 0:                     # enough: both of them, and she shakes her head
                self._ear_flick = {"L": 0.0, "R": 0.0}
                self._start("ear_shake", n)
            elif n % 3 == 2:
                self._wink[part[-1]] = 0.3
        elif part == "head":
            self.pat()
            self.roll.v += rng.uniform(18.0, 30.0) * (1.0 if n % 2 else -1.0)
            if n >= 3:
                self._touch_heart = 1.0
        elif part == "face":
            if n >= 3:
                self._start("puff", n)
            else:
                self._wink["L" if s > 0 else "R"] = 0.35
                self._start("squint", n)
        elif part == "hair":
            push = rng.uniform(55.0, 80.0) * -s * (1.0 if n % 2 else -0.8)
            self.sweep["L" if s > 0 else "R"].v += push
            self.sweep["R" if s > 0 else "L"].v += 0.3 * push
            self.ahoge.v += 0.6 * push
            self._start("glance", n)
        elif part == "tail":
            if n >= 4 or self._tail_sore > 0.0:
                self._tail_sore = TAIL_CROSS
                self._start("tail_off", n)
            else:
                if self._wag < 0.05:
                    self._wag_ph = 0.0 if n % 2 else math.pi
                self._wag_left = TAIL_WAG_TIME
                self._start("tail_look", n)
        elif not free:
            self._start("glance", n)
        elif part == "hand":
            self._start(("wave", "tap", "cheer")[(n - 1) % 3], n)
        elif part == "belly":
            self._start("squirm" if n % 3 == 0 else "tickle", n)
        elif part == "leg":
            self._start("stomp" if n % 2 else "tuck", n)

    def _reaction(self, name: str, u: float, s: float, n: int, free: bool, pz: dict):
        """Pose of a reaction at u seconds. s: side the hand is on (canvas). Returns what is eased (see _react_pose)."""
        length = REACTIONS[name]
        env = _ease(u / 0.15) * _ease((length - u) / 0.35)
        on = 0.03 < u < length - 0.25
        lean = tilt = dx = squash = lift_l = lift_r = 0.0
        expr = gaze = gesture = None
        other = 1.0 if n % 2 else -1.0         # not the same way each time
        if name == "squint":                   # poked in the cheek: her head gives way
            tilt = -5.0 * s * math.exp(-5.0 * u)
            gaze = (0.55 * s, -0.15) if u > 0.12 else None
        elif name == "puff":
            tilt = (-3.0 * s + 1.5 * math.sin(u * 7.0)) * env
            expr, gaze = "puffed", (0.5 * s, 0.0) if u < 1.0 else (-0.5 * s, 0.1)
        elif name == "ear_shake":
            tilt = 7.0 * math.sin(u * 19.0) * _ease((length - 0.15 - u) / 0.6) * _ease(u / 0.1)
            pz["closed"] = max(pz["closed"], 0.9 * _ease(u / 0.1) * _ease((0.7 - u) / 0.2))
        elif name == "glance":
            gaze = (0.6 * s, 0.25)
        elif name == "wave":
            gesture, expr = "wave", "happy" if 0.25 < u < 1.5 else None
            tilt = 4.0 * env
        elif name == "tap":                    # touches back
            jab = max(0.0, math.sin((u - 0.25) * 9.0)) ** 2 * env if u > 0.25 else 0.0
            gesture, lean, squash = "poke", -1.5 * jab, 0.012 * jab
            gaze, expr = (-0.5, -0.2), "glad"
        elif name == "cheer":
            gesture, expr = "cheer", "happy"
            squash = -0.02 * env * abs(math.sin(u * 7.0))
        elif name in ("tickle", "squirm"):     # ticklish: she curls up and laughs; at last she slips away
            k = math.exp(-1.3 * u)
            squash = (0.045 + 0.012 * math.sin(u * 23.0)) * env
            lean = (-3.0 * s + 2.2 * math.sin(u * 17.0) * k) * env
            tilt = (4.0 * other + 2.5 * math.sin(u * 15.0) * k) * env
            expr = "happy"
            if name == "squirm":
                dx = -34.0 * s * _ease(u / 0.3) * _ease((length - u) / 0.6)
                if u > 0.9:
                    expr, gaze = "puffed", (0.6 * s, 0.0)
        elif name == "stomp":
            foot = 24.0 * (max(0.0, math.sin(min(u, 0.75) / 0.375 * math.pi)))
            lift_l, lift_r = (foot, 0.0) if s > 0 else (0.0, foot)
            squash = 0.018 * env if 0.3 < u < 0.42 or 0.68 < u < 0.8 else 0.0
            expr, gaze = "puffed", (0.3 * s, -0.7)
        elif name == "tuck":
            foot = 30.0 * env
            lift_l, lift_r = (foot, 0.0) if s > 0 else (0.0, foot)
            lean, gaze, expr = -2.5 * s * env, (0.4 * s, -0.7), "surprised"
        elif name == "tail_look":
            gaze = (0.75, -0.45) if self._view == "front" else (-0.45, -0.2)      # (towards her tail)
            tilt = 2.5 * env
        elif name == "tail_off":
            gaze = (0.6, -0.3) if u < 0.8 else (-0.5, 0.1)
            expr = "puffed"
            pz["ears"] = "flat"
        elif name in NO:
            # Hands off: a step aside and a turned head; then feet and hips; then she will not even look
            hard = NO.index(name)
            expr, gaze = "puffed", (-0.75 * s, 0.15 if hard else -0.05)
            dx = -(34.0 + 8.0 * hard) * s * _ease(u / 0.22) * _ease((length - u) / 0.5)
            lean, tilt = -2.5 * s * env, -3.0 * s * env
            step = max(0.0, math.sin(min(u, 0.3) / 0.3 * math.pi))
            lift_l, lift_r = (0.0, 16.0 * step) if s > 0 else (16.0 * step, 0.0)
            pz["ears"] = "flat" if on else pz["ears"]
            if hard:
                gesture = "hips"
                lift_l += 24.0 * max(0.0, math.sin((u - 0.5) / 0.3 * math.pi)) if 0.5 < u < 0.8 else 0.0
                tilt += 2.5 * math.sin(u * 11.0) * env            # a shake of the head
            if hard and not pz["fx"]:
                pz["fx"] = [("fx_anger", FRONT_SIGN[0], FRONT_SIGN[1], env, 1.15 * (0.8 + 0.2 * env))]
        if on and pz["expr"] is None and self.face is None and expr:
            pz["expr"] = expr
        if on and gaze and self.face is None and (free or self.action in ("sit_loop", "idle")):
            pz["gaze"], pz["gaze_c"] = None, gaze
        if not free:
            return [0.0, 0.5 * tilt if self.action in ("sit_loop", "idle") else 0.0, 0.0, 0.0, 0.0, 0.0]
        if gesture and u < length - GESTURE_OUT - 0.05:
            pz["gesture"] = gesture
        return [lean, tilt, dx, squash, lift_l, lift_r]

    def _add_touch(self, pz: dict, dt: float) -> dict:
        """What touching her adds to the pose of this frame. Returns what goes to the springs further down."""
        out = {"L": 0.0, "R": 0.0, "roll": 0.0}
        if self.action in TOUCH_IGNORED or self.carried:
            self._react = self._stroke = None
        free = self.action == "idle" and self._view == "front" and self.face is None
        calm = self.action in ("idle", "sit_loop") and self.face is None
        blush = heart = wag = 0.0
        fold = {"L": 0.0, "R": 0.0}
        want = [0.0] * 6
        r = self._react
        if r is not None:
            r[1] += dt
            if r[1] >= REACTIONS[r[0]]:
                self._react = r = None
            else:
                want = self._reaction(r[0], r[1], r[2], r[3], free, pz)
        st = self._stroke
        if st is not None:
            part, s = st[0], self._hand_at
            st[1] += dt
            st[4] = _smooth(st[4], st[3] / dt if dt > 0.0 else 0.0, 9.0, dt)
            st[3] = 0.0
            if st[1] > STROKE_GAP:
                self._stroke = None
            else:
                st[2] += dt
                way = math.tanh(st[4] / 700.0)             # -1..1: how briskly, and which way
                content = 0.0
                if part == "head":
                    self._pat_t = min(self._pat_t, 0.5) if self._pat_t >= 0 else 0.0       # held at its height
                    out["roll"] = 7.0 * way
                    if st[2] > 1.5:
                        self._no[0] = 0                    # she lets herself be won over
                    heart = 1.0 if st[2] > 1.4 and self.action in ("idle", "sit_loop") else 0.0
                elif part in ("ear_L", "ear_R"):
                    fold[part[-1]] = 1.0
                    content = 0.55 * _ease((st[2] - 0.3) / 0.5)
                    blush = 0.5
                    if st[2] > 0.8 and not pz["ears"]:
                        pz["ears"] = "flat"
                    out["roll"] = 3.0 * s
                elif part == "face":
                    content, blush = 0.4 * _ease(st[2] / 0.4), 0.8
                    out["roll"] = 4.0 * s + 2.0 * way
                elif part == "hair":
                    near, far = ("L", "R") if s > 0 else ("R", "L")
                    self.sweep[near].v -= 260.0 * way * dt * 3.0
                    self.sweep[far].v -= 90.0 * way * dt * 3.0
                    blush = 0.65
                    if st[2] > 0.5 and calm and pz["gaze"] is None and r is None:
                        pz["gaze_c"] = (-0.5 * s, -0.35)          # a little shy
                elif part == "tail":
                    if self._tail_sore > 0.0 or st[2] > TAIL_ENOUGH:
                        if self._tail_sore <= 0.0:
                            self._start("tail_off")
                        self._tail_sore = TAIL_CROSS
                    else:
                        content, blush = 0.35 * _ease(st[2] / 0.6), 0.4
                        wag = 0.65 * _ease(st[2] / 0.5)
                elif part == "hand" and free:
                    blush = 0.5
                    if r is None:
                        pz["gaze_c"] = (0.5 * s, -0.7)
                        a, e, w = pz["arm"]["L" if s > 0 else "R"]
                        pz["arm"]["L" if s > 0 else "R"] = (a + 8.0 + 5.0 * way, e, w - 10.0 * way)
                elif part == "belly" and free and r is None:
                    n = self._clicks.get(part, (0, 0.0))[0] + 1
                    self._clicks[part] = [n, self.t]
                    self._start("squirm" if n % 3 == 0 else "tickle", n)
                elif part == "leg" and free and r is None:
                    self._start("tuck")
                if content and pz["expr"] is None and self.face is None:
                    pz["closed"] = max(pz["closed"], content)
        # The tail: wags to both sides and calms down, or is put away until she is no longer cross
        self._tail_sore = 0.0 if self.action in TOUCH_IGNORED or self.carried else max(0.0, self._tail_sore - dt)
        self._wag_left = 0.0 if self._tail_sore else max(0.0, self._wag_left - dt)
        self._tail_away = min(1.0, self._tail_away + dt / 0.6) if self._tail_sore else max(0.0, self._tail_away - dt / 1.3)
        wag = max(wag, _ease(self._wag_left / (0.8 * TAIL_WAG_TIME)))
        self._wag = _smooth(self._wag, wag, 14.0, dt)
        if not wag and self._wag < 0.004:
            self._wag = 0.0
        self._wag_ph += dt * 2.0 * math.pi * (0.8 + 0.6 * self._wag)
        # Ears: pressed down, or two quick twitches
        for s_ in "LR":
            self._ear_fold[s_] = _smooth(self._ear_fold[s_], fold[s_], 12.0, dt)
            if self._ear_fold[s_] < 0.003 and not fold[s_]:
                self._ear_fold[s_] = 0.0
            f = self._ear_flick[s_]
            kick = 0.0
            if f >= 0.0:
                f = self._ear_flick[s_] = f + dt if f + dt < 0.5 else -1.0
                kick = 24.0 * math.sin(math.pi * f / 0.22) if 0.0 < f < 0.22 else 16.0 * math.sin(math.pi * (f - 0.24) / 0.2) if 0.24 < f < 0.44 else 0.0
            out[s_] = kick + 22.0 * self._ear_fold[s_]
            self._wink[s_] = max(0.0, self._wink[s_] - dt)
        if self._view == "side" and max(self._wink.values()) > 0.0:
            pz["closed"] = max(pz["closed"], 0.85)
        # Eased, so that nothing jumps when one thing follows another
        for i, w in enumerate(want):
            v = _smooth(self._react_pose[i], w, 13.0 if i == 2 else 22.0, dt)
            self._react_pose[i] = 0.0 if w == 0.0 and abs(v) < (0.0003 if i == 3 else 0.01) else v
        lean, tilt, dx, squash, ll, lr = self._react_pose
        pz["lean"] += lean
        pz["dx"] += dx
        pz["squash"] += squash
        pz["tilt"] += tilt
        if ll or lr:
            pz["lift"] = (pz["lift"][0] + ll, pz["lift"][1] + lr)
        self._touch_blush = _smooth(self._touch_blush, blush, 6.0, dt)
        self._touch_heart = _smooth(self._touch_heart, heart, 5.0, dt)
        if self._touch_heart > 0.02 and not pz["fx"]:
            k = _ease(self._touch_heart)
            pz["fx"] = [("fx_heart", FRONT_SIGN[0], FRONT_SIGN[1] + 6.0 * math.sin(self.t * 2.2), k, (0.75 + 0.07 * math.sin(self.t * 5.0)) * (0.6 + 0.4 * k))]
        if not blush and self._touch_blush < 0.01:
            self._touch_blush = 0.0
        if not heart and self._touch_heart < 0.01:
            self._touch_heart = 0.0
        for sp in self.sweep.values():
            sp.step(0.0, dt)
        self._touched = bool(self._react or self._stroke or self._tail_sore or self._touch_blush or self._touch_heart
                             or any(self._react_pose) or any(self._ear_fold.values()) or any(self._wink.values())
                             or any(f >= 0.0 for f in self._ear_flick.values()) or any(sp.x or sp.v for sp in self.sweep.values())
                             or self._wag or self._wag_left or self._tail_away)
        return out

    def _touched_tail(self, view: str, rots: tuple) -> tuple:
        """Angles of the three pieces of her tail (deg) with the wagging, or with the tail put away."""
        way = 1.0 if view == "front" else -1.0
        k = _ease(self._tail_away)
        return tuple((r + way * self._wag * TAIL_WAG[view][i] * math.sin(self._wag_ph - TAIL_WAG_LAG * i)) * (1.0 - k)
                     + TAIL_AWAY[view][i] * k for i, r in enumerate(rots))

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

    def _shown_expr(self, pz: dict):
        """The face to show: that of the action, else the expression, else the mood."""
        if self._view == "side" and self.mood and self.expression == "think":
            return pz["expr"] or self.mood      # seated she thinks with her face only: a mood is newer than that
        return pz["expr"] or self.expression or self.mood

    def _add_mood(self, pz: dict, dt: float):
        """The sign and the glance that go with `mood`, while the pose has no face of its own."""
        # (seated, an expression stands for the move of the body that goes with the mood: both show)
        mood = None if pz["expr"] or (self.expression and self._view != "side") or self.pat_amt > 0.3 else self.mood
        want = None if pz["fx"] else MOOD_FX.get(mood)
        fx = self._mood_fx
        if want and fx[1] <= 0.0:
            fx[0] = want
        fx[1] = max(0.0, min(1.0, fx[1] + (dt / 0.25 if want == fx[0] and want else -dt / 0.2)))
        if fx[1] > 0.0:
            k = _ease(fx[1])
            beat = 0.07 * math.sin(self.t * 5.0)
            pz["fx"] = pz["fx"] + [(fx[0], FRONT_SIGN[0], FRONT_SIGN[1] + 6.0 * math.sin(self.t * 2.2), k,
                                    (MOOD_FX_SCALE.get(fx[0], 0.85) + beat) * (0.6 + 0.4 * k))]
        if mood in MOOD_GAZE and pz["gaze"] is None and pz["gaze_c"] is None and self.gaze_target == (0.0, 0.0):
            pz["gaze"] = MOOD_GAZE[mood]
        if mood == "dizzy" and pz["gaze_c"] is None:      # her head goes round
            pz["gaze"] = (0.7 * math.cos(3.0 * self.t), 0.45 * math.sin(3.0 * self.t))

    def _look_about(self, dt: float, pz: dict, shown):
        """Where her eyes are on a glance of her own, or None while she makes none."""
        ex = EXPRESSIONS.get(shown, {})
        free = (self.look_about and not self._touched and self.gaze_target == (0.0, 0.0) and self.action in GLANCE_ACTIONS
                and self.face is None and self.expression is None and pz["gaze"] is None and pz["gaze_c"] is None
                and self._pat_t < 0 and self._face_talk <= 0.0 and self.talk_level <= 0.0      # (talking, she looks at the user)
                and not ex.get("eye") and shown not in ("asleep", "drowsy", "sleepy"))
        if not free:
            self._glance = self._glance_in = None
            return None
        rng, g = self._rng, self._glance
        if g is None:
            if self._glance_in is None:
                self._glance_in = rng.uniform(*GLANCE_FIRST)
            self._glance_in -= dt
            if self._glance_in > 0.0:
                return None
            to = self._glance_point()
        else:
            g[2] += dt
            if g[2] < g[3] + g[4] or g[2] - dt < g[3]:      # (she gets there exactly, however long a frame is)
                k = _ease(g[2] / g[3])
                return tuple(a + (b - a) * k for a, b in zip(g[0], g[1]))
            if g[1] == (0.0, 0.0):              # back again
                self._glance, self._glance_in = None, rng.uniform(*GLANCE_REST) / self.pace
                return None
            to = self._glance_point() if rng.random() < 0.2 else (0.0, 0.0)
        at = (self.gx, self.gy)
        far = math.hypot(to[0] - at[0], to[1] - at[1])
        home = to == (0.0, 0.0)
        self._glance = [at, to, 0.0, 0.07 + 0.05 * far, 0.0 if home else rng.uniform(*GLANCE_HOLD)]
        if far > GLANCE_FAR and self._blink_t < 0 and rng.random() < 0.5:
            self._blink_t, self._double_blink = 0.0, False
        return at

    def _glance_point(self):
        """Somewhere to the side, a little up or down. Seen from the side: mostly ahead of her."""
        rng = self._rng
        x, y = rng.uniform(0.35, 0.85), rng.uniform(-0.35, 0.45)
        if self._view == "side":
            ahead = -1.0 if self.facing_left else 1.0
            return (0.75 * x * ahead if rng.random() < 0.75 else -0.45 * x * ahead, y)
        return (x if rng.random() < 0.5 else -x, y)

    def lively(self) -> bool:
        """She clearly moves now (more than breathing, swaying and the slow bobbing of a sign), so that
        few pictures a second would show."""
        a = self.action
        return bool(
            a not in CALM_ACTIONS or self.carried or self._extra is not None or self._tail_out > 0.0 or self.face or (self.music and a == "idle")
            or self._blend_from is not None or self._turn_u < 1.0 or self._side_settle_t > 0.0
            or self._blink_t >= 0 or self._gaze_gap > 0.03 or self._pat_t >= 0 or self._ear_twitch_t >= 0
            or self.talk_level > 0.0 or self.mouth > 0.02 or self._touched
            or any(s_.x or s_.v for s_ in (self.air, self.air_hair, self.air_tail))
            or any(abs(s_.v) > lim for s_, lim in ((self.ahoge, 14.0), (self.hair_l, 9.0), (self.tail, 26.0), (self.roll, 9.0)))
            or 0.0 < self._mood_fx[1] < 1.0 or 0.0 < self._arc_k < 1.0
            or any(0.0 < w.k < 1.0 for w in (self._gesture, self._ear_shape, self._puff, self._sit_body, self._hat, self._scarf, self._jet)))

    # ------------------------------------------------------------------ update
    def step(self, dt: float):
        dt = max(0.0, min(dt, 0.1))
        self.t += dt
        t = self.t

        # Action pose for this frame
        self.action_t += dt
        self._carry_k = _smooth(self._carry_k, 1.0 if self.carried else 0.0, 5.0, dt)
        if self.action == "peek":
            self._peek_step(dt)
        self._extra_step(dt)
        pz = self._action_pose()
        if self._blend_from is not None:
            self._blend_t += dt
            if self._blend_t < self._blend_dur:
                pz = _blend_pose(self._blend_from, pz, _ease(self._blend_t / self._blend_dur))
            else:
                self._blend_from = None
        by_hand = self._add_touch(pz, dt) if self._touched else None
        self._add_mood(pz, dt)
        self.pose = pz
        # The user's face takes the place of mood and expression, not of an action's own face
        face = self.face if self._view == "front" and pz["expr"] is None and self.pat_amt <= 0.3 else None
        self._face_k = _smooth(self._face_k, 1.0 if face else 0.0, 5.0, dt)
        self._face_look = face.look if face else None
        # Drawn arms, ears, tail and seated body
        shown = "happy" if self.pat_amt > 0.3 else face.mood if face else self._shown_expr(pz)
        ears = pz["ears"] or ("flat" if self.pat_amt > 0.3 or shown in ("shock", "surprised", "angry", "puffed")
                              else "droop" if shown in ("worry", "shy", "cry", "sad", "sleepy", "teary", "guilty", "dizzy") else None)
        self._ear_shape.step(ears if "ear_flat_R" in self.gest else None, dt, 0.16, 0.26)
        self._puff.step("puff" if (pz["puff"] or shown in ("shock", "surprised")) and "tail_puff" in self.gest and not self._tail_away else None,
                        dt, 0.12, 0.35)
        g = GESTURES.get(pz["gesture"])
        ok = g is not None and all(g[s_] in self.gest for s_ in ("L", "R", "both") if s_ in g)
        self._gesture.step(pz["gesture"] if ok else None, dt)
        body = SIT_STYLES.get(self.sit_style, {}).get("body") if (pz["sit"] or 0.0) > 0.94 else None
        self._sit_body.step(body if body in self.gest else None, dt, 0.3, 0.22)
        hat = self.headwear
        if hat is None and self.sleep_cap and self.action in ("sleep_enter", "sleep_loop") and (self.action_t > 1.4 or self.action == "sleep_loop"):
            hat = "nightcap"
        self._hat.step(hat if "O:%s" % hat in self.gest else None, dt, 0.25, 0.2)
        for i in (0, 1):
            self._fv[i] = _smooth(self._fv[i], self.fly_v[i] if self.action == "jetpack_fly" else 0.0, 4.5, dt)
        self._jet.step("pack" if pz["jet"] and "J:pack" in self.gest else None, dt, 0.26, 0.16)
        step = dt / 0.22
        self._goggles += max(-step, min(step, pz["goggles"] - self._goggles))
        if pz["gog_at"] is not None:             # (interrupted: they fade out where they are)
            self._gog_at = pz["gog_at"]
        self._thrust = _smooth(self._thrust, pz["thrust"], 11.0, dt)
        self._scarf.step("scarf" if self.scarf and "O:scarf" in self.gest else None, dt, 0.25, 0.2)
        # Pupils snap small fast and widen again more slowly; whole-eye overrides cross-fade
        ex = face.look if face else EXPRESSIONS.get(self._shown_expr(pz), {})
        tgt = 1.0 if ex.get("iris") == "small" else 0.0
        self._iris_small_k += (tgt - self._iris_small_k) * (1.0 - math.exp(-(18.0 if tgt > self._iris_small_k else 6.0) * dt))
        if face is None:
            self._face_brows = None
        else:
            self._face_brows = self._face_brows or {"L": ["up", 0.0], "R": ["up", 0.0]}
            for i, s_ in enumerate("LR" if self.facing_left else "RL"):
                b, (shape, k) = self._face_brows[s_], face.brows[i]
                if b[0] != shape and b[1] < 0.06:
                    b[0] = shape
                b[1] = _smooth(b[1], k if b[0] == shape else 0.0, 22.0, dt)     # back to rest before another shape
        brow = None if self.pat_amt > 0.3 else SIDE_BROWS.get(ex.get("brow"))
        for i, v in enumerate((*brow, 1.0) if brow else (0.0, 0.0, 0.0, 0.0)):
            self._brow_side[i] = _smooth(self._brow_side[i], v, 14.0, dt)
        full = ex.get("cheeks")                                 # True, or (left, right) on the screen
        for i, s_ in enumerate("LR" if self.facing_left else "RL"):
            up = full[i] if isinstance(full, tuple) else full
            self._cheeks_k[s_] = max(0.0, min(1.0, self._cheeks_k[s_] + (dt if up else -dt) / 0.15))
        ov = ex.get("eye")
        want = ov if ov in DRAWN_EYES and "eye_R_" + ov in self.gest and self.pat_amt <= 0.3 else None
        ov = ov if ov not in ("happy", "squeeze") and ov not in DRAWN_EYES else None
        if ov:
            if ov != self._eye_ov_last and self._eye_ov_k > 0.05:
                self._eye_ov_k = 0.0           # one override straight to another: start that fade afresh
            self._eye_ov_last = ov
        elif self._eye_ov_k > 0.9 and self._blink_t < 0:
            self._blink_t = 0.0                # startled eyes go back to normal behind a blink
        # Practically a cut (two blended drawings look like double eyes); on the way back the startled
        # eyes are held until the blink has begun to close
        if ov or self.blink < 0.75 or self._eye_ov_k < 0.9:
            self._eye_ov_k = max(0.0, min(1.0, self._eye_ov_k + (dt if ov else -dt) / 0.015))
        # Canvas row of the edge or floor she sits on: the widget lines it up with the window edge
        st = SIT_STYLES.get(self.sit_style, SIT_STYLES["edge"])
        self.sit_line = FEET_Y - st["line"] * (pz.get("sit") or 0.0)
        self._push_step_k = _smooth(self._push_step_k, pz["push"][2] if pz["push"] else 0.0, 4.0, dt)
        # Legs only ever swing outward from the hips (leg_L: <= 0 deg, leg_R: >= 0 deg) so the
        # feet never cross, whatever an action asks for.
        self.leg_l_angle = min(0.0, pz["legs"][0])
        self.leg_r_angle = max(0.0, pz["legs"][1])

        # Side-view walk cycle: cadence and stride follow how fast the window moves, so the
        # foot on the ground roughly keeps pace with it (no moonwalking).
        if pz["side"]:
            default = SIDE_WALK_SPEED.get(self.action, 0.0)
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
        # Front <-> side turn
        view = "side" if (self.side is not None and (pz["side"] or self._side_settle_t > 0.0)) else "front"
        if view != self._view:
            self._view = view
            self._turn_u = 1.0 - self._turn_u if self._turn_u < 1.0 else 0.0  # reverse a turn mid-way
        elif self._turn_u < 1.0:
            self._turn_u = min(1.0, self._turn_u + dt / TURN_DUR)

        # Gaze: irises lead, head follows more slowly with a smaller range.
        if pz["gaze_c"] is not None:  # canvas-space look direction (toward where she faces)
            pz["gaze"] = (pz["gaze_c"][0] * (-1.0 if self.facing_left else 1.0), pz["gaze_c"][1])
        tx, ty = face.gaze if face else pz["gaze"] if pz["gaze"] is not None else self.gaze_target
        glance = self._look_about(dt, pz, self._shown_expr(pz))
        if glance is not None:        # eyes jump and then rest, they do not drift
            self.gx, self.gy = glance
            tx, ty = self._glance[1]
            self._gaze_gap = max(abs(tx - self.gx), abs(ty - self.gy))
            k = GLANCE_HEAD if math.hypot(tx, ty) > GLANCE_FAR else 0.0
            tx, ty = tx * k / 0.75, ty * k / 0.6
        else:
            self.gx = _smooth(self.gx, tx, 14.0, dt)
            self.gy = _smooth(self.gy, ty, 14.0, dt)
            self._gaze_gap = max(abs(tx - self.gx), abs(ty - self.gy))
        if face:
            self.hx = _smooth(self.hx, face.yaw * FACE_TURN, 12.0, dt)
            self.hy = _smooth(self.hy, face.pitch, 12.0, dt)
            self._next_blink = max(self._next_blink, 1.0)      # she blinks when the user does
        else:
            self.hx = _smooth(self.hx, tx * 0.75 + 0.06 * math.sin(t * 0.7), 3.2, dt)
            self.hy = _smooth(self.hy, ty * 0.6 + 0.05 * math.sin(t * 0.9 + 1.0), 3.2, dt)
        for i, s_ in enumerate("LR" if self.facing_left else "RL"):    # her R eye is on the left of the drawing
            self.eye_open[s_] = _smooth(self.eye_open[s_], face.eyes[i] if face else 0.0 if self._wink[s_] else 1.0, 32.0, dt)

        target_down = pz["down"]
        if self.operator_mode:
            if self.operator_state == "listening":
                target_down = 0.0
            elif self.operator_state == "running":
                target_down = 1.0
        self._down = _smooth(self._down, target_down, 6.0, dt)

        # Blink (0.16 s close-open, occasional double blink).
        if self._blink_t < 0:
            self.blink = 1.0
            self._next_blink -= dt
            if self._next_blink <= 0:
                self._blink_t = 0.0
                self._double_blink = random.random() < 0.18
        else:
            self._blink_t += dt
            p = self._blink_t / BLINK_DUR
            if p >= 1.0:
                self._blink_t = -1.0
                self.blink = 1.0
                if self._double_blink:
                    self._double_blink = False
                    self._next_blink = 0.07
                else:
                    self._next_blink = random.uniform(2.2, 5.5) / self.pace
            else:
                # Shuts fast, stays shut for a moment, opens a little slower
                self.blink = 1.0 - _ease(p / 0.35) if p < 0.35 else _ease((p - 0.48) / 0.52)

        # Head pat: happy closed eyes, ears flatten, little head bob.
        pat_amt = 0.0
        if self._pat_t >= 0:
            self._pat_t += dt
            if self._pat_t > 1.3:
                self._pat_t = -1.0
            else:
                u = self._pat_t
                pat_amt = min(1.0, u / 0.12) * min(1.0, (1.3 - u) / 0.3)

        # Eyelids
        shown = face.mood if face else self._shown_expr(pz)
        self._lid_expr = _smooth(self._lid_expr, 1.0 if face else LID_OPEN.get(shown, 1.0), 13.0, dt)
        smile = pat_amt > 0.3 or shown == "happy"
        self._arc_k = max(0.0, min(1.0, self._arc_k + (dt if smile else -dt) / 0.2))
        self.lid = self.blink * self._lid_expr * (1.0 - min(1.0, pz["closed"])) * (1.0 - _ease(self._arc_k / 0.6))

        # Into and out of the drawn eyes while hers are shut
        if want != self._eye_drawn:
            if self.lid < 0.12 or ov or smile or self._view != "front":
                self._eye_drawn = want
            elif self._blink_t < 0:
                self._blink_t = 0.0
                self._double_blink = False

        # Ear twitch now and then.
        if self._ear_twitch_t < 0:
            self._next_twitch -= dt
            if self._next_twitch <= 0:
                self._ear_twitch_t = 0.0
                self._ear_side = random.choice((-1, 1))
        twitch = 0.0
        if self._ear_twitch_t >= 0:
            self._ear_twitch_t += dt
            length = 0.6 if pz.get("sit") else 0.22         # seated she is calm: a slower, smaller one
            twitch = math.sin(min(1.0, self._ear_twitch_t / length) * math.pi) * (0.4 if pz.get("sit") else 1.0)
            if self._ear_twitch_t > length:
                self._ear_twitch_t = -1.0
                self._next_twitch = random.uniform(4.0, 9.0)

        # Mouth. Each new syllable (talk level rising through a threshold) picks a mouth shape.
        self._face_talk = 0.5 if self.talk_level > 0.0 else max(0.0, self._face_talk - dt)
        by_face = face is not None and self._face_talk <= 0.0          # her own voice keeps her mouth
        self.mouth = _smooth(self.mouth, face.mouth if by_face else self.talk_level, 30.0 if by_face else 22.0, dt)
        if by_face:
            old = self._face_mouth or [0.0, 0.0]
            self._face_mouth = [_smooth(o, n, 24.0, dt) for o, n in zip(old, (face.wide, face.aside))]
        else:
            self._face_mouth = None
        if by_face:
            if face.mouth > 0.04 and "mouth_" + face.viseme in self.parts:
                self.viseme = face.viseme
        elif self.talk_level > 0.12 >= self._talk_prev:
            self.viseme = random.choices(VISEMES, VISEME_WEIGHTS)[0]
        self._talk_prev = self.talk_level
        if self._expr_left >= 0:
            self._expr_left -= dt
            if self._expr_left < 0:
                self.expression = None

        # Breath and idle sway.
        t = self.t * self.pace + self.phase
        self.breath = 0.5 + 0.5 * self.depth * math.sin(t * (2 * math.pi / 3.6) - math.pi / 2)
        self.sway = self.depth * math.sin(t * (2 * math.pi / 6.0))
        # idle sway, plus a slight tilt toward where she is looking (screen space)
        roll_target = 2.2 * self.sway + HEAD_TILT * self.hx + pz["tilt"] * (-1.0 if self.facing_left else 1.0)
        if self._pat_t >= 0:
            roll_target += pat_amt * 4.0 * math.sin(self._pat_t * 9.0)
        if self.music and self.action == "idle":
            k, turn, beat = self.music
            w = math.pi / beat                  # her head is on a spring: it starts early to be there on the beat
            lag, gain = math.atan2(self.roll.c * w, self.roll.k - w * w), self.roll.k / math.hypot(self.roll.c * w, self.roll.k - w * w)
            side = math.cos(math.pi * turn)     # to one side on one beat, to the other on the next
            roll_target += 6.0 * k * math.cos(math.pi * turn + lag) / max(0.4, gain)
            pz["lean"] += 1.3 * k * side
            pz["squash"] += 0.017 * k * (0.5 + 0.5 * math.cos(2 * math.pi * turn))
        if face:
            roll_target = 0.6 * self.sway + face.roll
            pz["lean"] += 0.18 * self.roll.x * (-1.0 if self.facing_left else 1.0)
        if by_hand:
            roll_target += by_hand["roll"] * (-1.0 if self.facing_left else 1.0)
        self.roll.k, self.roll.c = 40.0 + 110.0 * self._face_k, 9.0 + 12.0 * self._face_k      # (keeps up with a real head)
        self.roll.step(roll_target, dt)

        # Springs: hair lags the head roll; tail sways on its own.
        self.hair.step(-self.roll.x * 0.55 + 0.6 * math.sin(t * 1.3), dt)
        self.bangs.step(-self.roll.x * 0.25, dt)
        self._tail_ph += dt * (2 * math.pi / 2.8) * pz["tail_freq"] * self.pace
        tail_to = pz["tail_amp"] * (7.0 * math.sin(self._tail_ph) + 3.0 * math.sin(t * 1.1 + 0.6))
        self.tail.step(tail_to, dt)
        ear_base = pat_amt * 14.0 + pz["ear"]
        walks = pz["side"] and pz.get("sit") is None        # (seated she is seen from the side as well)
        walk_ear_n = 5.5 * math.sin(2.0 * self._walk_ph - 0.55) if walks else 0.0
        walk_ear_f = 4.5 * math.sin(2.0 * self._walk_ph - 0.85) if walks else 0.0
        self.ear_l.step(ear_base + walk_ear_n + (12.0 * twitch if self._ear_side > 0 else 0.0) + (by_hand["L"] if by_hand else 0.0), dt)
        self.ear_r.step(-ear_base - walk_ear_f - (12.0 * twitch if self._ear_side < 0 else 0.0) - (by_hand["R"] if by_hand else 0.0), dt)
        # v2: side locks swing a little out of phase; tail segments follow the root with a lag
        # (whip); the skirt lags the body sway.
        self.hair_l.step(-self.roll.x * 0.45 + 0.9 * math.sin(t * 1.15 + 0.4), dt)
        self.hair_r.step(-self.roll.x * 0.45 + 0.9 * math.sin(t * 1.15 + 2.0), dt)
        self.tail2.step(self.tail.x * 0.85, dt)
        self.tail3.step(self.tail2.x * 0.95, dt)
        self.skirt.step(-0.6 * self.sway, dt)
        self.ahoge.step(-self.roll.x * 0.9 + 2.0 * math.sin(t * 1.7), dt)
        # A jump: what hangs on her stays behind, and overshoots when she lands
        v = (pz["hop"] - self._hop_was) / dt if dt > 0.0 else 0.0
        high, self._hop_was = max(pz["hop"], self._hop_was), pz["hop"]
        up = 0.0
        if abs(v) > AIR_FROM and high > 5.0 and self._view == "front" and not self.action.startswith(("jetpack", "peek_enter")):    # (flying has its own wind)
            up = -math.copysign(min(1.0, (abs(v) - AIR_FROM) / (AIR_FULL - AIR_FROM)), v)
        self.air.step(up, dt)
        self.air_hair.step(up, dt)
        self.air_tail.step(self.air_hair.x, dt)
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
        b = (self.gest[pid[2:]] if pid.startswith("G:") else
             self.side_parts[pid[2:]] if pid.startswith("S:") else self.parts[pid])["bounds"]
        return QRectF(b["x"], b["y"], b["w"], b["h"])

    def _with_edge(self, pid: str, pix: QPixmap):
        """(where, picture, all of it) to draw. A clear pixel round the texture makes its edges as smooth as
        antialiasing does, and Qt draws a turned picture twice as fast without that."""
        key = pix.cacheKey()
        ready = self._edged.get(pid)
        if ready is None or ready[0] != key:
            wide = QPixmap(pix.width() + 2, pix.height() + 2)
            wide.fill(Qt.GlobalColor.transparent)
            p = QPainter(wide)
            p.drawPixmap(1, 1, pix)
            p.end()
            r = self._part_rect(pid)
            x, y = r.width() / pix.width(), r.height() / pix.height()
            ready = self._edged[pid] = key, r.adjusted(-x, -y, x, y), wide, QRectF(wide.rect())
        return ready[1:]

    def _draw(self, painter: QPainter, pid: str, tf: QTransform, opacity: float = 1.0, half: int | None = None):
        """half: 0 / 1 = only the left / right half of the drawing."""
        if opacity <= 0.003:
            return
        pix = self._texture(pid)
        if opacity > 0.5:
            self._drawn.append((pid, tf))      # (for part_at)
        painter.setTransform(tf)
        if opacity < 1.0:
            painter.setOpacity(opacity)
        if half is None:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.drawPixmap(*self._with_edge(pid, pix))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        else:
            to, src = (QRectF(r.x() + half * r.width() / 2, r.y(), r.width() / 2, r.height())
                       for r in (self._part_rect(pid), QRectF(pix.rect())))
            painter.drawPixmap(to, pix, src)
        if opacity < 1.0:
            painter.setOpacity(1.0)

    def _draw_torso(self, painter: QPainter, body: QTransform):
        """The body, with her shoulders as the current gesture's own drawing has them."""
        sw, op = self._gesture, self._gesture.new()
        g = GESTURES.get(sw.name, {}) if op > 0.003 else {}
        sides = [s for s in ("L", "R") if s in g or "both" in g]
        ends = SHOULDER_ENDS.get(sw.name) if sides else None
        if ends is None:
            self._draw(painter, "torso", body)
        else:
            cut = QPainterPath()
            for s in sides:
                cut.addPolygon(QPolygonF([QPointF(x if s == "R" else 864.0 - x, y) for x, y in ends]))
                cut.closeSubpath()
            whole = QPainterPath()
            whole.addRect(0.0, 0.0, 864.0, 1152.0)
            for path, k in ((whole - cut, 1.0), (cut, 1.0 - op)):
                painter.save()
                painter.setTransform(body)
                painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
                self._draw(painter, "torso", body, k)
                painter.restore()
        for s in sides:
            mirror = "mirror" in g
            pid = "joint_%s_%s" % ({"hips": "hip", "wave_out": "wave"}.get(sw.name, sw.name), "L" if mirror else s)
            if pid in self.gest:
                tf = MIRROR_X * body if mirror else body
                if sw.name == "hips":           # narrowed as much as the arms come in, its inner edge stays at the dress
                    tf = _about(375.0 if s == "R" else 489.0, 547.0, sx=1.0 - HIPS_IN[0] / 36.0, sy=1.0 + HIPS_IN[1] / 24.0) * tf
                self._draw(painter, "G:" + pid, tf, op)

    def _draw_shoulder(self, painter: QPainter, side: str, arm: QTransform, body: QTransform, op: float):
        """The bare upper arm, from the round shoulder of the body into a sleeve that turned with `arm`."""
        turn = arm * body.inverted()[0]
        out = -1.0 if side == "R" else 1.0
        up = -out * math.degrees(math.atan2(turn.m12(), turn.m11()))
        k = op * _ease((up - 6.0) / 10.0)
        if op <= 0.003:
            return

        def at(x, y):
            return QPointF(432.0 + out * (432.0 - x), y)

        def ink(colour, width):
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if k < 0.99:                        # (raised, its own top line would show inside her shoulder)
            self._draw(painter, "G:shoulder_" + side, arm, op - k)
        frill = [(335.5, 588.5), (341.5, 590.5), (344.0, 596.5), (348.0, 601.0), (350.0, 607.5), (354.5, 611.5), (357.0, 617.5)]
        # The line of her shoulder runs on to the upper edge of the cuff, rounder the lower the arm hangs
        high = _ease(up / 38.0)
        top = QPainterPath(at(359.0, 556.0))
        top.quadTo(at(343.0 + 4.0 * high, 565.0 - 4.5 * high), turn.map(at(335.5, 588.5)))
        painter.setTransform(body)
        if k > 0.01:
            # Raised: skin over the end of the round shoulder, and one line under the arm from her body to the cuff
            pit = QPainterPath(at(356.0, 616.0))
            pit.quadTo(at(352.0, 611.0), turn.map(at(357.0, 617.0)))
            skin = QPainterPath(top)
            for q in (turn.map(at(*f)) for f in frill[1:]):
                skin.lineTo(q)
            skin.quadTo(at(352.0, 611.0), at(356.0, 616.0))
            for q in (at(359.0, 602.0), at(355.0, 590.0), at(359.0, 568.0)):
                skin.lineTo(q)
            tone = QLinearGradient(at(354.5, 0.0), at(359.0, 0.0))       # melts into the body's own skin
            tone.setColorAt(0.0, QColor(254, 242, 232))
            tone.setColorAt(1.0, QColor(254, 242, 232, 0))
            painter.setOpacity(k)
            painter.fillPath(skin, tone)
            ink(QColor(92, 30, 34), 1.6)
            painter.drawPath(pit)
        painter.setOpacity(op)
        ink(QColor(92, 30, 34), 1.6)
        painter.drawPath(top)
        if k > 0.01:                        # the frilly edge of the cuff, which the resting arm is drawn without
            painter.setTransform(arm)
            painter.setOpacity(k)
            edge = QPainterPath(at(*frill[0]))
            for (x0, y0), (x1, y1) in zip(frill, frill[1:]):
                edge.quadTo(at((x0 + x1) / 2 + 1.3, (y0 + y1) / 2 - 1.0), at(x1, y1))
            ink(QColor(104, 70, 104), 1.3)
            painter.drawPath(edge)
        painter.setOpacity(1.0)

    def _draw_gesture(self, painter: QPainter, base: QTransform, body_t: QTransform, head_t: QTransform):
        """The drawn arms of the current gesture. body_t / head_t: canvas transforms before `base`."""
        sw = self._gesture
        op = sw.new()
        if op <= 0.003:
            return
        g, t, e = GESTURES[sw.name], self.t, _ease(sw.k)
        ride = _mix(_move(0, -2.0 * self.breath) * body_t, head_t, g["head"])
        if sw.name == "goggles":
            self._draw_goggle_hands(painter, base, body_t, head_t, op, e)
            return
        still = ride
        if sw.name == "sign" and "puff_L" in self.gest:        # the board hides her upper sleeves; only the fists are before it
            for side, s in (("L", 1.0), ("R", -1.0)):
                pv = self.gest[g[side]]["pivot"]
                self._draw(painter, "G:puff_" + side, _about(pv[0], pv[1], rot=s * 0.45 * g["swing"] * (1.0 - e)) * still * base, op)
        if "prop" in g:
            ride = self._draw_prop(painter, base, sw.name, ride, _ease((sw.k - 0.4) / 0.2), e)
        for side in ("L", "R", "both"):
            pid = g.get(side)
            if pid is None:
                continue
            s = -1.0 if side == "R" and "mirror" not in g else 1.0
            pv = self.gest[pid]["pivot"]
            rot, sc = 0.0, 1.0
            if side != "both":
                rot = s * 0.45 * g["swing"] * (1.0 - e)        # arrives from the resting side
            if sw.name == "rps":
                show = self.action == "rps" and self.action_t >= RPS_SHOW
                if show:
                    pid = self._rps + "_R"
                    sc = 1.0 + 0.16 * math.sin(math.pi * min(1.0, (self.action_t - RPS_SHOW) / 0.25))
                elif self.action == "rps":
                    rot += 11.0 * math.sin(self.action_t / RPS_SHOW * 3.0 * 2 * math.pi) * e
                pid = pid if pid in self.gest else g[side]
            elif sw.name == "rub":
                rot += 4.0 * math.sin(t * 9.0) * e
            elif sw.name == "cover":
                u = self.action_t if self.action == "hide" else 0.0
                rot += s * 13.0 * _ease((u - 1.9) / 0.25)           # opens up to peek
            elif sw.name == "poke":
                sc = 1.0 + 0.14 * max(0.0, math.sin(self.action_t * 9.5)) ** 2 * e
            elif sw.name == "game":
                rot += s * 1.6 * math.sin(t * (13.0 if s > 0 else 11.0)) * e
            elif sw.name == "cheer":
                rot += s * 4.0 * math.sin(t * 11.0) * e
            elif sw.name in ("wave", "wave_out"):
                rot += 3.0 * math.sin(t * 10.0 - 0.6) * e
            elif sw.name == "point":
                rot += 2.0 * math.sin(t * 3.2) * e
            elif sw.name == "heart":
                sc = (0.9 + 0.1 * e) * (1.0 + 0.035 * max(0.0, math.sin(self.action_t * 7.0)) ** 2)
            elif sw.name == "hips":
                rot += s * 0.8 * math.sin(t * 1.7) * e
            if sw.name == "hips":
                ride = _move(-s * HIPS_IN[0], HIPS_IN[1]) * still
            arm = _about(pv[0], pv[1], rot=rot, sx=sc, sy=sc) * (MIRROR_X * ride if "mirror" in g else ride)
            if sw.name in ("wave", "wave_out") and "wave_hand_L" in self.gest:     # waves from the wrist, behind the cuff
                hv = self.gest["wave_hand_L"]["pivot"]
                self._draw(painter, "G:wave_hand_L", _about(hv[0], hv[1], rot=17.0 * math.sin(t * 10.0) * e) * arm * base, op)
            if sw.name == "tea" and "puff_" + side in self.gest:       # lifts from the elbow: the puff stays at her shoulder
                self._draw(painter, "G:puff_" + side, _about(pv[0], pv[1], rot=rot) * still * base, op)
                pid = "fore_" + side
            elif sw.name == "sign" and "fore_" + side in self.gest:
                pid = "fore_" + side
            if sw.name in ("flag", "inspect"):                       # her whole arm swings: skin between sleeve and shoulder
                self._draw_shoulder(painter, side, arm * base, body_t * base, op)
            self._draw(painter, "G:" + pid, arm * base, op)
            if pid == "cheer_L":
                self._cheer_hand = arm * base

    def _draw_prop(self, painter: QPainter, base: QTransform, name: str, ride: QTransform, op: float, e: float) -> QTransform:
        """The thing she holds, behind her fists. Returns the transform the arms should move with."""
        pid, x, y = GESTURES[name]["prop"]
        u, t = self.action_t, self.t
        if name in ("flag", "inspect"):                    # swings round the fist
            # Fist and handle turn as one from the shoulder; the magnifier is raised to her eye
            rot = (9.0 * math.sin(u * 10.0) if name == "flag" else 38.0 + 5.0 * math.sin(u * 1.6)) * e
            ride = _about(352.0, 588.0, rot=rot) * ride
            gx, gy, turn, flip = GRIPS[pid]
            hold = QTransform.fromScale(-1.0 if flip else 1.0, 1.0) * _move(-gx, -gy)
            self._draw(painter, "G:" + pid, hold * _about(0.0, 0.0, rot=turn) * _move(*FIST) * ride * base, op)
            return ride
        elif name == "tea":                                # up to her lips and down again
            sip = _ease((u % 4.5 - 1.2) / 0.5) * _ease((3.2 - u % 4.5) / 0.5) * e
            ride = _move(0.0, -70.0 * sip) * ride
            local = _about(x, y, rot=-9.0 * sip)
        else:
            amp, f = {"sign": (2.5, 2.6), "game": (3.0, 5.0), "read": (1.0, 0.9)}.get(name, (2.0, 1.7))
            local = _about(x, y, rot=amp * math.sin((u if name == "sign" else t) * f) * e)
        k = 0.8 + 0.2 * e
        tf = QTransform.fromScale(k, k) * _move(x, y) * local * ride * base
        self._draw(painter, "G:" + pid, tf, op)
        if name == "sign" and self.sign_text:
            if self.facing_left:
                tf = QTransform.fromScale(-1.0, 1.0) * tf          # keep the writing readable
            painter.setTransform(tf)
            painter.setOpacity(op)
            font = QFont(fonts("Microsoft YaHei")[0])
            font.setBold(True)
            text = self.sign_text
            if len(text) > 3:                                  # two short lines read better than a tiny one
                cut = (len(text) + 1) // 2
                if " " in text:                                # between words, near the middle
                    cut = min((i for i, x in enumerate(text) if x == " "), key=lambda i: abs(i - len(text) / 2))
                    text = text[:cut] + "\n" + text[cut + 1:]
                elif original() or not text.isascii():
                    text = text[:cut] + "\n" + text[cut:]
            widest = max(len(x) for x in text.split("\n")) * (0.62 if text.isascii() and not original() else 1.0)
            font.setPixelSize(int(min(86.0 if "\n" not in text else 64.0, 270.0 / widest)))
            painter.setFont(font)
            painter.setPen(QColor(74, 52, 128))
            painter.drawText(QRectF(-150.0, -105.0 if "\n" in text else -123.0, 300.0, 158.0), int(Qt.AlignmentFlag.AlignCenter), text)
            painter.setOpacity(1.0)
        elif name == "tea":
            pen = QPen(QColor(255, 255, 255), 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setTransform(tf)
            painter.setPen(pen)
            for i in range(3):                               # steam
                v = (t * 0.5 + i / 3.0) % 1.0
                painter.setOpacity(0.75 * op * math.sin(math.pi * v))
                x0, y0 = -30.0 + 22.0 * i, -60.0 - 45.0 * v
                path = QPainterPath(QPointF(x0, y0))
                path.cubicTo(QPointF(x0 + 12, y0 - 12), QPointF(x0 - 12, y0 - 24), QPointF(x0, y0 - 36))
                painter.drawPath(path)
            painter.setOpacity(1.0)
        return ride

    def _draw_outfit(self, painter: QPainter, pid: str, before: int, tf_hat: QTransform, tf_scarf: QTransform, scarf_at: str):
        """Headwear or scarf whose turn it is just below layer `pid` (before: 0 front, 1 side view)."""
        pre = "G:O:S:" if before else "G:O:"
        hat, sc = self._hat, self._scarf
        if hat.name is not None and HEADWEAR[hat.name][before] == pid:
            k = _ease(hat.k)                             # drops into place
            hat_tf = _move(0.0, -26.0 * (1.0 - k)) * tf_hat
            self._draw(painter, pre + hat.name, hat_tf, k)
            if hat.name == "headphones" and self.operator_mode:
                self._draw_operator_headset(painter, before, hat_tf, k)
        if sc.name is not None and pid == scarf_at:
            self._draw(painter, pre + "scarf", tf_scarf, _ease(sc.k))

    def _draw_operator_headset(self, painter: QPainter, before: int, tf: QTransform, opacity: float):
        """Radio antenna, curved boom mic, and pulsing status LED attached to her headphones."""
        if opacity <= 0.02:
            return
        painter.save()
        painter.setTransform(tf)
        painter.setOpacity(opacity)

        st = self.operator_state
        pulse = 0.5 + 0.5 * math.sin(self.t * (7.5 if st == "listening" else 4.0))
        if st == "listening":
            led_col = QColor(56, 166, 255)      # Apple sky blue
        elif st == "running":
            led_col = QColor(52, 211, 153)      # mint cyan
        else:
            led_col = QColor(178, 164, 240)     # calm lavender

        if before == 1:
            # Side view: antenna + radio unit on near earcup + boom mic toward mouth
            ant_base, ant_tip = QPointF(338.0, 365.0), QPointF(322.0, 290.0)
            boom_start = QPointF(362.0, 416.0)
            boom_c1, boom_c2 = QPointF(425.0, 492.0), QPointF(492.0, 490.0)
            mic_pos = QPointF(542.0, 478.0)
        else:
            # Front view: antenna on left earcup + boom mic curving to cheek/mouth
            ant_base, ant_tip = QPointF(232.0, 330.0), QPointF(216.0, 264.0)
            boom_start = QPointF(246.0, 416.0)
            boom_c1, boom_c2 = QPointF(292.0, 488.0), QPointF(346.0, 492.0)
            mic_pos = QPointF(392.0, 484.0)

        # Antenna mast + glowing tip
        painter.setPen(QPen(QColor(46, 52, 74), 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(ant_base, ant_tip)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(led_col.red(), led_col.green(), led_col.blue(), int(90 + 130 * pulse)))
        painter.drawEllipse(ant_tip, 9.0 + 3.0 * pulse, 9.0 + 3.0 * pulse)
        painter.setBrush(led_col)
        painter.drawEllipse(ant_tip, 4.5, 4.5)

        # Animated soundwave arcs near antenna when listening
        if st == "listening":
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for k in range(2):
                prog = (self.t * 1.15 + k * 0.5) % 1.0
                r_arc = 12.0 + prog * 18.0
                alpha = int((1.0 - prog) * 190)
                painter.setPen(QPen(QColor(96, 185, 255, alpha), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawArc(QRectF(ant_tip.x() - r_arc, ant_tip.y() - r_arc, r_arc * 2, r_arc * 2), 35 * 16, 110 * 16)

        # Curved boom arm
        boom = QPainterPath(boom_start)
        boom.cubicTo(boom_c1, boom_c2, mic_pos)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(38, 43, 62), 5.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(boom)
        painter.setPen(QPen(QColor(115, 130, 168, 170), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawPath(boom)

        # Mic capsule + status LED dot
        painter.setPen(QPen(QColor(24, 28, 44), 1.8))
        painter.setBrush(QColor(52, 58, 82))
        painter.drawRoundedRect(QRectF(mic_pos.x() - 9.0, mic_pos.y() - 6.0, 18.0, 12.0), 6.0, 6.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(led_col.red(), led_col.green(), led_col.blue(), int(170 + 85 * pulse)))
        painter.drawEllipse(QPointF(mic_pos.x() + 3.0, mic_pos.y()), 2.8, 2.8)

        painter.restore()

    # ------------------------------------------------------------------ jetpack
    def _draw_jet(self, painter: QPainter, view: str, body: QTransform):
        """Fire and pack, behind her body and in front of the long hair."""
        if self._jet.name is None:
            return
        from ui.rig_jet import draw_flame, draw_glow
        k = _ease(self._jet.k)
        side = view == "side"
        vx, vy = self._fv
        bend = -70.0 * vx * (0.35 if side else 1.0)
        for i, (x, y, ang) in enumerate(JET_NOZZLES[view]):
            draw_glow(painter, body, x, y + 30.0, 120.0, self._thrust * k)
            draw_flame(painter, _about(x, y, rot=ang) * body, x, y, self._thrust * k, bend, self.t, 2.1 * i, 1.1)
        pid = "J:S:pack" if side else "J:pack"
        pv = self.gest[pid]["pivot"]
        size = 0.7 + 0.3 * k + 0.1 * math.sin(math.pi * k)
        buzz = 1.1 * math.sin(self.t * 83.0) * self._thrust
        self._draw(painter, "G:" + pid, _about(pv[0], pv[1], rot=4.0 if side else 0.0, sx=size * (1.0 if side else JET_WIDE), sy=size)
                   * _move(JET_BACK if side else 0.0, buzz) * body, min(1.0, 1.6 * k))

    def _draw_straps(self, painter: QPainter, view: str, body: QTransform):
        if self._jet.name is not None:
            for pid in (("J:S:strap",) if view == "side" else ("J:strap_L", "J:strap_R")):
                self._draw(painter, "G:" + pid, body, _ease(self._jet.k))

    def _draw_goggles(self, painter: QPainter, view: str, head: QTransform, body: QTransform, worn: bool):
        """worn: on her face, under the fringe. Otherwise in her hands, in front of everything,
        on their way between her face and her chest (self._gog_at, 0..1)."""
        g, at = _ease(self._goggles), self._gog_at
        pid = "J:S:goggles" if view == "side" else "J:goggles"
        if g <= 0.01 or pid not in self.gest:
            return
        over = _ease(at / 0.05)
        op = g * (1.0 - over if worn else over)
        if op <= 0.003:
            return
        if worn:
            self._draw(painter, "G:" + pid, head, op)
            return
        pv = self.gest[pid]["pivot"]
        s = (1.0 - 0.2 * at) * (0.75 + 0.25 * g)
        tf = _about(pv[0], pv[1], sx=s, sy=s) * _move(0.0, self._hand_y(at) - HANDS_FACE - 8.0 * at) * _mix(head, body, at)
        painter.save()                           # the loose strap ends would show
        painter.setTransform(tf)
        b = self.gest[pid]["bounds"]
        painter.setClipRect(QRectF(b["x"] + 64.0, b["y"], b["w"] - 128.0, b["h"]), Qt.ClipOperation.IntersectClip)
        self._draw(painter, "G:" + pid, tf, op)
        painter.restore()

    @staticmethod
    def _hand_y(at: float) -> float:
        """Canvas row of her hands while they hold the goggles: 0 at her eyes, 1 at her chest."""
        return HANDS_FACE + (HANDS_CHEST - HANDS_FACE) * at

    def _draw_goggle_hands(self, painter: QPainter, base: QTransform, body_t: QTransform, head_t: QTransform,
                           op: float, e: float):
        """Both arms between "hands at her eyes" and "fists at her chest": each drawing foreshortens
        toward the shoulder, and they change over where both are shortest."""
        at = self._gog_at
        y = self._hand_y(at)
        ride = _mix(_move(0, -2.0 * self.breath) * body_t, head_t, 0.85 * (1.0 - at))
        low = _ease((y - 566.0) / 18.0)
        for side, s in (("L", 1.0), ("R", -1.0)):
            for pid, root, hand, least, k in (("cover_" + side, 600.0, HANDS_FACE, 0.35, 1.0 - low),
                                              ("hold_" + side, 588.0, HANDS_CHEST, 0.45, low)):
                if k <= 0.003:
                    continue
                sy = max(least, (y - root) / (hand - root))
                pv = self.gest[pid]["pivot"]
                arm = _about(pv[0], root, sy=sy) * _about(pv[0], pv[1], rot=s * 11.0 * (1.0 - e)) \
                    * _move(0.0, y - (root + (hand - root) * sy))
                self._draw(painter, "G:" + pid, arm * ride * base, op * k)

    def _draw_smoke(self, painter: QPainter, base: QTransform):
        if self.pose["smoke"]:
            from ui.rig_jet import draw_puff
            for x, y, age, size, seed in self.pose["smoke"]:
                draw_puff(painter, base, x, y, age, size, seed)

    def _draw_tears(self, painter: QPainter, tf: QTransform,
                    at=((338.0, 0.0), (522.0, 0.45), (352.0, 0.55), (508.0, 0.95))):
        painter.setTransform(tf)
        painter.setPen(QPen(QColor(255, 255, 255, 210), 2.5))
        painter.setBrush(QColor(140, 200, 255, 225))
        for x, ph in at:
            v = (self.t * 0.75 + ph) % 1.0
            painter.setOpacity(min(1.0, v / 0.15, (1.0 - v) / 0.2))
            y = 458.0 + 62.0 * v * v
            path = QPainterPath(QPointF(x, y - 13.0))
            path.cubicTo(QPointF(x + 3, y - 5), QPointF(x + 8, y), QPointF(x + 7, y + 5))
            path.cubicTo(QPointF(x + 5, y + 12), QPointF(x - 5, y + 12), QPointF(x - 7, y + 5))
            path.cubicTo(QPointF(x - 8, y), QPointF(x - 3, y - 5), QPointF(x, y - 13.0))
            painter.drawPath(path)
        painter.setOpacity(1.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _place_signs(self, painter: QPainter, head: QTransform, view: str):
        """Effect icons (heart, "!", "?") float by the head; drawn upright even when mirrored."""
        dx, dy = (SIDE_SIGN[0] - FRONT_SIGN[0], SIDE_SIGN[1] - FRONT_SIGN[1]) if view == "side" else (0.0, 0.0)
        size = math.sqrt(abs(head.determinant())) / max(1e-6, self._pix_scale)
        at = [(name, head.map(QPointF(fx + dx, fy + dy)), size * scale, alpha) for name, fx, fy, alpha, scale in self.pose["fx"]]
        if self._signs is None:
            self._draw_signs(painter, at)
        else:
            self._signs[view] = at

    def _draw_signs(self, painter: QPainter, at: list):
        """at: (icon, middle, size, opacity) on the painter's device."""
        for name, c, k, alpha in at:
            pix = self._fx_pix.get(name)
            if pix is None or alpha <= 0.01:
                continue
            w, h = pix.width() * k, pix.height() * k
            painter.setTransform(QTransform())
            painter.setOpacity(min(1.0, alpha))
            painter.drawPixmap(QRectF(c.x() - w / 2, c.y() - h / 2, w, h), pix, QRectF(pix.rect()))
            painter.setOpacity(1.0)

    @staticmethod
    def _eye_ids(side: str):
        """(eye white, iris, highlight) part ids: front sides "L"/"R", side-pack sides "S:near"/"S:far"."""
        if side.startswith("S:"):
            return "S:eye_%s_sclera" % side[2:], "S:eye_%s_iris" % side[2:], None
        return "eye_%s_sclera" % side, "eye_%s_iris" % side, "eye_%s_highlight_main" % side

    def _eye_rect(self, side: str) -> QRectF:
        """Canvas rect of the eye buffer: the eye white plus the iris at rest."""
        sclera, iris, _ = self._eye_ids(side)
        return self._part_rect(sclera).united(self._part_rect(iris))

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

        sclera, iris, _ = self._eye_ids(side)
        sil = QImage(img.size(), QImage.Format.Format_ARGB32_Premultiplied)
        sil.fill(0)
        p = QPainter(sil)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(at(iris), self._pix[iris], QRectF(self._pix[iris].rect()))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(sil.rect(), QColor(255, 251, 253))
        p.end()

        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(at(sclera), self._pix[sclera], QRectF(self._pix[sclera].rect()))
        p.drawImage(0, 0, sil)
        p.end()
        self._eye_buf[key] = img
        return img

    def _lid_ids(self, side: str):
        """(upper lashes, closed line) part ids of an eye."""
        if side.startswith("S:"):
            return "S:eye_%s_lashes" % side[2:], "S:eye_%s_closed" % side[2:]
        return "eye_%s_lashes_upper" % side, "eye_%s_closed" % side

    def _lid_curves(self, side: str):
        """Textures and curves the lid frames are built from, in pixels of the lid rect `er`."""
        key = "lidsrc_" + side
        if key in self._eye_buf:
            return self._eye_buf[key]
        import numpy as np
        lash, shut = self._lid_ids(side)
        er = self._eye_rect(side)
        rect = er.united(self._part_rect(lash)).united(self._part_rect(shut))
        smile = None if side.startswith("S:") else "eye_%s_happy" % side
        if smile not in self._pix:
            smile = None
        if smile:
            rect = rect.united(self._part_rect(smile))
        rect = rect.adjusted(-2, -2, 2, 2)
        k = max(0.4, self._pix_scale)           # fine enough to trace the strokes on a tiny pet
        w, h = max(1, round(rect.width() * k)), max(1, round(rect.height() * k))

        def arr(draw):
            img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0)
            p = QPainter(img)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.setTransform(_move(-rect.x(), -rect.y()) * QTransform.fromScale(w / rect.width(), h / rect.height()))
            draw(p)
            p.end()
            return np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(h, w, 4).astype(np.float32)

        def part(pid):
            return arr(lambda p: p.drawPixmap(self._part_rect(pid), self._pix[pid], QRectF(self._pix[pid].rect())))

        base = self._eye_base(side)
        a_lash, a_shut = part(lash), part(shut)
        a_eye = arr(lambda p: p.drawImage(er, base, QRectF(base.rect())))
        xs = np.arange(w, dtype=np.float32)

        def centre(a):
            """Smooth curve through the middle of the thickest stroke of each column."""
            px, py = [], []
            solid = min(110.0, 0.4 * float(a[..., 3].max()))
            for x in range(w):
                on = np.flatnonzero(a[:, x, 3] > solid)
                if len(on):
                    runs = np.split(on, np.flatnonzero(np.diff(on) > 1) + 1)
                    run = max(runs, key=len)
                    if len(run) >= max(2, 3.5 * k):
                        px.append(x)
                        py.append((run[0] + run[-1]) / 2.0)
            if len(px) < 8:
                return np.full(w, h * 0.6)      # unreadable drawing: a level lid still works
            px, py = np.array(px, float), np.array(py, float)
            m = np.ones(len(px), bool)
            for _ in range(3):
                f = np.polyfit(px[m], py[m], 2)
                err = np.abs(np.polyval(f, px) - py)
                m = err <= max(1.5, 2.0 * float(np.median(err)))
            return np.polyval(f, np.clip(xs, px[0], px[-1]))

        c_open, c_shut = centre(a_lash), centre(a_shut)
        on = a_eye[..., 3] > 60
        has = on.any(0)
        top = np.where(has, on.argmax(0), h)
        bottom = np.where(has, h - on[::-1].argmax(0), 0)
        if not side.startswith("S:"):
            # The front lash drawings carry a sliver of iris outline; it must not ride down with the lid
            ir = self._part_rect(self._eye_ids(side)[1])
            x0, x1 = (ir.left() - 6.0 - rect.x()) * k, (ir.right() + 6.0 - rect.x()) * k
            yy = np.arange(h, dtype=np.float32)[:, None]
            keep = np.clip(c_open[None, :] + 9.0 * k - yy + 0.5, 0.0, 1.0)
            a_lash = a_lash * np.where((xs >= x0) & (xs <= x1), keep, 1.0)[..., None]
        a_arc = part(smile) if smile else None
        c_arc = centre(a_arc) if smile else None
        out = (rect, er, w, h, a_lash, a_shut, c_open, c_shut, np.minimum(c_open, top), bottom, a_arc, c_arc)
        self._eye_buf[key] = out
        return out

    def _lid_frame(self, side: str, level: int):
        """(rect, lashes image, eye mask image) with the lid `level`/LID_LEVELS of the way down;
        negative levels bend the closed line into the smiling arc (-LID_LEVELS).

        The lashes slide and bend from the open curve to the closed line, the eye is cut off
        along them, and near the end the lower lid comes up to meet them."""
        key = "lid_%s_%d" % (side, level)
        if key in self._eye_buf:
            return self._eye_buf[key]
        import numpy as np
        rect, er, w, h, a_lash, a_shut, c_open, c_shut, top, bottom, a_arc, c_arc = self._lid_curves(side)
        u = level / LID_LEVELS
        if level < 0:                           # same bend, from the closed line to the smile
            a_lash, a_shut, c_open, c_shut, u = a_shut, a_arc, c_shut, c_arc, -u
        yy = np.arange(h, dtype=np.float32)[:, None]

        def shifted(a, dy):
            src = yy - dy[None, :]
            y0 = np.floor(src).astype(int)
            f = (src - y0)[..., None]
            cols = np.arange(w)[None, :]

            def take(y):
                return a[np.clip(y, 0, h - 1), cols] * ((y >= 0) & (y < h))[..., None]
            return take(y0) * (1.0 - f) + take(y0 + 1) * f

        # Lashes bend down; the closed line fades in solid on top, then they go
        f0 = 0.62 if level > 0 else 0.4
        new, old = min(1.0, max(0.0, (u - f0) / 0.2)), 1.0 - min(1.0, max(0.0, (u - f0 - 0.18) / 0.2))
        img = shifted(a_lash, u * (c_shut - c_open)) * old
        if new > 0.0:
            s_ = shifted(a_shut, (u - 1.0) * (c_shut - c_open)) * new
            img = s_ + img * (1.0 - s_[..., 3:] / 255.0)
        upper = top + (c_shut - top) * u
        lower = bottom + 1.0 + (c_shut - bottom - 1.0) * u ** 2.5
        m = np.clip(yy - upper[None, :] + 0.5, 0.0, 1.0) * np.clip(lower[None, :] - yy + 0.5, 0.0, 1.0)
        mask = np.repeat((m * 255.0)[..., None], 4, axis=2)

        def qimg(a):
            buf = np.ascontiguousarray(np.clip(a + 0.5, 0, 255).astype(np.uint8))
            return QImage(buf.data, w, h, w * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()
        out = (rect, qimg(img), qimg(mask))
        self._eye_buf[key] = out
        return out

    def _draw_lidded_eye(self, painter: QPainter, side: str, tf: QTransform, img: QImage, openness: float):
        """Eye image cut off by the lid, with the lashes lying on the cut."""
        level = min(LID_LEVELS, max(0, round((1.0 - openness) * LID_LEVELS)))
        rect, lash, mask = self._lid_frame(side, level)
        er = self._eye_rect(side)
        painter.setTransform(tf)
        if level < LID_LEVELS:
            p = QPainter(img)                   # (the buffer is refilled on every frame)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            p.setTransform(_move(-er.x(), -er.y()) * QTransform.fromScale(img.width() / er.width(), img.height() / er.height()))
            p.drawImage(rect, mask, QRectF(mask.rect()))
            p.end()
            painter.drawImage(er, img, QRectF(img.rect()))
        painter.drawImage(rect, lash, QRectF(lash.rect()))

    def _draw_smile_lid(self, painter: QPainter, side: str, tf: QTransform, v: float):
        """Shut eye, bent `v` (0..1) of the way from the closed line to the smiling arc."""
        rect, lash, _ = self._lid_frame(side, -max(1, round(v * LID_LEVELS)))
        painter.setTransform(tf)
        painter.drawImage(rect, lash, QRectF(lash.rect()))

    def _eye_image(self, side: str, gx: float, gy: float, iris: str | None = None, scale: float = 1.0,
                   reach: float = 1.0) -> QImage:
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
        r = math.hypot(gx, gy)
        if r > 1.0:
            gx /= r
            gy /= r
        ox = gx * 9.5
        oy = -gy * (5.2 if gy > 0.0 else 6.8 * reach)
        _, iris0, highlight = self._eye_ids(side)
        iris = iris or iris0
        for pid, par in ((iris, 1.0), (highlight, 1.0)):
            if pid is None or pid not in self._pix:
                continue  # v2 irises have the highlight painted in
            r = self._part_rect(pid).translated(ox * par - er.x(), oy * par - er.y())
            if scale != 1.0:
                c = r.center()
                r = QRectF(c.x() - r.width() * scale / 2.0, c.y() - r.height() * scale / 2.0, r.width() * scale, r.height() * scale)
            pix = self._texture(pid)
            p.drawPixmap(QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k), pix, QRectF(pix.rect()))
        p.end()
        return buf

    def _side_legs(self, body: QTransform, stride_scale: float = 1.0, is_ninja: bool = False,
                   lean: float = 0.0) -> dict:
        """Leg chains of the side walk (canvas transforms, before `base`).

        Compensates for the resting tilt of each drawn leg, scales the far leg slightly
        for 3/4 perspective, and uses two-phase knee/ankle curves for a symmetric gait.
        """
        j = self.side["joints"]
        a = self._walk_stride() * stride_scale
        # True vertical-stance compensation shifted equally -1.5 deg forward so both legs
        # pass vertical and land symmetrically at 180-deg half-cycle intervals.
        hip_bias = {"near": -7.5 * stride_scale, "far": 3.0 * stride_scale}
        # Leaning the whole figure forward would lower the far hip (it sits further forward in
        # 3/4 view) and lift the near one, so one step lands deeper than the other. Each leg is
        # shifted back up/down by that amount (hidden under the skirt) to keep the hips level.
        hip_mid = (j["hip_near"][0] + j["hip_far"][0]) / 2.0
        lean_s = math.sin(math.radians(lean))
        out = {}
        for side, ph in (("near", self._walk_ph), ("far", self._walk_ph + math.pi)):
            persp = 0.98 if side == "far" else 1.0
            a_side = a * persp
            fwd = math.sin(ph)
            swing = math.cos(ph)                          # swing > 0: leg advancing forward
            hip = hip_bias[side] - a_side * fwd           # negative = forward (canvas +x)
            # Knee folds back only while the leg swings forward. The v3 leg parts overlap at the
            # knee, so walking bends up to ~40 deg and the sprint ~50 deg without a visible break.
            knee = (
                1.80 * a_side * (max(0.0, swing) ** 1.25)
                if is_ninja
                else 2.00 * a_side * (max(0.0, swing) ** 1.4)
            )
            # Ankle roll: flat stance + gentle push-off; mild trail in swing
            if swing <= 0.0:
                # Push-off fades with the stride: standing or seated (stride 0) it would otherwise
                # snap 4 deg -> 0 every cycle, and the sole grounding bounces the whole body with it
                foot = -(hip + knee) + 4.0 * stride_scale * (max(0.0, -fwd) ** 2.0)
            else:
                foot = -(hip + knee) * 0.45
            foot = max(-20.0, min(20.0, foot))
            th = _about(*j["hip_" + side], rot=hip) * _move(0.0, -(j["hip_" + side][0] - hip_mid) * lean_s) * body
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
        settling = (not self.pose["side"]) and (self._side_settle_t > 0.0 or self._side_still)
        rem = 0.0 if self._side_still else (self._side_settle_t / max(1e-3, self._side_settle_dur)) if settling else 1.0
        # First ~68% of settle smoothly brakes to upright side-standing; remaining ~32% holds cleanly
        move_k = _ease((rem - 0.32) / 0.68) if settling else 1.0
        ninja = (self.action == "ninja_run") or (settling and self._side_settle_from_ninja)
        a = self._walk_stride()
        push = None if settling else self.pose.get("push")
        sit = None if settling else self.pose.get("sit")
        fly = self.pose["fly"] if sit is None and not push else 0.0
        if fly > 0.01:
            move_k = 0.0
            lean = 0.0
            bob_amp = 0.0
        elif sit is not None:
            move_k = 0.0                      # standing still; the sit pose is built below
            lean = 0.0
            bob_amp = 0.0
        elif push:
            # Pushing a window: leaning into it, short trudging steps while it moves
            reach, strain, stepping = push
            move_k = 0.65 * self._push_step_k
            lean = 12.0 * reach + 0.8 * math.sin(self.t * 15.0) * strain
            bob_amp = 4.0 * self._push_step_k
        elif ninja:
            lean = (16.5 + 1.1 * math.cos(2.0 * self._walk_ph)) * move_k
            bob_amp = 0.0  # the sprint hop below sets her height
        else:
            lean = (0.3 + 0.025 * a + 0.30 * math.cos(2.0 * self._walk_ph)) * move_k
            bob_amp = min(10.0, SIDE_LEG_LEN * (1.0 - math.cos(math.radians(a))) * 0.55) * move_k
        # Symmetric double-frequency pendulum bob: highest (-bob_amp) at passing (ph=0, pi),
        # lowest (0.0) at contact (ph=pi/2, 3pi/2) — guarantees identical bounce on both steps.
        dy = -bob_amp * (0.5 + 0.5 * math.cos(2.0 * self._walk_ph))
        body = _about(432.0, FEET_Y, rot=lean) * _move(self.side.get("offsetX", 0.0), dy)
        legs = self._side_legs(body, stride_scale=move_k, is_ninja=ninja, lean=lean)
        # Keep the soles on the ground: walking always has a foot down, so the foot nearest its
        # floor line is pinned to it; the sprint may leave the ground but never sinks below it.
        # Each foot has its own floor line (where it stands at rest): in 3/4 view the far foot
        # stands higher on the picture, and one shared line would make her limp.
        def ground_gap(lg):
            return min(max(py for _, py in self.side["soles"][s])
                       - max(lg[s]["foot"].map(QPointF(px, py)).y() for px, py in self.side["soles"][s])
                       for s in ("near", "far"))
        fix = ground_gap(legs)
        if ninja:
            # Sprint: the body rides a smooth hop that is the same on both steps,
            # height(ph) = lift + SPRINT_HOP * sin^2(ph + phase). `lift` is the least that keeps
            # every sole on or above the ground over the whole cycle, so the feet touch down once
            # per step and are in the air (flight) the rest of the time.
            ph0 = self._walk_ph
            cache = self.__dict__.setdefault("_sprint_lift", {})
            key = (round(move_k, 3), round(a, 2))      # the lift only depends on these
            lift = cache.get(key)
            if lift is None:
                lift = 0.0
                for i in range(SPRINT_SAMPLES):         # fixed phases over a whole stride
                    self._walk_ph = i * 2.0 * math.pi / SPRINT_SAMPLES
                    li = (16.5 + 1.1 * math.cos(2.0 * self._walk_ph)) * move_k
                    bi = _about(432.0, FEET_Y, rot=li) * _move(self.side.get("offsetX", 0.0), 0.0)
                    need = -ground_gap(self._side_legs(bi, stride_scale=move_k, is_ninja=True, lean=li))
                    lift = max(lift, need - SPRINT_HOP * move_k * math.sin(self._walk_ph + SPRINT_HOP_PHASE) ** 2)
                self._walk_ph = ph0
                if len(cache) > 256:
                    cache.clear()
                cache[key] = lift
            fix = -(lift + SPRINT_HOP * move_k * math.sin(ph0 + SPRINT_HOP_PHASE) ** 2)
        if abs(fix) > 0.01:
            body = body * _move(0.0, fix)
            legs = self._side_legs(body, stride_scale=move_k, is_ninja=ninja, lean=lean)

        order = self.side_order

        def tail(parent, *rots):
            if self._touched:
                rots = self._touched_tail("side", rots)
            out = []
            for pid, rot in zip(("tail_1", "tail_2", "tail_3"), rots):
                parent = _about(*j[pid], rot=rot) * parent
                out.append(parent)
            return out
        if fly > 0.01:
            # Flying: leaning into it from the hips, legs trailing, one arm ahead and one swept back
            k, t = fly, self.t
            vx, vy = self._fv
            kick = math.sin(t * 3.4)
            lean = (7.0 + 15.0 * vx + 1.2 * math.sin(t * 1.9)) * k
            body = _about(432.0, 800.0, rot=lean) * _move(self.side.get("offsetX", 0.0), -self.pose["hop"])
            legs = {}
            for side_, th_, kn_, ph in (("near", 15.0, 24.0, 1.0), ("far", 5.0, 16.0, -1.0)):
                th = _about(*j["hip_" + side_], rot=(th_ + 4.0 * kick * ph) * k) * body
                sh = _about(*j["knee_" + side_], rot=(kn_ - 6.0 * kick * ph) * k) * th
                legs[side_] = {"thigh": th, "shin": sh, "foot": _about(*j["ankle_" + side_], rot=16.0 * k) * sh, "fwd": 0.0}
            flut = 2.5 * math.sin(t * 6.1) * k
            arm_n = _about(*j["shoulder_near"], rot=40.0 * k + flut) * body
            fore_n = _about(*j["elbow_near"], rot=6.0 * k) * arm_n
            hand_n = _about(*j["wrist_near"], rot=6.0 * k) * fore_n
            arm_f = _about(*j["shoulder_far"], rot=14.0 - 62.0 * k - flut) * body
            fore_f = _about(*j["elbow_far"], rot=-8.0 * k) * arm_f
            hand_f = _about(*j["wrist_far"], rot=-8.0 * k) * fore_f
            head = _about(*j["neck"], rot=0.4 * self.roll.x - lean * 0.75 - 5.0 * vy * k) * body
            t1, t2, t3 = tail(body, 16.0 * k - self.tail.x * 0.5,
                              5.0 * k - self.tail2.x * 0.6, 4.0 * k - self.tail3.x * 0.7)
            skirt = _about(455.0, 690.0, rot=(5.0 + 5.0 * vx + 1.2 * math.sin(t * 7.0)) * k + 0.5 * self.skirt.x) * body
            back_hair_rot = (3.0 + 8.0 * vx + 1.3 * math.sin(t * 5.7)) * k + self.hair.x * 0.4
            ahoge_rot = 10.0 * vx * k + self.ahoge.x * 0.6
            ear_n_rot = 8.0 * vx * k + self.ear_l.x * 0.5
            ear_f_rot = -6.0 * vx * k + self.ear_r.x * 0.5
        elif sit is not None:
            # Seated: the thighs come forward level, the hips sink onto the sit line; on a window
            # edge the lower legs hang over it and swing by turns, on the floor they lie out flat.
            # Blended in by `sit` (0 standing -> 1 seated); the legs stay behind the skirt.
            k, P = sit, SIT_STYLES.get(self.sit_style, SIT_STYLES["edge"])
            breathe = math.sin(self.t * 1.7) * k
            amp = P["swing"] * k * (0.65 + 0.35 * math.sin(self.t * 0.41))
            swing = {"near": amp * math.sin(self.t * 2.7), "far": amp * math.sin(self.t * 2.7 + math.pi)}
            wiggle = 6.0 * k * math.sin(self.t * 1.1) if P["swing"] == 0.0 else 0.0
            pelvis = _move(0.0, P["drop"] * k) * body
            legs = {}
            for side_ in ("near", "far"):
                th = _about(*j["hip_" + side_], rot=(P["thigh"] + (P["far_thigh"] if side_ == "far" else 0.0)) * k) * pelvis
                sh = _about(*j["knee_" + side_], rot=P["knee"] * k + swing[side_]) * th
                ft = _about(*j["ankle_" + side_], rot=P["foot"] * k - 0.4 * swing[side_]
                            + (wiggle if side_ == "near" else -wiggle)) * sh
                legs[side_] = {"thigh": th, "shin": sh, "foot": ft, "fwd": 0.0}
            hip_mid = ((j["hip_near"][0] + j["hip_far"][0]) / 2.0, (j["hip_near"][1] + j["hip_far"][1]) / 2.0)
            lean = P["lean"] * k + (0.3 if P.get("body") else 1.0) * breathe
            torso = _about(*hip_mid, rot=lean) * pelvis
            body = torso
            arm_n = _about(*j["shoulder_near"], rot=P["arm_n"] * k - 0.8 * breathe) * torso
            fore_n = _about(*j["elbow_near"], rot=P["fore_n"] * k) * arm_n
            hand_n = _about(*j["wrist_near"], rot=P["hand_n"] * k) * fore_n
            arm_f = _about(*j["shoulder_far"], rot=14.0 * (1.0 - k) + P["arm_f"] * k) * torso
            fore_f = _about(*j["elbow_far"], rot=P["fore_f"] * k) * arm_f
            hand_f = _about(*j["wrist_far"], rot=P["hand_f"] * k) * fore_f
            head = _about(*j["neck"], rot=0.4 * self.roll.x + (P["head"] + LAP_HEAD * self._down) * k - lean * 0.35
                          + 0.8 * breathe + 0.06 * (swing["near"] - swing["far"])) * torso
            # The tail hangs (edge) or lies along the floor, and its tip curls and flicks slowly
            flick = math.sin(self.t * 1.3)
            t1, t2, t3 = tail(pelvis, P["tail"] * k + 4.0 * flick * k - self.tail.x * 0.4,
                              (-8.0 + 6.0 * flick) * k - self.tail2.x * 0.5, (-14.0 + 12.0 * flick) * k - self.tail3.x * 0.6)
            skirt = _about(455.0, 690.0, rot=P["skirt"] * k + 0.5 * self.skirt.x, sy=1.0 - (1.0 - P["skirt_sy"]) * k) * pelvis
            # Her hair hangs down by its weight, however far the head is bent over
            back_hair_rot = (P["hair"] - P["head"] - LAP_HEAD * self._down - 0.65 * P["lean"]) * k + self.hair.x * 0.45
            ahoge_rot = self.ahoge.x
            ear_n_rot = self.ear_l.x
            ear_f_rot = self.ear_r.x
        elif push:
            # Both arms straight out at the window, palms flat against it
            tremble = 1.5 * math.sin(self.t * 15.0) * strain
            arm_n = _about(*j["shoulder_near"], rot=-84.0 * reach + tremble) * body
            fore_n = _about(*j["elbow_near"], rot=-12.0 * reach) * arm_n
            hand_n = _about(*j["wrist_near"], rot=-35.0 * reach) * fore_n
            arm_f = _about(*j["shoulder_far"], rot=14.0 - 66.0 * reach - tremble) * body
            fore_f = _about(*j["elbow_far"], rot=-12.0 * reach) * arm_f
            hand_f = _about(*j["wrist_far"], rot=-35.0 * reach) * fore_f
            head = _about(*j["neck"], rot=0.4 * self.roll.x - lean * 0.8) * body
            t1, t2, t3 = tail(body, 6.0 * reach - self.tail.x * 0.6,
                              -self.tail2.x * 0.7, -self.tail3.x * 0.8)
            skirt = _about(455.0, 690.0, rot=0.5 * self.skirt.x + 3.0 * reach) * body
            back_hair_rot = self.hair.x * 0.45 + 3.0 * reach
            ahoge_rot = self.ahoge.x
            ear_n_rot = self.ear_l.x - 6.0 * strain
            ear_f_rot = self.ear_r.x - 6.0 * strain
        elif ninja:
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
            t1, t2, t3 = tail(body, 14.0 * move_k - self.tail.x * 0.4,
                              4.0 * move_k - self.tail2.x * 0.5, 3.0 * move_k - self.tail3.x * 0.6)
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
            t1, t2, t3 = tail(body, -self.tail.x * 0.6,
                              -self.tail2.x * 0.7, -self.tail3.x * 0.8)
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

        openness = min(self.lid, 1.0 - self.pat_amt)
        mouth_open = max(0.0, min(1.0, self.mouth))
        expr = "happy" if self.pat_amt > 0.5 else self._shown_expr(self.pose)
        look = EXPRESSIONS.get(expr, {})
        mouth, mouth_size = SIDE_MOUTHS.get(look.get("mouth"), (None, 1.0))
        front_mouth = "mouth_%s" % look.get("mouth") if mouth is None else None      # (a pout is the closed line)
        if front_mouth not in self.gest:
            front_mouth = None
        blush = max(SIDE_BLUSH_BASE, self.pat_amt, self.blush_level, self._touch_blush, look.get("blush", 0.0))
        near_rot, far_rot, brow_dy, brow_k = self._brow_side
        shrink = 1.0
        if self._iris_small_k > 0.003 and "iris_R_small" in self.parts:
            small = self.parts["iris_R_small"]["bounds"]["w"] / self.parts["eye_R_iris"]["bounds"]["w"]
            shrink = 1.0 - (1.0 - small) * self._iris_small_k

        def brow(which):
            """Brow turned and moved for the mood; `which`: near / far."""
            c = self._part_rect("S:brow_" + which).center()
            return _about(c.x(), c.y(), rot=near_rot if which == "near" else far_rot) * _move(0.0, brow_dy) * head
        lidded = openness < 1.0 - 0.5 / LID_LEVELS

        tf = {
            "tail_1": t1, "tail_2": t2, "tail_3": t3,
            "back_hair": _about(*j["back_hair"], rot=back_hair_rot + 0.5 * (self.sweep["L"].x + self.sweep["R"].x)) * head,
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
        # Drawn seated body: follows the hips as she sinks, and breathes with a slight stretch
        bsw = self._sit_body
        b_new, b_old = (bsw.new(), bsw.old()) if sit is not None else (0.0, 1.0)
        body_tf = None
        if b_new > 0.003:
            P = SIT_STYLES["floor"]
            sway = SIT_BODY_LEAN - 0.3 * math.sin(self.t * 1.7)
            root = _move(self.side.get("offsetX", 0.0), fix)
            body_tf = _about(432.0, FEET_Y + 20.0, sy=1.0 - 0.0035 * sway) * root.inverted()[0] \
                * _move(0.0, P["drop"] * (sit - 1.0)) * root
        e_new, e_old = self._ear_shape.new(), self._ear_shape.old()
        e_k = _ease(self._ear_shape.k)
        p_new, p_old = self._puff.new(), self._puff.old()
        sign = -1.0 if self.facing_left else 1.0
        near_eye = _about(*SIDE_NEAR_EYE_PIVOT, sx=SIDE_NEAR_EYE_SX)
        for pid in order:
            t = tf.get(pid, head)
            op = 1.0
            if pid == "ear_far":
                self._draw_jet(painter, "side", body * base)
            elif pid == "blush":
                self._draw_straps(painter, "side", body * base)
            elif pid == "ear_near":
                self._draw_goggles(painter, "side", head * base, body * base, True)
            # (the hat rides with the head; the scarf goes over the collar, i.e. below the next layer)
            self._draw_outfit(painter, pid, 1, head * base, body * base, "blush")
            if pid == "back_hair" and p_new > 0.003:
                pv = self.gest["S:tail_puff"]["pivot"]
                g_ = 0.88 + 0.12 * _ease(self._puff.k)
                self._draw(painter, "G:S:tail_puff", _about(pv[0], pv[1], sx=g_, sy=g_) * t1 * base, p_new)
            if pid == "collar" and body_tf is not None:     # over the face layer, which carries the neck
                self._draw(painter, "G:" + bsw.name, body_tf * base, b_new)
                if bsw.name == "S:body_laptop":
                    if self.operator_mode:
                        if self.operator_state == "running":
                            busy = 1.0
                        elif self.operator_state == "listening":
                            busy = 0.0
                        else:
                            busy = 0.25
                        speed_near, speed_far = 19.5, 22.0
                    else:
                        # Bursts of typing with short pauses to read what she wrote
                        busy = _ease((math.sin(self.t * 0.9) + math.sin(self.t * 0.37 + 1.0) + 0.9) / 0.5)
                        speed_near, speed_far = 14.5, 17.0
                    for hand, ph in (("S:hand_type_far", 1.9), ("S:hand_type_near", 0.0)):
                        pv = self.gest[hand]["pivot"]
                        spd = speed_far if ph else speed_near
                        tap = max(0.0, math.sin(self.t * spd + ph)) * busy
                        self._draw(painter, "G:" + hand, _about(pv[0], pv[1], rot=-6.0 * tap) * body_tf * base, b_new)
            if pid in ("tail_2", "tail_3"):
                op = p_old
            elif pid in SIT_BODY_HIDES:
                op = b_old
            elif pid in ("ear_near", "ear_far") and self._ear_shape.name is not None:
                out = -1.0 if pid == "ear_near" else 1.0       # they fold outward, away from the crown
                gid = "S:ear_flat_near" if pid == "ear_near" else "S:ear_flat_far"
                pv = self.gest[gid]["pivot"]
                spring = self.ear_l.x if pid == "ear_near" else self.ear_r.x
                self._draw(painter, "G:" + gid, _about(pv[0], pv[1], rot=-out * 30.0 * (1.0 - e_k)
                                                      + max(-4.0, min(4.0, 0.25 * spring))) * head * base, e_new)
                t = _about(*j[pid], rot=out * 30.0 * e_k) * t
                op = e_old
            if pid.startswith("eye_near_"):
                t = near_eye * t
            if pid in ("eye_near_sclera", "eye_far_sclera"):
                # Eye white with the iris clipped inside it, following the gaze
                side_ = "S:" + pid[4:-7]
                fx, fy = SIDE_GAZE[pid[4:-7]]
                img = self._eye_image(side_, self.gx * sign * fx, self.gy * fy, scale=shrink, reach=1.0 + LAP_EYES * self._down)
                if lidded:
                    self._draw_lidded_eye(painter, side_, t * base, img, openness)
                    continue
                painter.setTransform(t * base)
                painter.drawImage(self._eye_rect(side_), img, QRectF(img.rect()))
                continue
            if pid in ("eye_near_iris", "eye_far_iris"):
                continue                          # drawn inside the eye white above
            if pid == "hair_clip_star" and self.facing_left:
                if "hair_clip_star" in self._pix:
                    cx, cy, k_, sq = SIDE_NEAR_CLIP
                    pv = self.parts["hair_clip_star"]["pivot"]
                    # pre-flipped, so after the mirror it reads like the front view's clip
                    local = _about(pv[0], pv[1], sx=-k_ * sq, sy=k_) * _move(cx - pv[0], cy - pv[1])
                    self._draw(painter, "hair_clip_star", local * t * base)
                continue
            if pid in ("eye_near_lashes", "eye_far_lashes"):
                if lidded:
                    continue                      # drawn with the lid above
            elif pid in ("eye_near_closed", "eye_far_closed", "eye_near_half", "eye_far_half"):
                continue                          # the closed line is part of the lid frames
            elif pid == "blush":
                if blush <= 0.01:
                    continue
                op = 0.9 * blush
                cheek = max(self._cheeks_k.values())
                if cheek > 0.0 and "cheeks_puffed" in self.gest:        # the near one (left half of the drawing)
                    x, y, x0, y0 = SIDE_CHEEK
                    self._draw(painter, "G:cheeks_puffed", _move(x - x0, y - y0) * t * base, cheek, half=0)
            elif pid in ("brow_near", "brow_far"):
                t = brow(pid[5:])
            elif pid == "mouth_closed":
                if mouth_open <= 0.04 and front_mouth:
                    mc = self.rig["mouthCenter"]
                    x, y, sx, sy = SIDE_MOUTH_AT
                    self._draw(painter, "G:" + front_mouth, _about(mc[0], mc[1], sx=sx, sy=sy) * _move(x - mc[0], y - mc[1]) * t * base)
                if expr == "cry":
                    self._draw_tears(painter, t * base, SIDE_TEARS)
                if mouth_open > 0.04 or mouth or front_mouth:
                    continue
            elif pid == "mouth_o":
                if mouth != pid or mouth_open > 0.04:
                    continue
                c = self._part_rect("S:" + pid).center()
                t = _about(c.x(), c.y(), sx=mouth_size, sy=mouth_size) * t
            elif pid == "mouth_a":
                if mouth_open <= 0.04:
                    continue
                t = _about(575.0, 460.0, sx=0.85 + 0.15 * mouth_open, sy=0.45 + 0.55 * mouth_open) * head
                op = min(1.0, mouth_open * 3.0)
            elif pid == "mouth_happy":
                if mouth != pid or mouth_open > 0.04:
                    continue
            self._draw(painter, "S:" + pid, t * base, op)
            if pid == "arm_near_upper" and op > 0.01:
                # Hanging, her upper arm runs into the body without a line; swung away it needs one
                swung = math.degrees(math.atan2(t.m12(), t.m11()) - math.atan2(body.m12(), body.m11()))
                k = op * _ease((abs(swung) - 22.0) / 20.0)
                if k > 0.01:
                    path = QPainterPath(QPointF(437.0, 603.0))
                    path.quadTo(QPointF(442.0, 588.0), QPointF(440.5, 574.0))
                    if swung < 0.0:             # forward: this edge is the top of her arm, up to the shoulder
                        path.quadTo(QPointF(438.0, 553.0), QPointF(421.0, 544.5))
                    painter.setTransform(t * base)
                    painter.setOpacity(k)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.setPen(QPen(QColor(122, 28, 45), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    painter.drawPath(path)
                    painter.setOpacity(1.0)
                # The lock in front of her ear falls over the shoulder: it is part of the bangs, below the arm
                painter.save()
                painter.setTransform(tf["bangs_front"] * base)
                painter.setClipRect(SIDE_LOCK, Qt.ClipOperation.IntersectClip)
                self._draw(painter, "S:bangs_front", tf["bangs_front"] * base, op)
                painter.restore()
            if pid == "bangs_front":
                # As from the front: moved brows show faintly through the hair, and a drop runs down it
                if brow_k > 0.01 and self._goggles < 0.5:
                    for which in ("near", "far"):
                        self._draw(painter, "S:brow_" + which, brow(which) * base, 0.7 * brow_k)
                if look.get("sweat") and "sweat" in self.parts:
                    b = self.parts["sweat"]["bounds"]
                    drip = 4.0 * ((self.t * 0.8) % 1.0)
                    self._draw(painter, "sweat", _move(SIDE_SWEAT[0] - b["x"], SIDE_SWEAT[1] - b["y"] + drip) * head * base)
        self._place_signs(painter, head * base, "side")
        painter.restore()

    def paint(self, painter: QPainter, base: QTransform):
        """Draw the character. `base` maps rig canvas px to painter device coords."""
        if not self._pix:
            return
        self._frame += 1
        self._drawn, self._drawn_base = [], base
        u = self._turn_u
        if u >= 1.0:
            self._paint_view(painter, base, self._view)
            return
        # Mid-turn: the old view squeezes away and fades out, the new one grows in
        old = "front" if self._view == "side" else "side"
        e = _ease(u)
        dip = 1.0 - TURN_DIP * math.sin(math.pi * u)
        cx = 432.0 + (self.side.get("offsetX", 0.0) * 0.5 if self.side else 0.0)
        fade = _ease((u - 0.35) / 0.3)
        # Only the view on top is ever see-through, so where both overlap she stays solid
        # (two half-faded layers would let the background show through mid-turn).
        layers = [(old, 1.0 - TURN_SQUEEZE * e), (self._view, 1.0 - TURN_SQUEEZE * (1.0 - e))]
        if fade < 0.5:
            order = [(layers[0], 1.0), (layers[1], 2.0 * fade)]
        else:
            order = [(layers[1], 1.0), (layers[0], 2.0 * (1.0 - fade))]
        self._signs = {} if self.pose["fx"] else None
        for (v, sx), op in order:
            if op <= 0.003:
                continue
            tf = _about(cx, FEET_Y, sx=sx, sy=dip) * base
            if op >= 0.997:
                self._paint_view(painter, tf, v)
            else:
                self._paint_layer(painter, tf, v, op)
        if self._signs:
            # The signs by her head do not fade with the views: they move over from one place to the other
            a, b = (self._signs.get(v) or [] for v in (old, self._view))
            if a and b:
                a = [(n, p + (q - p) * fade, k + (k2 - k) * fade, al) for (n, p, k, al), (_n, q, k2, _al) in zip(a, b)]
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            self._draw_signs(painter, a or b)
            painter.restore()
        self._signs = None

    def _paint_view(self, painter: QPainter, base: QTransform, view: str):
        if view == "side":
            # Turning away from the side view: she has already stopped, so draw her standing
            self._side_still = not (self.pose["side"] or self._side_settle_t > 0.0)
            try:
                self._paint_side(painter, base)
            finally:
                self._side_still = False
        else:
            self._paint_front(painter, base)

    def _paint_layer(self, painter: QPainter, base: QTransform, view: str, opacity: float):
        """Draw a view through an offscreen layer so it fades as one picture, not part by part."""
        dev = painter.device()
        dpr = dev.devicePixelRatioF() or 1.0
        img = QImage(max(1, int(dev.width() * dpr + 0.5)), max(1, int(dev.height() * dpr + 0.5)),
                     QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(Qt.GlobalColor.transparent)
        lp = QPainter(img)
        lp.setClipRect(QRectF(0, 0, dev.width(), dev.height()))
        self._paint_view(lp, base, view)
        lp.end()
        painter.save()
        painter.resetTransform()
        painter.setOpacity(opacity)
        painter.drawImage(QPointF(0, 0), img)
        painter.restore()

    def _paint_front(self, painter: QPainter, base: QTransform):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        sign = -1.0 if self.facing_left else 1.0  # the image is mirrored by `base` when facing left
        gx_c = self.gx * sign                     # gaze in canvas space
        reach = 0.55 + (FACE_TURN - 0.55) * self._face_k
        hx_c = max(-reach, min(reach, self.hx * sign))
        breath = self.breath

        pose = self.pose
        sq = pose["squash"]
        body_t = _about(432, pose["lean_at"], rot=0.5 * self.sway + pose["lean"],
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
        openness = self.lid
        parts = self.parts
        chain = {}  # v2 joint chains: id -> canvas transform (before `base`)

        def piv(pid):
            return parts[pid]["pivot"]

        def hem(pid):
            """What hangs on the skirt goes where the skirt goes in a jump."""
            (x, y), (sx_, sy_) = piv(pid), piv("skirt_front")
            return _move((x - sx_) * 0.05 * air, (sy_ - y) * 0.025 * air)

        def arm_chain(side):
            s = 1.0 if side == "L" else -1.0
            ph = 0.0 if s > 0 else 1.7
            up, lo, hd = "arm_%s_upper" % side, "arm_%s_lower" % side, "hand_%s_open" % side
            raise_, elbow, wrist = pose["arm"][side]
            g = GESTURES.get(self._gesture.name)
            if g and (side in g or "both" in g):     # swings out toward the drawn arm before the swap
                e = _ease(self._gesture.k)
                raise_ += (g["swing"] - raise_) * e
                elbow, wrist = elbow * (1.0 - e), wrist * (1.0 - e)
            ru = s * (-1.2 * breath + 0.8 * math.sin(self.t * 1.05 + ph) - raise_)
            rl = s * (0.9 * math.sin(self.t * 1.05 + ph + 0.7) - 0.6 * breath - elbow)
            rh = s * (1.6 * math.sin(self.t * 1.05 + ph + 1.3) - wrist)
            u = _about(*piv(up), rot=ru) * _move(0, -2.0 * breath) * body_t
            l = _about(*piv(lo), rot=rl) * u
            chain[up], chain[lo], chain[hd] = u, l, _about(*piv(hd), rot=rh) * l

        air, air_hair, air_tail = self.air.at(), self.air_hair.at(), self.air_tail.at()
        if "tail_1" in parts:
            r1, r2, r3 = self.tail.x * 0.6 - 5.0 * air_hair, self.tail2.x * 0.7 - 5.0 * air_tail, self.tail3.x * 0.8 - 7.0 * air_tail
            if self._touched:
                r1, r2, r3 = self._touched_tail("front", (r1, r2, r3))
            if self._tail_out > 0.0:                # from behind the edge, on her other side, and wagging
                k, wag = _ease(self._tail_out), 11.0 * math.sin(self.t * 9.0) * self._tail_out
                r1, r2, r3 = -r1 + TAIL_IN * (1.0 - k) + wag, -r2 + 0.9 * wag, -r3 + 1.1 * wag
                t1 = _about(*piv("tail_1"), rot=r1) * MIRROR_X * body_t
            else:
                t1 = _about(*piv("tail_1"), rot=r1) * body_t
            t2 = _about(*piv("tail_2"), rot=r2) * t1 if "tail_2" in parts else t1
            t3 = _about(*piv("tail_3"), rot=r3) * t2 if "tail_3" in parts else t2
            chain.update({"tail_1": t1, "tail_2": t2, "tail_3": t3})
        for side in ("L", "R"):
            if "arm_%s_upper" % side in parts:
                arm_chain(side)

        # v2 expression state
        expr = self._face_look if self._face_look is not None else EXPRESSIONS.get("happy" if happy > 0.5 else (pose["expr"] or self.expression or self.mood), {})
        eye_ov = expr.get("eye")
        if eye_ov and "eye_R_" + eye_ov not in parts:
            eye_ov = None
        # Whole-eye override fading in or out (not the happy arcs, which replace the eye outright)
        ov_name = eye_ov if eye_ov and eye_ov != "happy" else self._eye_ov_last
        ov_k = self._eye_ov_k if ov_name and eye_ov != "happy" and "eye_R_" + ov_name in parts else 0.0
        if ov_k < 0.004:
            ov_k = 0.0
        talking = mouth_open > 0.04
        mouth_ov = None if talking else expr.get("mouth")
        gest_mouth = "mouth_%s" % mouth_ov if "mouth_%s" % mouth_ov in self.gest else None
        if mouth_ov and "mouth_" + mouth_ov not in parts and not gest_mouth:
            mouth_ov = None
        v2_mouth = "mouth_a" in parts
        # Face capture: the user's mouth gives the size, the drawing only the outline, so that small movements show
        # and changing from one drawing to the next makes no jump. It opens out of the closed line.
        by_face = self._face_mouth if v2_mouth else None
        mouth_k = min(1.0, max(0.0, mouth_open - 0.02) * 16.0) if by_face else min(1.0, mouth_open * 3.0)

        def face_mouth(b=None):
            wide, aside = by_face[0], by_face[1] * (-1.0 if self.facing_left else 1.0)     # (she is drawn mirrored then)
            mc = self.rig["mouthCenter"]
            if b is None:
                return _about(mc[0], mc[1], sx=1.0 + 0.25 * wide) * _move(6.0 * aside, 0.0)
            w = (52.0 + (24.0 if wide > 0 else 27.0) * wide) * (0.8 + 0.25 * mouth_open)
            return _about(mc[0], mc[1], sx=max(0.6, min(1.35, w / b["w"])),
                          sy=max(0.16, min(1.35, 56.0 * mouth_open / b["h"]))) * _move(6.0 * aside, 0.0)
        # Smile: the lids shut first, then the closed line turns into the upward arc
        has_arc = "eye_R_happy" in parts
        arc = _ease((self._arc_k - 0.6) / 0.4) if has_arc else 0.0
        open_of = {s_: openness * self.eye_open[s_] for s_ in "LR"}
        lidded = {s_: open_of[s_] < 1.0 - 0.5 / LID_LEVELS for s_ in "LR"}

        brows = self._face_brows if "brow_L_up" in parts else None

        def face_brow(side):
            """(drawing, transform, opacity) of a brow the user's face moves."""
            shape, k = brows[side]
            dy = {"up": 8.0 - 30.0 * k, "worry": 6.0 - 14.0 * k, "angry": -6.0 + 14.0 * k}[shape]
            return "brow_%s_%s" % (side, shape), head_layer("brow", _move(0, dy)), min(1.0, max(0.0, k - 0.06) * 5.0)

        def overlay(pid):
            if pid == "blush":
                level = max(happy, self.blush_level, self._touch_blush, expr.get("blush", 0.0))
                if level > 0.01:
                    self._draw(painter, pid, head_layer("face_base"), 0.9 * level)
                if "cheeks_puffed" in self.gest:
                    for i, s_ in enumerate("RL"):               # one drawing with nothing in the middle: half each
                        self._draw(painter, "G:cheeks_puffed", head_layer("face_base"), self._cheeks_k[s_], half=i)
            elif pid == "sweat":
                if expr.get("sweat"):
                    drip = 4.0 * ((self.t * 0.8) % 1.0)
                    self._draw(painter, pid, head_layer("brow", _move(0, drip)))
            elif pid.startswith("eye_") and pid.endswith("_happy"):
                if arc >= 1.0:
                    self._draw(painter, pid, head_layer("eye"))
                elif arc > 0.0:
                    self._draw_smile_lid(painter, pid[4], head_layer("eye"), arc)
            elif pid.startswith("eye_") and ov_k > 0.0 and pid.endswith("_" + ov_name):
                self._draw(painter, pid, head_layer("eye"), ov_k)
            elif pid.startswith("brow_") and brows:
                drawn, tf, k = face_brow(pid[5])
                if drawn == pid:
                    self._draw(painter, pid, tf, k)
            elif pid.startswith("brow_"):
                if expr.get("brow") and pid.endswith("_" + expr["brow"]):
                    self._draw(painter, pid, head_layer("brow"))
            elif pid.startswith("mouth_"):
                shape = pid[6:]
                if talking and shape == self.viseme:
                    top = parts[pid]["bounds"]["y"]
                    mc = self.rig["mouthCenter"]
                    sq = (face_mouth(parts[pid]["bounds"]) if by_face
                          else _about(mc[0], top, sx=0.85 + 0.15 * mouth_open, sy=0.45 + 0.55 * mouth_open))
                    self._draw(painter, pid, head_layer("mouth", sq), mouth_k)
                elif not talking and shape == mouth_ov:
                    self._draw(painter, pid, head_layer("mouth"))
            # iris_*_small is drawn inside the eye buffer

        gsw = self._gesture
        slot = GESTURES[gsw.name]["slot"] if gsw.name is not None else None
        head_t = lean * _about(nx, ny, rot=self.roll.x * sign) * body_t
        arm_op = {"L": 1.0, "R": 1.0}
        if gsw.name is not None:
            g = GESTURES[gsw.name]
            arm_op = {s_: gsw.old() if (s_ in g or "both" in g) else 1.0 for s_ in ("L", "R")}
        ear_old, ear_k = self._ear_shape.old(), _ease(self._ear_shape.k)
        lid_img = {}                              # eye images waiting for their lid
        puff_new, puff_old = self._puff.new(), self._puff.old()

        hat_tf = head_layer("hair_bangs", _about(*piv("bangs_front"), rot=self.bangs.x)) if "bangs_front" in parts else head
        if self._hat.name == "nightcap":
            hat_tf = head_layer("head_fin_L")
        squeeze = expr.get("eye") == "squeeze" and "eye_R_squeeze" in self.gest
        # Drawn eyes: only while her own lids are up at the height they were drawn at
        drawn = self._eye_drawn
        if drawn and (squeeze or arc > 0.0 or ov_k > 0.0 or openness < 0.9 * DRAWN_EYES[drawn]):
            drawn = None
        if squeeze:
            drawn = "squeeze"
        for pid in self.order:
            if pid in self.overlays:
                overlay(pid)
                continue
            if pid == "skirt_back":
                self._draw_jet(painter, "front", body)
            elif pid == "face_base":
                self._draw_straps(painter, "front", body)
            elif pid == "hair_side_R":
                self._draw_goggles(painter, "front", head_layer("eye"), body, True)
            self._draw_outfit(painter, pid, 0, hat_tf, body, "face_base")
            if pid == "back_hair_center" and puff_new > 0.003:
                pv = self.gest["tail_puff"]["pivot"]
                g_ = 0.88 + 0.12 * _ease(self._puff.k)
                self._draw(painter, "G:tail_puff", _about(pv[0], pv[1], sx=g_, sy=g_) * chain["tail_1"] * base, puff_new)
            elif pid == "face_base":
                # Layers between the buns and the face: folded ears and arms held up beside the head
                if self._ear_shape.name is not None:
                    for s_, side in ((1.0, "L"), (-1.0, "R")):
                        gid = "ear_%s_%s" % (self._ear_shape.name, side)
                        pv = self.gest[gid]["pivot"]
                        spring = self.ear_l if side == "L" else self.ear_r
                        rot = -s_ * 28.0 * (1.0 - ear_k) + max(-4.0, min(4.0, 0.25 * spring.x))
                        self._draw(painter, "G:" + gid, head_layer("head_fin_" + side, _about(pv[0], pv[1], rot=rot)),
                                   self._ear_shape.new())
                if slot == "mid":
                    self._draw_gesture(painter, base, body_t, head_t)
            if pid in chain:
                op = 1.0
                if pid.startswith(("arm_", "hand_")):
                    op = arm_op[pid.split("_")[1]]
                elif pid in ("tail_2", "tail_3"):
                    op = puff_old
                self._draw(painter, pid, chain[pid] * base, op)
            elif pid == "torso" and "shoulder_L" in self.gest and "arm_L_upper" in chain:
                # The torso's shoulders are round and closed: her upper arms run on from them into the sleeves
                self._draw_torso(painter, body)
                for side in ("L", "R"):
                    tf = chain["arm_%s_upper" % side] * base
                    self._draw_shoulder(painter, side, tf, body, arm_op[side])
            elif pid in ("back_hair_center", "back_hair_L", "back_hair_R"):
                raw_rot = self.hair.x + (
                    self.hair_l.x if pid == "back_hair_L" else
                    self.hair_r.x if pid == "back_hair_R" else 0.0
                )
                rot = max(-3.2, min(3.2, 0.45 * raw_rot))
                wind = 0.0
                if pose["fly"] > 0.01:           # streams down when she climbs, spreads when she sinks
                    wind = pose["fly"] * self._fv[1]
                    out = {"L": -1.0, "R": 1.0}.get(pid[-1], 0.0)
                    rot += pose["fly"] * (out * (1.0 - 4.0 * self._fv[1]) + 2.5 * self._fv[0]
                                          + 0.9 * math.sin(self.t * 8.0 + 2.0 * out))
                rot += {"L": -3.0, "R": 3.0}.get(pid[-1], 0.0) * air_hair + (self.sweep[pid[-1]].x if pid[-1] in "LR" else 0.0)
                extra = _about(*piv(pid), rot=rot, sy=1.0 + 0.035 * wind - 0.03 * air_hair)
                self._draw(painter, pid, head_layer("back_hair", extra))
            elif pid in ("leg_L", "leg_R"):
                ang = self.leg_l_angle if pid == "leg_L" else self.leg_r_angle
                lift = pose["lift"][0 if pid == "leg_L" else 1] - pose["plant"] * pose["hop"]
                self._draw(painter, pid, _move(0, -lift) * _about(*piv(pid), rot=ang) * body)
            elif pid in ("skirt_front", "skirt_back"):
                k = 1.0 if pid == "skirt_front" else 0.8
                self._draw(painter, pid, _about(*piv(pid), rot=self.skirt.x * k,
                                                sx=(1.0 + 0.006 * breath) * (1.0 + 0.05 * air), sy=1.0 - 0.025 * air) * body)
            elif pid in ("hair_side_L", "hair_side_R"):
                spring = self.hair_l if pid == "hair_side_L" else self.hair_r
                self._draw(painter, pid, head_layer("hair_side", _about(*piv(pid), rot=0.8 * spring.x + (-4.0 if pid == "hair_side_L" else 4.0) * air_hair + 0.8 * self.sweep[pid[-1]].x,
                                                                              sy=1.0 - 0.025 * air_hair)))
            elif pid in ("hair_bun_L", "hair_bun_R"):
                self._draw(painter, pid, head_layer("bun"))
            elif pid == "hair_clip_star":
                # The star clip sits on her left (the gold-eye side, viewer's right). Mirrored to face
                # left, flip it back across the centre line so it stays there.
                self._draw(painter, pid, head_layer("bun", MIRROR_X if self.facing_left else None))
            elif pid == "ahoge":
                self._draw(painter, pid, head_layer("ahoge", _about(*piv(pid), rot=self.ahoge.x, sy=1.0 + 0.14 * air)))
            elif pid == "bangs_front":
                self._draw(painter, pid, head_layer("hair_bangs", _about(*piv(pid), rot=self.bangs.x)))
            elif pid in ("charm_skirt_L", "charm_skirt_R"):
                self._draw(painter, pid, _about(*piv(pid), rot=self.skirt.x * 3.0) * hem(pid) * body)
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
                fold = (1.0 if pid == "head_fin_L" else -1.0) * 28.0 * ear_k if self._ear_shape.name is not None else 0.0
                self._draw(painter, pid, head_layer(pid, _about(px, base_y - 12, rot=spring.x + fold)), ear_old)
            elif pid == "face_base":
                self._draw(painter, pid, head_layer("face_base"))
            elif pid.endswith("_sclera"):
                side = pid[4]
                if arc <= 0.0 and not drawn:
                    # Surprise shrinks the iris to the small iris's size, eased (no sudden swap)
                    shrink = 1.0
                    small = "iris_%s_small" % side
                    if self._iris_small_k > 0.003 and small in parts:
                        shrink = 1.0 - (1.0 - parts[small]["bounds"]["w"] / parts["eye_%s_iris" % side]["bounds"]["w"]) * self._iris_small_k
                    lid_img[side] = img = self._eye_image(side, gx_c, self.gy, None, shrink)
                    if not lidded[side]:
                        painter.setTransform(head_layer("eye"))
                        painter.drawImage(self._eye_rect(side), img, QRectF(img.rect()))
            elif "_iris" in pid or "_highlight" in pid:
                continue  # drawn inside the eye buffer
            elif pid.endswith("_lashes_upper"):
                if drawn:
                    self._draw(painter, "G:eye_%s_%s" % (pid[4], drawn), head_layer("eye"))
                elif arc <= 0.0:
                    if lidded[pid[4]]:            # eye and lashes together, the lid over the iris
                        self._draw_lidded_eye(painter, pid[4], head_layer("eye"), lid_img[pid[4]], open_of[pid[4]])
                    else:
                        self._draw(painter, pid, head_layer("eye"))
            elif pid.endswith("_closed") and pid.startswith("eye"):
                continue                          # part of the lid frames
            elif pid.startswith("brow"):
                if not expr.get("brow"):
                    lift = -3.0 * happy
                    self._draw(painter, pid, head_layer("brow", _move(0, lift)), 1.0 - face_brow(pid[5])[2] if brows else 1.0)
            elif pid == "mouth_closed":
                if gest_mouth:
                    self._draw(painter, "G:" + gest_mouth, head_layer("mouth", face_mouth() if by_face else None))
                if (pose["expr"] or self.expression or self.mood) == "cry" and happy <= 0.5:
                    self._draw_tears(painter, head_layer("eye"))
                if not mouth_ov:
                    self._draw(painter, pid, head_layer("mouth", face_mouth() if by_face else None), 1.0 - mouth_k)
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
        if brows and "bangs_front" in parts:
            for side in ("R", "L"):
                pid, tf, k = face_brow(side)
                self._draw(painter, pid, tf, 0.9 * k)
        elif expr.get("brow") and "bangs_front" in parts:
            for side in ("R", "L"):
                pid = "brow_%s_%s" % (side, expr["brow"])
                if pid in parts:
                    self._draw(painter, pid, head_layer("brow"), 0.7)
        self._draw_goggles(painter, "front", head_layer("eye"), body, False)
        if slot == "top":
            self._draw_gesture(painter, base, body_t, head_t)
        elif gsw.name == "cheer" and gsw.new() > 0.0 and "cheer_L" in self.gest:
            painter.save()                        # her arm is behind the hair, but the raised hand is before the star clip
            painter.setTransform(self._cheer_hand)
            painter.setClipRect(CHEER_HAND, Qt.ClipOperation.IntersectClip)
            self._draw(painter, "G:cheer_L", self._cheer_hand, gsw.new())
            painter.restore()
        self._draw_smoke(painter, base)
        self._place_signs(painter, head, "front")
        painter.restore()
