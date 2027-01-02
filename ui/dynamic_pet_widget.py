import os
import sys
from typing import Optional
import time
import math
import random
import json
import gc
import ctypes
from concurrent.futures import ThreadPoolExecutor
from PyQt6.QtWidgets import QWidget, QMenu, QApplication
from PyQt6.QtCore import Qt, QTimer, QRect, QRectF, QPoint, QPointF, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QFont, QCursor, QPixmap, QTransform, QAction

from app_paths import ASSETS_DIR
from brain.emotions import known
from config_manager import ConfigManager
from lang import later, room, styled, tr
from ui import pet_menu
from ui.bubble_place import PlacesBubble
from ui.click_through import Beside
from ui.dynamic_bubble_widget import DynamicSpeechBubble
from ui.face_capture import FaceCapture
from ui.hidpi import FramePack, read_sheet
from ui.interaction_dialog import InteractionDialog
from ui.mic_overlay import draw_listening_mic
from ui.settings_kit import TitleBar
from ui.touch import Touch, by_height
from ui.window_side import WindowSideMixin
from ui.pet_gravity import GravityMixin, JET_KEYS
from ui.pet_travel import TravelMixin
from ui.screens import nearest, now, of, saved_screen, spot, window_box, windows_here

DYNAMIC_ACTIONS_DIR = os.path.join(ASSETS_DIR, "dynamic_actions")
_reader = ThreadPoolExecutor(2, "frames")        # reads the frame packs, most of a second each

ACTION_DEFS = {
    "idle": {"file": "待机呼吸休闲", "loop": True, "title": "待机呼吸"},
    "thinking": {"file": "工作状态-思考冒泡", "loop": True, "title": "思考冒泡"},
    "happy": {"file": "点击回应-开心跃动", "loop": False, "title": "开心跃动"},
    "dangling": {"file": "被鼠标拖拽悬空反馈", "loop": True, "title": "悬空挣扎"},
    "coding": {"file": "写代码", "loop": True, "title": "写代码"},
    "shocked": {"file": "被吓一跳", "loop": False, "title": "被吓一跳"},
    "walk": {"file": "漫步走路", "loop": True, "title": "轻快快走"},
    "walk_slow": {"file": "漫步慢走", "loop": True, "title": "悠闲慢走"},
    "ninja_run": {"file": "漫步走路", "loop": True, "title": "忍者疾跑"},
    "jetpack_start": {"file": "喷气背包-起飞准备", "loop": False, "title": "喷气起飞"},
    "jetpack_fly": {"file": "喷气背包-飞行循环", "loop": True, "title": "喷气飞行"},
    "jetpack_end": {"file": "喷气背包-降落收起", "loop": False, "title": "喷气降落"},
    "peek_enter": {"file": "躲墙角进入", "loop": False, "title": "躲墙角进入"},
    "peek": {"file": "躲墙角偷窥", "loop": True, "title": "躲墙角偷窥"},
    "peek_exit": {"file": "躲墙角出来", "loop": False, "title": "躲墙角出来"},
    "sleep_enter": {"file": "睡眠进入", "loop": False, "title": "准备睡觉"},
    "sleep_loop": {"file": "睡眠循环", "loop": True, "title": "安稳睡觉"},
    "sleep_wake": {"file": "睡眠醒来", "loop": False, "title": "睡醒起身"},
    "push_start": {"file": "推窗口开始", "loop": False, "title": "准备推窗口"},
    "push_loop": {"file": "推窗口循环", "loop": True, "title": "用力推窗口"},
    "push_end": {"file": "推窗口结束", "loop": False, "title": "推完收手"},
    # Sitting on a window edge: drawn by the real-time rig only; the idle pack just gives the frame size
    "sit_enter": {"file": "待机呼吸休闲", "loop": False, "title": "坐下"},
    "sit_loop": {"file": "待机呼吸休闲", "loop": True, "title": "抱腿坐着"},
    "sit_exit": {"file": "待机呼吸休闲", "loop": False, "title": "站起来"},
    # Gestures with drawn arms: real-time rig only as well
    "wave": {"file": "待机呼吸休闲", "loop": False, "title": later("挥挥手")},
    "hips": {"file": "待机呼吸休闲", "loop": False, "title": later("得意叉腰")},
    "heart": {"file": "待机呼吸休闲", "loop": False, "title": later("比心")},
    "shy": {"file": "待机呼吸休闲", "loop": False, "title": later("害羞捂脸")},
    "point": {"file": "待机呼吸休闲", "loop": False, "title": later("指给你看")},
    "rps": {"file": "待机呼吸休闲", "loop": False, "title": later("石头剪刀布")},
    "poke": {"file": "待机呼吸休闲", "loop": False, "title": later("戳戳你")},
    "hide": {"file": "待机呼吸休闲", "loop": False, "title": later("捂眼偷看")},
    "rub_eye": {"file": "待机呼吸休闲", "loop": False, "title": later("揉眼睛")},
    "sneeze": {"file": "待机呼吸休闲", "loop": False, "title": later("打喷嚏")},
    "cry": {"file": "待机呼吸休闲", "loop": False, "title": later("哭哭")},
    "sign": {"file": "待机呼吸休闲", "loop": False, "title": later("举牌子")},
    "flag": {"file": "待机呼吸休闲", "loop": False, "title": later("挥小旗")},
    "game": {"file": "待机呼吸休闲", "loop": False, "title": later("打游戏")},
    "read": {"file": "待机呼吸休闲", "loop": False, "title": later("看书")},
    "inspect": {"file": "待机呼吸休闲", "loop": False, "title": later("放大镜")},
    "popcorn": {"file": "待机呼吸休闲", "loop": False, "title": later("吃爆米花")},
    "fish": {"file": "待机呼吸休闲", "loop": False, "title": later("吃小鱼干")},
    "tea": {"file": "待机呼吸休闲", "loop": False, "title": later("喝热可可")},
}

# 立绘风格（config: dynamic_idle_style）。原版文件始终保留，切回 classic 即恢复。
# live2d_rt 实时绘制分件模型（ui/live2d_rig.py），预渲染的 _live2d 包只用来定尺寸并在加载失败时兜底。
IDLE_STYLE_FILES = {
    "classic": "待机呼吸休闲",
    "live2d_rt": "待机呼吸休闲_live2d",
}

# Real-time rig placement: rig canvas px -> logical frame px, matching the pre-rendered packs
# (see tools/live2d_idle/build_sheets.py: centre x 320, feet y 323, character height 301).
RIG_CENTER_X, RIG_TOP_Y, RIG_FEET_Y = 432.0, 34.0, 1120.0
RIG_TO_LOGICAL = 301.0 / (RIG_FEET_Y - RIG_TOP_Y)
RIG_HEAD_BOTTOM_Y = 560.0  # clicks above this canvas y count as a head pat
# Actions the real-time rig plays instead of decoding their frame packs (config: live2d_rt_actions)
SLEEP_KEYS = ("sleep_enter", "sleep_loop", "sleep_wake")
SIT_KEYS = ("sit_enter", "sit_loop", "sit_exit")
PROP_KEYS = ("sign", "flag", "game", "read", "inspect", "popcorn", "fish", "tea")      # holding something
GESTURE_KEYS = ("wave", "hips", "heart", "shy", "point", "rps", "poke", "hide", "rub_eye", "sneeze", "cry") + PROP_KEYS
# Face she keeps while saying a line with each emotion of brain.emotions (live2d_rig.EXPRESSIONS)
MOOD_FACES = {"happy": "glad", "confident": "smug", "curious": "curious", "shocked": "surprised",
              "helpless": "helpless", "shy": "shy", "angry": "puffed", "excited": "star", "touched": "teary",
              "smirk": "smirk", "disgusted": "disgust", "sad": "sad",
              "love": "heart", "idea": "idea", "sleepy": "sleepy",
              "guilty": "guilty", "hungry": "drool", "dizzy": "dizzy"}
# What she can wear on her head (HagemiRig.headwear); the scarf goes with any of them
HEADWEAR_TITLES = {"": "不戴", "headphones": "猫耳耳机", "nightcap": "星星睡帽", "hat_birthday": "生日帽", "hat_santa": "圣诞帽"}
# Ways to sit on the floor (HagemiRig.sit_style) and how often she picks each by herself
FLOOR_SITS = {"floor": 0.4, "floor_laptop": 0.35, "floor_hug": 0.25}
JET_SPEED = 3.4              # px per tick she flies at
WALK_SPEED = {"ninja_run": 4.6, "walk": 1.5, "walk_slow": 0.55}     # px per tick
WALK_START, WALK_STOP = 22, 18          # ticks from standing to full speed, and back
HAND_SEC = 0.06              # the speed of the mouse is that over this time
SWING, SWING_AT = 18.0, 900.0           # degrees she trails at most, dragged at about this speed (px/s)
FADE_SEC = 0.25              # from the live drawing to a frame pack (curled-up sleep, coding) and back
SLIDE_SEC, SLIDE_SPEED = 0.3, 700.0     # a step of her picture is spread over this long, a wide one over longer (px/s)
# How far beside the middle of the frame the frame packs show her body: first, held and last pose of peeking
PACK_PEEK_X = {"peek_enter": 200.0, "peek": 250.0, "peek_exit": 212.0}
RIG_ACTIONS = {"happy", "shocked", "thinking", "dangling", "peek_enter", "peek", "peek_exit",
               "walk", "walk_slow", "ninja_run", "sleep_enter", "sleep_loop", "sleep_wake",
               "push_start", "push_loop", "push_end", "sit_enter", "sit_loop", "sit_exit",
               *JET_KEYS, *GESTURE_KEYS}


def resolve_idle_style(raw) -> str:
    style = str(raw or "live2d_rt").strip().lower()
    if style == "live2d":           # the pre-rendered idle was a choice of its own until 1.8.1
        return "live2d_rt"
    return style if style in IDLE_STYLE_FILES else "classic"

class FloatingParticle:
    def __init__(self, x, y):
        self.x = x + random.uniform(-18, 18)
        self.y = y + random.uniform(-8, 8)
        self.vx = random.uniform(-1.0, 1.0)
        self.vy = random.uniform(-3.2, -1.6)
        self.alpha = 255.0
        self.size = random.uniform(15, 23)
        self.char = random.choice(["♥", "✨", "🌸", "⭐", "✦"])
        self.color = random.choice([
            QColor(255, 105, 180),
            QColor(255, 182, 193),
            QColor(255, 215, 0),
            QColor(186, 85, 211),
            QColor(147, 112, 219)
        ])

    def update(self):
        self.x += self.vx
        self.y += self.vy
        self.alpha -= 5.5
        return self.alpha > 0

    _drawn = {}         # (character, colour, size, screen scale) -> picture; writing an emoji takes over 2 ms

    def paint(self, painter):
        scale = painter.device().devicePixelRatioF() or 1.0
        key = (self.char, self.color.rgb(), int(self.size), scale)
        pic = self._drawn.get(key)
        side = int(self.size) * 3               # the character stands in the middle of it, with room to spare
        if pic is None:
            pic = QPixmap(math.ceil(side * scale), math.ceil(side * scale))
            pic.setDevicePixelRatio(scale)
            pic.fill(Qt.GlobalColor.transparent)
            p = QPainter(pic)
            p.setRenderHints(painter.renderHints())
            p.setFont(QFont("Segoe UI Emoji", int(self.size)))
            p.setPen(self.color)
            p.drawText(side // 4, side * 2 // 3, self.char)
            p.end()
            if len(self._drawn) > 400:
                self._drawn.clear()
            self._drawn[key] = pic
        painter.setOpacity(max(0.0, min(1.0, self.alpha / 255.0)))
        painter.drawPixmap(int(self.x) - side // 4, int(self.y) - side * 2 // 3, pic)
        painter.setOpacity(1.0)

class DynamicDesktopPetWidget(WindowSideMixin, PlacesBubble, GravityMixin, TravelMixin, QWidget):
    open_settings = pyqtSignal()
    request_critique = pyqtSignal()
    ask_picture = pyqtSignal()
    open_full_control = pyqtSignal()
    see_picture = pyqtSignal()
    user_replied = pyqtSignal(str)
    toggle_tts = pyqtSignal()
    toggle_auto = pyqtSignal()
    toggle_step_back = pyqtSignal()
    toggle_click_through = pyqtSignal()
    toggle_voice_only = pyqtSignal()
    toggle_live_watch = pyqtSignal()
    toggle_lock_move = pyqtSignal()
    enter_sleep_mode = pyqtSignal()
    wake_from_sleep = pyqtSignal()
    quit_app = pyqtSignal()
    voice_input_start = pyqtSignal()
    voice_input_stop = pyqtSignal()
    focus_arrived = pyqtSignal(object)
    dev_action_requested = pyqtSignal(str)

    def __init__(self, parent=None, config_mgr=None):
        super().__init__(parent)
        self.config_mgr = config_mgr or ConfigManager()     # (the second pet has some settings of her own)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._gaze_offset_x = 0.0
        self._gaze_offset_y = 0.0
        self._facing_left = False
        self._wander_dir = -1
        self._wander_pause_ticks = random.randint(360, 900)
        self._wander_move_ticks = 0
        self._wander_mode = "walk_slow"
        self._wander_step_acc = 0.0
        self._fly_v = (0.0, 0.0)  # (forward, up) share of JET_SPEED while flying
        self._fly_ticks = 0
        self._nav_state = None  # None, "jetpack_start", "jetpack_fly", "jetpack_end", "walking"
        self._init_gravity()    # self._air: None, "fall" or "hover"
        self._init_travel()     # self._trip: on her way to another screen
        self._action_queue = []
        self._intent_look = None           # (global logical QPoint, until perf_counter) the AI wants her to look at
        self._is_peeking = False
        self._is_sleeping_anim = False
        self._sleep_curled = False         # this nap uses the pre-rendered curled-up sleep
        self._fade = None                  # (picture before the change, where her body was in it, first shown at)
        self._slide = (0.0, 0.0, 1.0)      # (px her picture is off its place, since, for how long), see _hold_picture
        self._sit_state = None             # sitting on a window edge (see trigger_window_sit)
        self._operator_active = False      # True while Full Control operator mode is open
        self._op_prev_headwear = None
        self._op_state = "idle"
        self._sit_nav = None               # heading to a window: to sit on its edge, or ("job") to push or carry it
        self._sit_hook = 0                 # WinEvent hook that moves her with the window she sits on
        self._peek_restore_x = None
        self._peek_timer = QTimer(self)
        self._peek_timer.setSingleShot(True)
        self._peek_timer.setInterval(180000)
        self._peek_timer.timeout.connect(self._exit_peek_mode)
        self._nav_target = None
        self._nav_focus_rect = None
        self._nav_walk_action = "walk_slow"
        self._nav_fx = 0.0
        self._nav_fy = 0.0
        self._perch_hook = (0, 0)          # (window, WinEvent hook) that moves her with the window she stands on
        self._perched_hwnd = 0
        self._perched_win_offset = (0, 0)
        self._perched_check_tick = 0
        self._carry_state = None
        self._is_voice_listening = False
        self._right_long_pressed = False
        self._right_press_timer = QTimer(self)
        self._right_press_timer.setSingleShot(True)
        self._right_press_timer.timeout.connect(self._on_right_long_press)
        self._api_thinking = False
        self._rig = None            # HagemiRig when the real-time idle style is active
        self._rig_last_pos = None
        self._speak_until = 0.0
        self._speak_started_at = 0.0
        self._is_audio_playing_fn = None
        self._mouth_level_fn = None
        self._syllable_t = 0.0
        self._last_gaze_cursor = None
        self._last_gaze_move_t = 0.0
        self._mood = None               # face that goes with her line (live2d_rig.EXPRESSIONS)
        self._mood_until = 0.0
        self._curious_reset_timer = QTimer(self)
        self._curious_reset_timer.setSingleShot(True)
        self._curious_reset_timer.timeout.connect(self._reset_curious_thinking)
        self._thinking_safety_timer = QTimer(self)
        self._thinking_safety_timer.setSingleShot(True)
        self._thinking_safety_timer.timeout.connect(lambda: self.set_thinking(False))

        target_h = int(self.config_mgr.get("target_height", 250))
        self.scale_factor = max(0.35, min(0.85, target_h / 380.0))
        self.dynamic_fps = int(self.config_mgr.get("dynamic_fps", 15))
        self.playback_speed_multiplier = self.dynamic_fps / 12.0
        self.last_critique_text = ""

        # Action cache
        self.actions = {}
        self._load_actions()

        self.current_action_key = "idle"
        self.current_frame = 0
        self._before = None                     # while the pack of the action is read: (action, frame) still shown, or (None, 0): the rig
        self.frame_accumulator = 0.0
        self.last_update_time = time.perf_counter()

        # 60 FPS Physics State
        self._move_locked = bool(self.config_mgr.get("move_locked", False))
        self.is_dragging = self._double_click = False
        self._drag_pos = QPoint()
        self.last_global_pos = QPoint()
        self._drag_v = (0.0, 0.0)               # how fast the mouse carries her, px/s
        self._drag_seen = []                    # (when, where the mouse was) at the last steps
        self._held_k = 0.0                      # 0: she tilts about her feet, 1: about where the mouse holds her (_drag_pos)
        self._tilt_v = 0.0                      # degrees/s
        self._walk_v = self._walk_was = 0.0     # px per tick, now and a tick ago
        self._still_key, self._still_since, self._skip = None, 0.0, False      # see _standing_still
        self.music_beat = lambda: None          # set by ui/companion.py
        self._music_k, self._music_turn, self._music_beat_s, self._note_wait = 0.0, 0.0, 0.5, 1.0
        self.tilt_angle = 0.0
        self.target_tilt = 0.0
        self.scale_y_ease = 1.0
        self.scale_x_ease = 1.0
        self.particles = []
        self.time_counter = 0.0

        self.face_capture = FaceCapture(self)
        self.touch = Touch(self)
        self.setMouseTracking(True)             # (stroked without a button held)

        # Sub-widgets: Compact Bubble & Interaction Dialog
        self.bubble = DynamicSpeechBubble()
        self.bubble.clicked.connect(self.reopen_last_bubble)
        self.bubble.quick_reply.connect(self.user_replied.emit)

        self.interaction_dialog = InteractionDialog()
        self.interaction_dialog.user_replied.connect(self.user_replied.emit)

        # Place initially at bottom-right
        self._apply_size()
        self._place_at_bottom_right()

        # 60 FPS Render & Physics Loop (16ms)
        self._beside = Beside(self, self._as_seen)
        self.physics_timer = QTimer(self)
        self.physics_timer.timeout.connect(self._step_60fps)
        self.physics_timer.start(16)
        self._sprite_enabled = True

        # Idle memory eviction timer (unloads non-idle actions after 8s in idle)
        self.eviction_timer = QTimer(self)
        self.eviction_timer.setSingleShot(True)
        self.eviction_timer.setInterval(8000)
        self.eviction_timer.timeout.connect(self._evict_unused_actions)
        self.eviction_timer.start()

    def _load_actions(self):
        use_low_memory = bool(self.config_mgr.get("dynamic_low_memory_mode", True))
        self.idle_style = resolve_idle_style(self.config_mgr.get("dynamic_idle_style", "live2d_rt"))
        self.actions.clear()
        high_fps_count = 0
        for k, info in ACTION_DEFS.items():
            candidates = [info["file"]]
            if k == "idle" and self.idle_style != "classic":
                # Prefer the selected idle variant; fall back to the classic pack if its files are missing
                candidates.insert(0, IDLE_STYLE_FILES[self.idle_style])
            for base in candidates:
                jp = os.path.join(DYNAMIC_ACTIONS_DIR, f"{base}.json")
                wp = os.path.join(DYNAMIC_ACTIONS_DIR, f"{base}.webp")
                if not use_low_memory:
                    jp_24 = os.path.join(DYNAMIC_ACTIONS_DIR, f"{base}_24fps.json")
                    wp_24 = os.path.join(DYNAMIC_ACTIONS_DIR, f"{base}_24fps.webp")
                    if os.path.exists(jp_24) and os.path.exists(wp_24):
                        jp, wp = jp_24, wp_24
                        high_fps_count += 1
                if os.path.exists(jp) and os.path.exists(wp):
                    break
            else:
                continue
            with open(jp, "r", encoding="utf-8") as f:
                meta = json.load(f)
            fw, fh = meta["FrameWidth"], meta["FrameHeight"]
            # Optional cropped / hi-DPI pack layout (see tools/live2d_idle/build_sheets.py):
            # pixels cover only the crop region of the logical frame, stored at RenderScale x.
            self.actions[k] = {
                "meta": meta,
                "webp_path": wp,
                "frames": None,             # FramePack while loaded
                "read": None,               # its sheet, on the way (Future)
                "frame_w": int(meta.get("LogicalFrameWidth", fw)),
                "frame_h": int(meta.get("LogicalFrameHeight", fh)),
                "crop": (
                    float(meta.get("CropX", 0)),
                    float(meta.get("CropY", 0)),
                    float(meta.get("CropW", meta.get("LogicalFrameWidth", fw))),
                    float(meta.get("CropH", meta.get("LogicalFrameHeight", fh))),
                ),
                "columns": meta["Columns"],
                "rows": meta["Rows"],
                "count": meta["FrameCount"],
                "base_fps": meta.get("SampleFps", 12),
                "loop": info["loop"],
                "title": info["title"]
            }
        self._load_rig()
        # Only load the primary 'idle' action at startup (saves ~550 MB RAM immediately)
        self._ensure_action_loaded("idle")
        mode_tag = "low-RAM 12fps" if use_low_memory else f"high-RAM ({high_fps_count} packs @ 24fps)"
        print(f"[DynamicPet] Lazy-indexed {len(self.actions)} dynamic animation action packs ({mode_tag}, idle={self.idle_style}).")

    def _ensure_action_loaded(self, key: str, later: bool = False) -> bool:
        """later: read it in the background (act["read"]) and say False until that is done."""
        act = self.actions.get(key)
        if not act:
            return False
        if self._rig_handles(key):
            return True  # drawn live by the rig; the frame sheet is never decoded
        if act["frames"]:
            return True

        wp = act.get("webp_path")
        if not wp or not os.path.exists(wp):
            return False

        for other in self.actions.values():     # several actions show the same drawings
            if other["webp_path"] == wp and other["frames"]:
                act["frames"] = other["frames"]
                return True
        sheet = (wp, act["columns"], act["rows"], act["count"])
        if later:
            if not act["read"]:
                act["read"] = _reader.submit(read_sheet, *sheet)
            if not act["read"].done():
                return False
        read, act["read"] = act["read"], None
        act["frames"] = FramePack(*sheet, read.result() if read else None)
        return True

    def _wait_for_pack(self, dt: float):
        """What she showed before goes on until the frames of the action are there."""
        if self._ensure_action_loaded(self.current_action_key, later=True):
            self._keep_picture()
            self._before = None
            return
        act, frame = self._before
        if act is not None:
            frame += dt * act["base_fps"] * self.playback_speed_multiplier
            self._before = act, frame % act["count"] if act["loop"] else min(frame, act["count"] - 1)

    # ---- Live2D real-time idle (layered parts drawn with QPainter, see ui/live2d_rig.py) ----
    def _load_rig(self):
        old, self._rig = self._rig, None
        if self.idle_style != "live2d_rt" or "idle" not in self.actions:
            return
        try:
            if old is not None:                 # settings saved: a new one would start out standing
                self._rig = old
            else:
                from ui.live2d_rig import HagemiRig
                self._rig = HagemiRig()
            self._apply_outfit()
        except Exception as e:  # missing / broken parts: fall back to the pre-rendered idle
            print(f"[DynamicPet] real-time rig unavailable, using pre-rendered idle: {e}")
            self._rig = None

    def _apply_outfit(self):
        if self._rig is not None:
            self._rig.headwear = str(self.config_mgr.get("pet_headwear", "") or "") or None
            self._rig.scarf = bool(self.config_mgr.get("pet_scarf", False))
            if self._operator_active:       # (also on a drawing that was just made anew)
                self._op_prev_headwear, self._rig.headwear = self._rig.headwear, "headphones"
                self._rig.operator_mode = True
                self._rig.operator_state = self._op_state
            self._rig.set_palette(self.config_mgr.get("pet_palette", {}))

    def set_outfit(self, headwear: Optional[str] = None, scarf: Optional[bool] = None):
        """Change what she wears (None: leave as it is) and remember it."""
        new = {}
        if headwear is not None:
            new["pet_headwear"] = headwear if headwear in HEADWEAR_TITLES else ""
        if scarf is not None:
            new["pet_scarf"] = bool(scarf)
        if new:
            self.config_mgr.save(new)
            self._apply_outfit()

    def set_operator_mode(self, active: bool, state: str = "idle"):
        """Sit Ha-Gemi down at her laptop with headphones & radio mic for Full Control mode."""
        active = bool(active)
        if active:
            if not self._operator_active:
                self._op_prev_headwear = self._rig.headwear if self._rig is not None else None
                self._operator_active = True
            self._op_state = state
            if self._rig is not None:
                self._rig.headwear = "headphones"
                self._rig.operator_mode = True
                self._rig.operator_state = state
                if self._sit_state is None:
                    self._sit_nav = None
                    if self._air == "hover" and self.gravity_mode() == "normal":
                        self.land()
                    elif self._air != "fall":   # (falling, she sits down once she has landed: _step_60fps)
                        self._air = None
                        self.trigger_floor_sit(announce=False, style="floor_laptop")
                if self._sit_state is not None:
                    if self._sit_state["edge"] == "floor":
                        self._rig.sit_style = "floor_laptop"
                        self._sit_state["until"] = float("inf")
                    else:                       # from the edge of a window she gets up, stands on it and sits down there
                        self._sit_state["until"] = 0.0
        else:
            if self._operator_active:
                self._operator_active = False
                if self._rig is not None:
                    self._rig.operator_mode = False
                    self._rig.operator_state = "idle"
                    self._rig.headwear = self._op_prev_headwear
                if self._sit_state is not None and self._sit_state.get("until") == float("inf"):
                    self._sit_state["until"] = 0.0
        self.update()

    def set_operator_state(self, state: str):
        """Update operator posture & headset LED ('idle' | 'listening' | 'running')."""
        self._op_state = state if state in ("idle", "listening", "running") else "idle"
        if self._rig is not None and self._operator_active:
            self._rig.operator_state = state if state in ("idle", "listening", "running") else "idle"
            if self._sit_state is not None and self._sit_state.get("until") == float("inf"):
                self._rig.sit_style = "floor_laptop"
            self.update()

    def operator_head_anchor(self) -> tuple[int, int]:
        """Screen coordinates (cx, top_y) just above Ha-Gemi's head for the floating mic & pill."""
        cx, y, _ = self.operator_anchor()
        return (cx, y)

    def operator_anchor(self) -> tuple[int, int, str]:
        """Screen coordinates (cx, y, placement) tracking her actual drawn head (peeking/hanging/sitting)."""
        cx = int(round(self.x() + self.width() / 2.0 + self._body_off()))
        if getattr(self, "_top", None) is not None:
            return (cx, self.y() + self.height() + 14, "below")
        if getattr(self, "_is_peeking", False):
            return (cx, self.y() + int(self.height() * 0.22), "above")
        frac = 0.24 if self._sit_state is not None else 0.08
        return (cx, self.y() + int(self.height() * frac), "above")

    def preview_palette(self, palette: dict):
        if self._rig is not None:
            self._rig.set_palette(palette)
            self.update()

    def set_palette(self, palette: dict):
        """Recolour hair, eyes and clothes (see ui/rig_palette.py) and remember it."""
        self.config_mgr.save({"pet_palette": dict(palette)})
        self.preview_palette(palette)

    def open_palette(self):
        from ui.palette_dialog import PaletteDialog
        old = getattr(self, "_palette_dialog", None)
        if old is not None:
            old.close()
        dlg = PaletteDialog(self.config_mgr.get("pet_palette", {}), self.preview_palette, self.set_palette)
        self._palette_dialog = dlg
        TitleBar(dlg)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _rig_handles(self, key: str) -> bool:
        if self._rig is None:
            return False
        if key == "idle":
            return True
        if key in SLEEP_KEYS and getattr(self, "_sleep_curled", False):
            return False  # this nap uses the pre-rendered curled-up sleep
        if key in SIT_KEYS:
            return self._rig.side is not None
        if key in JET_KEYS:
            return "J:pack" in self._rig.gest
        if key in GESTURE_KEYS and not self._rig.gest:
            return False                       # the drawn arms are missing
        if key in GESTURE_KEYS and key not in ("cry", "sneeze"):
            from ui.live2d_rig import GESTURES
            g = GESTURES.get({"rub_eye": "rub", "hide": "cover"}.get(key, key), {})
            if any(p not in self._rig.gest for p in (g.get("L"), g.get("R"), g.get("both"), (g.get("prop") or (None,))[0]) if p):
                return False
        return key in RIG_ACTIONS and bool(self.config_mgr.get("live2d_rt_actions", True))

    def _rig_active(self) -> bool:
        if self._before is not None:
            return self._before[0] is None
        return self._rig_handles(self.current_action_key)

    def _rig_active_style(self) -> bool:
        return self._rig is not None and self.idle_style == "live2d_rt"

    def _rig_transform(self) -> QTransform:
        """Rig canvas px -> widget logical px (before the shared tilt / flip transform)."""
        sf = self.scale_factor
        k = RIG_TO_LOGICAL * sf
        t = QTransform()
        t.translate(15 + 320.0 * sf, 15 + 323.0 * sf)
        t.scale(k, k)
        t.translate(-RIG_CENTER_X, -RIG_FEET_Y)
        return t

    def set_audio_playing_checker(self, fn):
        """Registers a zero-arg callable returning True while TTS audio is actively playing."""
        self._is_audio_playing_fn = fn
        self._mouth_level_fn = getattr(getattr(fn, "__self__", None), "mouth_level", None)      # of the same speaker

    def set_speaking(self, duration_ms: int):
        """TTS playback started: move the mouth for roughly the active speech length."""
        now = time.perf_counter()
        self._speak_started_at = now
        self._speak_until = now + max(0, int(duration_ms)) / 1000.0
        self._mood_until = self._speak_until + 0.7      # her face goes with the line to its end

    def stop_speaking(self):
        """Immediately closes the mouth when TTS audio finishes."""
        self._speak_until = 0.0
        if self._rig is not None:
            self._rig.talk_level = 0.0

    def _gaze_point(self, follow_cursor: bool):
        """Global point she looks at: where the AI chose to look, else the cursor while it moves."""
        if self.is_dragging:
            return None
        look = self._intent_look
        if look is not None:
            if time.perf_counter() < look[1]:
                return look[0]
            self._intent_look = None
        if follow_cursor:
            cur = QCursor.pos()
            if self._cursor_gaze_active(cur):
                return cur
        return None

    def _cursor_gaze_active(self, cur: QPoint, idle_sec: float = 3.5) -> bool:
        """Returns True if the cursor moved within `idle_sec` (with 2px jitter deadzone)."""
        now = time.perf_counter()
        last = getattr(self, "_last_gaze_cursor", None)
        if last is None or abs(cur.x() - last.x()) > 2 or abs(cur.y() - last.y()) > 2:
            self._last_gaze_cursor = QPoint(cur.x(), cur.y())
            self._last_gaze_move_t = now
            return True
        return (now - getattr(self, "_last_gaze_move_t", 0.0)) < idle_sec

    def _step_rig(self, dt: float):
        rig = self._rig
        if rig is None or not self._rig_active():
            self._rig_last_pos = None
            return
        rig.facing_left = self._facing_left
        rig.face = self.face_capture.face()
        # Gaze, softly saturated: near the face the eyes move a little, far away they reach the corner
        cur = self._gaze_point(bool(self.config_mgr.get("live2d_gaze_follow", True)))
        if cur is not None:
            c = self._rig_transform().map(QPointF(
                (rig.rig["eyeLCenter"][0] + rig.rig["eyeRCenter"][0]) / 2.0 + rig.pose["dx"],      # (beside an edge she is off the middle)
                (rig.rig["eyeLCenter"][1] + rig.rig["eyeRCenter"][1]) / 2.0))
            lx = self.width() - c.x() if self._facing_left else c.x()
            at = self._top_transform().map(QPointF(lx, c.y()))
            eye = self.mapToGlobal(QPoint(int(at.x()), int(at.y())))
            dx, dy = cur.x() - eye.x(), eye.y() - cur.y()
            if self._head_down():
                dx, dy = -dx, -dy
            gx = max(-1.0, min(1.0, dx / (abs(dx) + 260.0) * 1.15))
            gy = max(-1.0, min(1.0, dy / (abs(dy) + 200.0) * 1.15))
            rig.gaze_target = (gx, gy)
        else:
            rig.gaze_target = (0.0, 0.0)
        # Mouth: as loud as her voice is, or syllable-like flaps where that is not known
        now_t = time.perf_counter()
        if now_t < self._speak_until:
            if (
                callable(self._is_audio_playing_fn)
                and now_t - self._speak_started_at > 0.25
                and not self._is_audio_playing_fn()
            ):
                self._speak_until = 0.0
                self._mood_until = min(self._mood_until, now_t + 0.7)
                rig.talk_level = 0.0
            elif self._mouth_level_fn and (level := self._mouth_level_fn()) is not None:
                rig.talk_level = level
            else:
                self._syllable_t -= dt
                if self._syllable_t <= 0:
                    self._syllable_t = random.uniform(0.08, 0.19)
                    rig.talk_level = random.choice((0.0, 0.3, 0.55, 0.8, 1.0))
        else:
            rig.talk_level = 0.0
        rig.mood = self._mood if now_t < self._mood_until else None
        # Window motion (perched on a moving window, etc.) swings hair and tail
        pos = self.pos()
        if self._rig_last_pos is not None and dt > 0:
            vx = (pos.x() - self._rig_last_pos.x()) / dt
            vy = (pos.y() - self._rig_last_pos.y()) / dt
            if vx or vy:
                rig.bump(-vx if self._facing_left else vx, vy)
        # Walking speed in rig canvas px/s over the last ~0.4 s (the window moves in whole-pixel
        # steps, so a per-frame speed jumps around), for the side-view stride.
        now = time.perf_counter()
        hist = self.__dict__.setdefault("_rig_x_hist", [])
        hist.append((now, pos.x()))
        while len(hist) > 2 and now - hist[0][0] > 0.4:
            hist.pop(0)
        span = now - hist[0][0]
        rig.ground_speed = (abs(pos.x() - hist[0][1]) / span / (RIG_TO_LOGICAL * self.scale_factor)
                            if span > 0.1 else 0.0)
        if self._nav_state == "walking" and self._trip is None:
            # Starting and stopping: the speed of now, and ahead of it, as the rig follows it with a lag (1/3 s)
            v = self._walk_v + (self._walk_v - self._walk_was) * 62.5 / 3.0
            rig.ground_speed = max(21.0, v * 62.5 / (RIG_TO_LOGICAL * self.scale_factor))
        self._rig_last_pos = pos
        # Flying: (forward, up) as a share of full speed sets her pose and the length of the fire
        rig.fly_carry = bool(self._carry_state and self._carry_state.get("mode") == "carry")
        rig.fly_v = (0.6, 0.0) if rig.fly_carry else self._fly_v if self._nav_state == "jetpack_fly" else (0.0, 0.0)
        rig.step(dt)

    def _rig_point(self, widget_pos) -> QPointF:
        """Where that is on the rig's canvas, as she is drawn now."""
        inv, ok = (self._rig_transform() * self._her_transform()).inverted()
        return inv.map(QPointF(widget_pos)) if ok else QPointF(-1.0, -1.0)

    def _rig_hit_head(self, widget_pos) -> bool:
        return self._rig is not None and self._rig_point(widget_pos).y() < RIG_HEAD_BOTTOM_Y

    # ---- touched by the mouse (ui/touch.py) ----
    def touch_voice(self) -> str:
        """Whose lines she says (touch.LINES)."""
        return "main"

    def touch_part(self, widget_pos) -> str:
        if self._rig_active() and hasattr(self._rig, "part_at"):
            at = self._rig_point(widget_pos)
            return self._rig.part_at(at.x(), at.y())
        return by_height(widget_pos.y(), self._soles() - 301.0 * self.scale_factor, self._soles())

    def may_be_stroked(self) -> bool:
        return not (self.is_dragging or self._is_sleeping_anim or self._is_peeking or self._nav_state or self._carry_state
                    or self._air == "fall" or not self._sprite_enabled or self.face_capture.on or self.switch_states().get("live"))

    def touch_react(self, part: str, how: str, dx: float, dy: float):
        """dx, dy: how far the mouse has gone, in Qt's pixels. False: she takes no notice."""
        self._wander_pause_ticks = max(self._wander_pause_ticks, 240)       # she does not walk off meanwhile
        if self._rig_active():
            if hasattr(self._rig, "touch"):
                k = 1.0 / (RIG_TO_LOGICAL * self.scale_factor)
                return self._rig.touch(part, how, -dx * k if self._facing_left else dx * k, dy * k)
            elif how == "click" and part == "head":
                self._rig.pat()
        elif self.current_action_key == "idle" and how != "end":        # drawings: one of the actions they have
            self.set_action("happy" if part == "head" or how == "stroke" else "shocked")

    def _evict_unused_actions(self):
        """Unload non-idle action pixmaps to free hundreds of megabytes of RAM."""
        if self.current_action_key != "idle":
            return
        freed = False
        for k, act in self.actions.items():
            act["read"] = None
            if k != "idle" and act["frames"] is not None:
                act["frames"] = None
                freed = True
        if freed:
            gc.collect()
            if sys.platform == "win32":
                try:
                    ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
                except Exception:
                    pass

    def reload_textures(self):
        """Reloads action index (12fps low-RAM vs 24fps high-RAM) and active textures."""
        self.config_mgr.load()
        self._before = None
        self._load_actions()
        self._ensure_action_loaded(self.current_action_key)
        self.current_frame %= max(1, self.actions.get(self.current_action_key, {}).get("count", 1))
        self.update()

    def _apply_size(self):
        act = self.actions.get(self.current_action_key)
        if act:
            w = int(act["frame_w"] * self.scale_factor)
            h = int(act["frame_h"] * self.scale_factor)
            self.resize(w + 30, h + 30)
        else:
            self.resize(240, 240)

    def _place_at_bottom_right(self):
        screen = saved_screen(self.config_mgr, self.width(), self.height()) or self.screen() or QApplication.primaryScreen()
        geom = screen.availableGeometry() if screen else None
        saved_x = self.config_mgr.get("pet_pos_x", None)
        saved_y = self.config_mgr.get("pet_pos_y", None)

        if saved_x is not None and saved_y is not None and geom:
            try:
                sx, sy = int(saved_x), int(saved_y)
                if geom.x() - 100 <= sx <= geom.x() + geom.width() - 50 and \
                   geom.y() - 100 <= sy <= geom.y() + geom.height() - 50:
                    self.move(sx, sy)
                    return
            except (ValueError, TypeError):
                pass

        if geom:
            x = geom.x() + geom.width() - self.width() - 80
            y = self._ground_y(geom)
        else:
            x, y = 1400, 700
        self.move(x, y)

    def _express(self, key: str):
        """Show the action `key` on her face only."""
        if self._rig is None:
            return
        expr = {"thinking": "think", "happy": "happy", "shocked": "surprised",
                "wave": "happy", "heart": "happy", "hips": "happy", "shy": "shy", "cry": "cry"}.get(key)
        if expr:
            self._rig.set_expression(expr, None if key == "thinking" else 2.0)
        elif key == "idle":
            self._rig.set_expression(None)

    def set_action(self, key: str):
        if self._sit_state is not None and key not in SIT_KEYS and key not in SLEEP_KEYS and key != "dangling":
            # Sitting on a window edge: reactions show on her face instead of making her stand up
            self._express(key)
            return
        if self._is_peeking and key not in PACK_PEEK_X and key not in SLEEP_KEYS and key != "dangling":
            self._express(key)                  # beside an edge too: she peeks on
            return
        if self._air is not None and key not in JET_KEYS and key not in SLEEP_KEYS and key != "dangling":
            # In the air: the same, she keeps hovering on the jetpack (or falling) until she is down
            self._express(key)
            key = "jetpack_fly" if self._air == "hover" else "dangling"
        if key in self.actions and self.current_action_key != key:
            hiding = key in PACK_PEEK_X or self.current_action_key in PACK_PEEK_X
            was_at = self._body_off()
            live = self._rig_active()
            before = self._before or ((None, 0) if live else (self.actions.get(self.current_action_key), self.current_frame))
            # Nobody waits for a pack; only beside an edge, where the drawings are in other places, it is there at once
            seen = self.isVisible() and (live or bool(before[0] and before[0]["frames"]))
            ready = self._ensure_action_loaded(key, later=seen and not hiding)
            if ready and not (live and self._rig_handles(key)):
                self._keep_picture()
            self._before = None if ready or not self.actions[key]["read"] else before
            if key not in SLEEP_KEYS:
                self._sleep_curled = False
            self.current_action_key = key
            self.current_frame = 0
            self.frame_accumulator = 0.0
            if self._rig is not None:
                self._rig.set_action(key if self._rig_handles(key) else "idle")
                if hiding:
                    self._rig.step(0.0)         # her new place in the frame counts from this picture on
            if hiding and not (key == "peek" and self._side is not None):      # (goes on where it was; a glide would open a gap)
                self._hold_picture(was_at - self._body_off())
            self._apply_size()
            self.update()

            if key == "idle":
                self.eviction_timer.start(8000)
            else:
                self.eviction_timer.stop()

    # ---- no jumps in the picture ----
    def _body_off(self) -> float:
        """How far right of the window's middle her body is drawn (behind an edge it is beside it)."""
        if self._rig_active():
            x = self._rig.pose["dx"] * RIG_TO_LOGICAL
        else:
            x = PACK_PEEK_X.get(self.current_action_key, 0.0)
        return (-x if self._facing_left else x) * self.scale_factor + self._shift_now() + self._tucked()

    def _slide_now(self) -> float:
        px, since, sec = self._slide
        u = min(1.0, max(0.0, (time.perf_counter() - since) / sec))
        return px * (1.0 - u * u * (3.0 - 2.0 * u))

    def _hold_picture(self, px: float):
        """Her place on the screen has just changed by -px: the picture stays where it was and glides over."""
        px += self._slide_now()
        self._slide = (px, time.perf_counter(), max(SLIDE_SEC, abs(px) / SLIDE_SPEED))

    def _move_under(self, x: int):
        """Move the window along beneath her, without her."""
        self._hold_picture(self.x() - x)
        self.move(x, self.y())
        self._rig_last_pos = None           # (no wind in her hair from this)
        self.__dict__.pop("_rig_x_hist", None)

    def _keep_picture(self):
        """What follows is drawn from another source or the other way round: fade over to it from what is shown now."""
        if self._rig is None or not self._sprite_enabled or self.current_action_key not in self.actions:
            return                          # (with the frame packs alone every action is a pack)
        self._fade = (self._layer(self._paint_now), self._body_off() + self._slide_now(), None)

    # ---- held by the mouse ----
    def _swing(self) -> QTransform:
        """Her tilt: about her feet, or about where the mouse holds her."""
        k = self._held_k * self._held_k * (3.0 - 2.0 * self._held_k)
        x, y = self.width() / 2.0, self.height() - 15.0
        x, y = x + (self._drag_pos.x() - x) * k, y + (self._drag_pos.y() - y) * k
        t = QTransform()
        t.translate(x, y)
        t.rotate(self.tilt_angle)
        t.translate(-x, -y)
        return t

    def _feel_hand(self):
        """How fast she is carried, whether the mouse reports 60 or 1000 times a second or stands still."""
        if not self.is_dragging:
            self._drag_seen.clear()
            return
        now, at, seen = time.perf_counter(), self.last_global_pos, self._drag_seen
        if seen and (at - seen[-1][1]).manhattanLength() > 600:
            seen.clear()                        # (over to a screen whose coordinates begin elsewhere)
        seen.append((now, at))
        while len(seen) > 2 and now - seen[1][0] >= HAND_SEC:
            seen.pop(0)
        dt, way = now - seen[0][0], at - seen[0][1]
        self._drag_v = (way.x() / dt, way.y() / dt) if dt > 0.001 else (0.0, 0.0)

    def _trail(self) -> float:
        """The tilt she has at this speed: her feet trail behind the hand, or her head if she is held by the feet."""
        if self.is_dragging:
            hold = max(-1.0, min(1.0, (0.68 * self.height() - self._drag_pos.y()) / (0.33 * self.height())))
            return SWING * hold * math.tanh(self._drag_v[0] / SWING_AT)
        if self._throw is None:
            return 0.0
        _, far, secs, t = self._throw
        return SWING * math.tanh(2.0 * far / secs * (1.0 - min(1.0, t / secs)) / SWING_AT)

    def _layer(self, paint) -> QPixmap:
        dpr = self.devicePixelRatioF() or 1.0
        pic = QPixmap(math.ceil(self.width() * dpr), math.ceil(self.height() * dpr))
        pic.setDevicePixelRatio(dpr)
        pic.fill(Qt.GlobalColor.transparent)
        p = QPainter(pic)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        paint(p)
        p.end()
        return pic

    def _as_seen(self) -> QPixmap:
        """She alone, without the hearts and stars that fly about."""
        return self._layer(self._paint_now)

    def enter_sleep_animation(self):
        """Play 3-stage sleep sequence: sleep_enter -> sleep_loop."""
        if self._is_peeking and self.actions.get("peek_exit"):      # she comes out from behind the edge first
            self.bubble.hide()
            self._action_queue = [("sleep", None)] + [it for it in self._action_queue if it[0] != "sleep"]
            if self.current_action_key != "peek_exit":
                self._exit_peek_mode()
            return
        self._air = None
        self._sit_state = None
        self._sit_nav = None
        self._unwatch_sit_window()
        self._nav_state = None
        self._nav_target = None
        self._nav_focus_rect = None
        self._carry_state = None
        self._perched_hwnd = 0
        self._is_peeking = False
        self._peek_timer.stop()
        self.bubble.hide()
        self._is_sleeping_anim = True
        self._mood_until = 0.0
        # Half the naps (with the real-time rig) use the pre-rendered curled-up sleep instead of
        # the rig's standing doze; the choice holds until she has woken up.
        self._sleep_curled = (self._rig is not None and self.idle_style == "live2d_rt"
                              and all(k in self.actions for k in SLEEP_KEYS) and random.random() < 0.5)
        if self._rig is None:
            self.tilt_angle = 0.0               # (else she straightens up while she falls asleep)
        self.target_tilt = 0.0
        self.scale_x_ease = 1.0
        self.scale_y_ease = 1.0
        if self.actions.get("sleep_enter"):
            self.set_action("sleep_enter")
        elif self.actions.get("sleep_loop"):
            self.set_action("sleep_loop")

    def wake_from_sleep_animation(self):
        """Play sleep_wake and return to idle."""
        if not getattr(self, "_is_sleeping_anim", False):
            self._action_queue = [it for it in self._action_queue if it[0] != "sleep"]
            return
        if self.actions.get("sleep_wake"):
            self.set_action("sleep_wake")
        else:
            self._is_sleeping_anim = False
            self.set_action("idle")

    def enter_peek_mode(self, side: str = "right", duration_ms: Optional[int] = 180000, edge_x: Optional[int] = None):
        """Hides half-body behind a screen or window edge and peeks head out until clicked or timer expires (None: it never does)."""
        if not self.actions.get("peek"):
            return
        self._air = None
        self._nav_state = None
        self._nav_target = None
        self._nav_focus_rect = None
        self._carry_state = None
        self._let_side_go()
        self._peek_shift = 0
        self._peek_restore_x = self.x()
        self._reach, self._reach_v = 0.0 if self._rig_active() else 1.0, 0.0    # (the drawn frames go in as far as that)
        if side == "top":
            self._hang_up()
            return
        to_left = side == "left"
        target_x = None
        if edge_x is not None:
            # Window-edge peek: window is on the opposite side of edge_x
            target_x = int(edge_x) - self.width() + 15 if to_left else int(edge_x) - 15
            to_left = not to_left
        else:
            screen_obj = self.screen() or QApplication.primaryScreen()
            if screen_obj:
                geom = screen_obj.availableGeometry()
                target_x = geom.x() - 15 if to_left else geom.x() + geom.width() - self.width() + 15
        if target_x is not None:
            if to_left != self._facing_left or edge_x is not None:
                self._keep_picture()        # she is mirrored, or a window's edge cuts her off
            self._facing_left = to_left
            self._move_under(target_x)
        self._is_peeking = True
        if self._rig is None:
            self.tilt_angle = 0.0
        self.target_tilt = 0.0
        self.scale_x_ease = 1.0
        self.scale_y_ease = 1.0
        self.set_action("peek_enter" if self.actions.get("peek_enter") else "peek")
        self._peek_timer.stop()
        if duration_ms is not None:             # (None: the user put her there, so she stays)
            self._peek_timer.start(max(10000, int(duration_ms)))
        self._bubble_to_edge()

    def _exit_peek_mode(self):
        if not getattr(self, "_is_peeking", False):
            return
        self._peek_timer.stop()
        if self._hanging():
            self._come_down()
        elif self.actions.get("peek_exit") and self.current_action_key != "peek_exit":
            self.set_action("peek_exit")
        else:
            self._finish_peek_exit()

    def _finish_peek_exit(self):
        self._is_peeking = False
        self._is_sleeping_anim = False
        self._peek_timer.stop()
        # Her idle centre goes where peek_exit ended (PACK_PEEK_X, the rig's PEEK_EXIT_X), so she stays in place
        offset_x = int(round(PACK_PEEK_X["peek_exit"] * self.scale_factor))
        aligned_x = self.x() + self._shift_now() + (-offset_x if self._facing_left else offset_x)
        screen_obj = self.screen() or QApplication.primaryScreen()
        if screen_obj:
            geom = screen_obj.availableGeometry()
            # Idle frame has ~206px transparent side margin, so allow transparent margin outside screen while keeping body inside
            pad_margin = int(round(215 * self.scale_factor)) + 15
            aligned_x = max(geom.x() - pad_margin, min(geom.x() + geom.width() - self.width() + pad_margin, aligned_x))
        self._move_under(aligned_x)
        if not self._flush_action_queue():
            self.set_action("idle")

    def _is_moving_nav(self) -> bool:
        return self._nav_state in ("walking", "jetpack_start", "jetpack_fly", "jetpack_end")

    def _enqueue_action(self, kind: str, payload=None):
        # Keep queue concise: replace duplicate thinking/emotion entries so stale states don't pile up
        self._action_queue = [item for item in self._action_queue if item[0] != kind]
        self._action_queue.append((kind, payload))

    def _flush_action_queue(self):
        if self._is_moving_nav() or getattr(self, "_is_peeking", False) or not self._action_queue:
            return False
        kind, payload = self._action_queue.pop(0)
        if kind == "sleep":
            self.enter_sleep_animation()
            return True
        if kind == "thinking":
            if self._api_thinking:
                self.set_action("thinking")
                return True
            return self._flush_action_queue()
        if kind == "emotion":
            self._play_emotion(payload)
            return True
        if kind == "action":
            self.set_action(payload)
            return True
        if kind == "pose":
            return self.request_pose(payload) or self._flush_action_queue()
        if kind == "intent_do":
            return self._do_intent_action(payload) or self._flush_action_queue()
        return False

    def set_thinking(self, is_thinking: bool):
        self._api_thinking = bool(is_thinking)
        if is_thinking:
            self._mood_until = 0.0              # on to the next line
            self._curious_reset_timer.stop()
            self._thinking_safety_timer.start(45000)
            if self._is_moving_nav() or getattr(self, "_is_peeking", False):
                self._enqueue_action("thinking", None)
                if self._is_peeking:
                    self._express("thinking")
            else:
                self.set_action("thinking")
        else:
            self._thinking_safety_timer.stop()
            self._action_queue = [item for item in self._action_queue if item[0] != "thinking"]
            if self._rig is not None and self._rig.expression == "think":
                self._rig.set_expression(None)
            if self.current_action_key == "thinking":
                if not self._flush_action_queue():
                    self.set_action("idle")

    def _reset_curious_thinking(self):
        if not self._api_thinking and self._rig is not None and self._rig.expression == "think":
            self._rig.set_expression(None)      # she only thought with her face (sitting, flying)
        if not self._api_thinking and self.current_action_key == "thinking":
            if not self._flush_action_queue():
                self.set_action("idle")

    def set_emotion(self, emotion: str, hold_ms: int = 6000):
        """Her reaction to the line she is about to say: a move of the body now, and a face for
        `hold_ms` or until she has finished speaking (set_speaking)."""
        if not self._sprite_enabled:
            return                              # out of sight: nothing is played, and nothing kept for later
        em = known(emotion)
        self._mood = MOOD_FACES[em]
        self._mood_until = time.perf_counter() + hold_ms / 1000.0
        if self._is_moving_nav():
            self._enqueue_action("emotion", em)
            return
        self._play_emotion(em)

    def _play_emotion(self, em: str):
        """The body's part of an emotion (brain.emotions.EMOTIONS)."""
        self._curious_reset_timer.stop()
        if em == "shocked":
            self.set_action("shocked")
        elif em == "curious":
            self.set_action("thinking")
            self._curious_reset_timer.start(4000)
        elif em in ("happy", "confident", "love", "excited"):
            # Smug remarks often get hands on hips, fond ones a heart, instead of always hopping
            alt, often = {"confident": ("hips", 0.6), "love": ("heart", 0.75),
                          "excited": ("flag", 0.25)}.get(em, ("heart", 0.15))
            if random.random() >= often or not self.trigger_gesture(alt):
                self.trigger_happy_reaction()
        else:
            # The others live mostly on her face; now and then the arms join in
            alt, often = {"shy": ("shy", 0.7), "angry": ("hips", 0.6), "sad": ("cry", 0.35),
                          "idea": ("hips", 0.35), "sleepy": ("rub_eye", 0.6),
                          "touched": ("heart", 0.3), "smirk": ("poke", 0.4), "disgusted": ("hips", 0.4),
                          "guilty": ("hide", 0.3), "hungry": ("popcorn", 0.25)}.get(em, (None, 0.0))
            seated = self._sit_state is not None        # (there a gesture is only a face, and she has that)
            if seated or random.random() >= often or not self.trigger_gesture(alt):
                self.set_action("idle")

    def cycle_next_outfit(self):
        # Whole actions only, no halves such as landing or standing up
        keys = ["idle", "happy", "thinking", "shocked"] + [k for k in GESTURE_KEYS if self._rig_handles(k)]
        if len(keys) == 4:
            keys.append("coding")
        try:
            curr_idx = keys.index(self.current_action_key)
            next_idx = (curr_idx + 1) % len(keys)
        except ValueError:
            next_idx = 0
        target = keys[next_idx]
        if self._is_peeking:                    # asked for: she comes out for it
            self._enqueue_action("action", target)
            if self.current_action_key != "peek_exit":
                self._exit_peek_mode()
        else:
            self.set_action(target)
        title = ACTION_DEFS[target]["title"]
        self.show_critique(f"已切换动作：【{title}】喵~")

    def update_size(self, new_height: int):
        grounded = self._air is None and not self._nav_state and abs(self._ground_y() - self.y()) <= 12
        soles, wide = self.y() + self._soles(), self.width()
        self.scale_factor = max(0.35, min(0.85, new_height / 380.0))
        self._apply_size()
        if self._hanging():
            self.move(self.x() + (wide - self.width()) // 2, self.y())
        elif self._is_peeking and not self._peek_shift:
            self.move(self._beside_edge(), round(soles - self._soles()))
        elif grounded:
            self.move(self.x(), self._ground_y())
        self.update()

    def set_dynamic_fps(self, fps: int):
        self.dynamic_fps = max(6, min(36, int(fps)))
        self.playback_speed_multiplier = self.dynamic_fps / 12.0

    def trigger_happy_reaction(self, x=None, y=None):
        if not self._sprite_enabled:
            return
        if x is None or y is None or self._is_peeking:
            x, y = self._face_at()
        for _ in range(7):
            self.particles.append(FloatingParticle(x, y))
        self.set_action("happy")

    def trigger_gesture(self, key: str, toward_x: Optional[int] = None, text: Optional[str] = None) -> bool:
        """Play a drawn gesture (GESTURE_KEYS). `toward_x`: global x that "point" should aim at;
        `text`: what the sign says (up to 6 characters, empty: one of her own)."""
        if not self._sprite_enabled or not self._rig_handles(key) or self.is_dragging or self._is_sleeping_anim or self._is_peeking or self._air:
            return False
        if self._sit_state is not None and key not in ("wave", "hips", "heart", "shy", "cry"):
            return False                        # seated she only has her face for it
        if key == "point" and toward_x is not None:
            # She points to the drawing's left, so she is mirrored to point right
            self._facing_left = toward_x > self.x() + self.width() / 2.0
        if key == "sign":
            self._rig.sign_text = (text or "").strip()[:room(6)]
        if key == "heart":
            for _ in range(5):
                self.particles.append(FloatingParticle(self.width() / 2.0, self.height() / 3.0))
        self.set_action(key)
        return True

    def request_pose(self, key: str) -> bool:
        """A pose the user picked from the menu (GESTURE_KEYS, FLOOR_SITS, "take_off" or "land"). If she is
        sitting, asleep, peeking or on her way somewhere, she finishes that first and then does it."""
        sitting = self._sit_state is not None
        if self._move_locked and (key == "take_off" or self._air == "hover"):
            self.show_critique("现在是「禁止移动」，先右键点「恢复移动」才能起飞和降落喵~", duration_ms=4000)
            return False
        if sitting and self._sit_state["edge"] == "floor" and key == self._rig.sit_style:
            self._sit_state["until"] = time.perf_counter() + random.uniform(20.0, 60.0)  # already doing it
            return True
        if sitting or self._is_sleeping_anim or self._is_peeking or self._is_moving_nav() or self._carry_state or self._air:
            self._action_queue = [it for it in self._action_queue if it[0] != "pose"]
            self._action_queue.insert(0, ("pose", key))
            if self._is_sleeping_anim:
                if self.current_action_key != "sleep_wake":
                    self.wake_from_sleep_animation()
                    self.wake_from_sleep.emit()
            elif self._is_peeking:
                if self.current_action_key != "peek_exit":
                    self._exit_peek_mode()
            elif sitting:
                self._sit_state["until"] = 0.0  # gets up as soon as she is down
            elif self._air == "hover":
                self.land()
            return True
        if key == "take_off":
            return self.take_off()
        if key == "land":
            return self.land()
        if key.startswith("screen:"):
            return self.travel(key[7:], asked=True)
        if key in FLOOR_SITS:
            return self.trigger_floor_sit(announce=True, style=key)
        if key == "window_push":
            return self.trigger_window_push(announce=True)
        if key == "window_carry":
            return self.trigger_window_carry(announce=True)
        return self.trigger_gesture(key)

    def _bubble_anchor(self):
        x, w, s = self.x(), self.width(), self.scale_factor
        head = QPoint(x + int(w * 0.5) - 8, self.y() + int(24 * s) + 14)
        body = QRect(x + int(w * 0.32), self.y() + int(24 * s), int(w * 0.36), self.height() - int(24 * s) - 28)
        if self._head_down():
            shown = self._shown(max(0.0, self._reach))
            return QPoint(shown.center().x(), shown.y()), shown
        return self._peek_anchor(head, body) if self.current_action_key.startswith("peek") else (head, body)

    def switch_states(self) -> dict:
        """What the menu ticks; the controller replaces this with the live states."""
        return {"tts": self.config_mgr.get("enable_tts", True), "auto": self.config_mgr.get("auto_mode", True)}

    def set_move_locked(self, locked: bool):
        self._move_locked = bool(locked)
        if self._move_locked and getattr(self, "_nav_state", None):
            self._nav_state = None
            self._nav_target = None
            self._nav_focus_rect = None
            self._sit_nav = None
            self._put_down()
            self.update()

    def set_sprite_enabled(self, enabled: bool):
        """Enables or disables the pet sprite to save CPU/GPU/RAM while keeping tray & TTS active."""
        enabled = bool(enabled)
        if enabled and self._sit_state and self._rig is None:   # other drawings were chosen: they cannot sit there
            self._sit_state = self._sit_nav = None
            self._unwatch_sit_window()
            self.current_action_key = ""
        # Shown already (settings saved): she stays in her seat, or asleep; while she sits "idle" is not taken
        key = self.current_action_key if self._sprite_enabled and self.current_action_key in SIT_KEYS + SLEEP_KEYS else "idle"
        goes_on = self._sprite_enabled and self._ensure_action_loaded(self.current_action_key)     # with what she is doing
        self._sprite_enabled = enabled
        if not enabled:
            self._air = self._throw = None
            self.is_dragging = False            # (hidden in the hand: nobody lets go of her any more)
            self._held_k = self.tilt_angle = self._tilt_v = 0.0
            self._nav_state = None
            self._nav_target = None
            self._nav_focus_rect = None
            self._trip = None
            self._sit_state = self._sit_nav = None      # she is standing when she comes back
            self._unwatch_sit_window()
            self._carry_state = None
            self._is_peeking = False
            self._peek_timer.stop()
            self._leave_edges()
            self.particles.clear()              # nothing moves them on from here
            self._action_queue.clear()
            self.physics_timer.stop()
            self.eviction_timer.stop()
            self.bubble.hide()
            self.hide()
            self._fade, self._slide = None, (0.0, 0.0, 1.0)
            self._before = None
            for act in self.actions.values():
                act["frames"] = act["read"] = None
            import gc
            gc.collect()
        else:
            self._ensure_action_loaded("idle")
            if not goes_on:
                self.current_action_key = ""
                self.set_action(key)            # (tells the live drawing, too)
            if not self.physics_timer.isActive():
                self.physics_timer.start(16)
            if sys.platform == "darwin":
                from ui.macos_window import apply_macos_always_on_top
                apply_macos_always_on_top(self)
            self.show()
            if sys.platform != "darwin":
                self.raise_()

    def show_critique(self, text: str, duration_ms: Optional[int] = None, replies=None):
        """replies: quick answers shown as buttons under the text."""
        self.last_critique_text = text
        if not self.config_mgr.get("enable_bubble", True):
            return
        if not self._sprite_enabled:
            return
        if sys.platform != "darwin":
            self.raise_()
        self.bubble.set_replies(replies)
        bw, bh = self.bubble.fit(text)
        bx, by = self._calc_bubble_pos(bw, bh, new=True)

        self.bubble.move(bx, by)
        self.bubble.show_text(text, duration_ms=duration_ms)
        if sys.platform != "darwin" and not bool(self.config_mgr.get("diag_disable_bubble_raise", False)):
            self.bubble.raise_()

    def reopen_last_bubble(self):
        last_text = getattr(self, "last_critique_text", "") or self.bubble._full_text
        if not last_text or not last_text.strip():
            self.show_critique(tr("刚才还没有锐评记录喵~ 点击我或按 Ctrl+F9 呼叫锐评吧！"))
            return
        self.bubble.hide()
        self.interaction_dialog.open_for_critique(last_text, self._dialog_from())

    def abort_dev_actions(self):
        """Immediately stop any active window carry/push or perch state."""
        self._carry_state = None
        self._perched_hwnd = 0
        if self._sit_nav is not None:       # on her way to a window
            self._stop_nav()
            self._put_down()
        if self._sit_state is not None:
            self._sit_state["detached"] = True
            self._sit_state["until"] = 0.0
        if self.current_action_key in ("walk", "walk_slow", "ninja_run", "jetpack_fly"):
            self.set_action("idle")

    def trigger_window_carry(self, announce: bool = False) -> bool:
        """Dev fun interaction: go to an interactable window, lift it and carry it across the screen on the jetpack.

        announce: the user asked for it from the menu: say why when there is nothing to carry."""
        return self._go_to_window("carry", announce)

    def trigger_window_push(self, announce: bool = False) -> bool:
        """Fun interaction: go to the active unmaximized window and push it horizontally across the screen.

        announce: the user asked for it from the menu: say why when there is nothing to push."""
        return self._go_to_window("push", announce)

    WINDOW_WORDS = {"carry": ("没找到可扛动的非最大化窗口喵~（把一个窗口取消最大化再试试）", "这个窗口太宽啦，屏幕旁边没空间扛着跑喵~"),
                    "push": ("没找到可推动的非最大化窗口喵~（把一个窗口取消最大化再试试）", "这个窗口太宽啦，旁边没空间推动喵~")}

    def _go_to_window(self, mode: str, announce: bool) -> bool:
        """Set off for the window she is going to push or carry (_begin_at_window follows when she is there).
        By herself only as walking and flying are allowed; asked for it she goes in any case."""
        if self._move_locked or self.is_dragging or self._carry_state:
            return False
        if not bool(self.config_mgr.get("dev_desktop_agent_enabled", False)):
            return False
        if self._sit_state is not None or self._is_sleeping_anim or self._is_peeking or self._air == "fall":
            return announce and self.request_pose("window_" + mode)     # that she finishes first
        try:
            from perception.window_interaction import list_interactable_windows, get_virtual_screen_bounds_px
            screen_obj = self.screen() or QApplication.primaryScreen()
            geom = screen_obj.availableGeometry() if screen_obj else None
            if not geom:
                return False
            nothing, no_room = self.WINDOW_WORDS[mode]
            wins = windows_here(list_interactable_windows(geom), screen_obj)
            if not wins:
                if announce:
                    self.show_critique(nothing, duration_ms=4000)
                return False
            r = wins[0]["rect"]
            vx, _, vw, _ = get_virtual_screen_bounds_px()
            if max(vx + vw - (r["left"] + r["width"]), r["left"] - vx) < 60:
                if announce:
                    self.show_critique(no_room, duration_ms=4000)
                return False
            return self._approach_window({"job": mode, "hwnd": wins[0]["hwnd"], "free": announce, "tries": 0}, r)
        except Exception:
            return False

    def _window_spot(self, mode: str, r: dict):
        """(x, y, direction) for the start of pushing or carrying the window `r` (physical px)."""
        from perception.window_interaction import get_virtual_screen_bounds_px
        screen_obj = self.screen() or QApplication.primaryScreen()
        geom = screen_obj.availableGeometry()
        vx, _, vw, _ = get_virtual_screen_bounds_px()
        way = 1 if vx + vw - (r["left"] + r["width"]) >= r["left"] - vx else -1
        l, t, w, h = window_box(r, screen_obj)
        low, high = geom.y(), geom.y() + geom.height() - self.height()
        left, right = geom.x(), geom.x() + geom.width() - self.width()
        if mode == "carry":
            x, y = max(left, min(right, l + w / 2 - self.width() / 2)), t + h - self.height() * 0.35
        else:
            # How far the window edge sits inside the pet's frame. The rig pushes side-on with
            # both arms straight out, so it stands closer for the palms to meet the edge.
            side_push = self._rig is not None and self._rig.side is not None and self._rig_handles("push_loop")
            pad = (240 if side_push else 190) * self.scale_factor
            x = max(left, l - self.width() + round(pad)) if way > 0 else min(right, l + w - round(pad))
            y = t + h / 2 - self.height() / 2
            if not self._perched_hwnd and t <= self.y() + 0.45 * self.height() and self.y() + 0.65 * self.height() <= t + h:
                return int(round(x)), self.y(), way         # her hands reach it from where she stands
        return int(round(x)), int(round(max(low, min(high, y)))), way

    def _approach_window(self, job: dict, rect: dict) -> bool:
        """Off to her place at the window, on foot or on the jetpack. True if she goes, or is there already."""
        x, y, _ = self._window_spot(job["job"], rect)
        dx, dy = abs(x - self.x()), abs(y - self.y())
        self._nav_state = self._nav_target = self._nav_focus_rect = None
        if dx <= 12 and dy <= 6:
            return self._begin_at_window(job, rect)
        walk_on, fly_on = self.config_mgr.move_modes()
        if not (job["free"] or (fly_on if dy > 6 or self._air or self._aloft() else walk_on)):
            return False
        self._sit_nav = job                     # (every way of stopping her on the way forgets it)
        self.move_to_focus(x, y, fly=True, free=job["free"])
        if not self._is_moving_nav():
            self._sit_nav = None
        return self._sit_nav is not None

    def _arrive_at_window(self, job: dict):
        """She is there: begin, or go on to where the window is by now, or leave it be if it has gone."""
        from perception.window_interaction import get_window_rect
        self._air = None
        rect = get_window_rect(job["hwnd"]) if self.config_mgr.get("dev_desktop_agent_enabled", False) else None
        if rect:
            x, y, _ = self._window_spot(job["job"], rect)
            if abs(x - self.x()) <= 40 and abs(y - self.y()) <= 40:
                if self._begin_at_window(job, rect):
                    return
            elif job["tries"] < 3:
                job["tries"] += 1
                if self._approach_window(job, rect):
                    return
        if not self._flush_action_queue():
            self._put_down()

    def _begin_at_window(self, job: dict, rect: dict) -> bool:
        from perception.window_interaction import get_virtual_screen_bounds_px, remember_window_origin
        mode, screen_obj = job["job"], self.screen() or QApplication.primaryScreen()
        x, y, way = self._window_spot(mode, rect)
        vx, vy, vw, vh = get_virtual_screen_bounds_px()
        remember_window_origin(job["hwnd"], rect["left"], rect["top"])
        self._nav_state = self._nav_target = self._nav_focus_rect = self._sit_nav = None
        self._perched_hwnd = 0
        self._facing_left = way < 0
        if x != self.x():
            self._move_under(x)                 # (the last pixels: her picture glides over)
        self._air = None
        self._carry_state = {
            "mode": mode, "stage": "start" if mode == "push" and self.actions.get("push_start") else "loop",
            "hwnd": job["hwnd"], "dir": way, "ticks_left": 110 if mode == "carry" else 85,
            "dpr": max(1.0, float(screen_obj.devicePixelRatio())), "vx": vx, "vy": vy, "vw": vw, "vh": vh,
            "win_fx": float(rect["left"]), "win_y": rect["top"], "win_w": rect["width"], "win_h": rect["height"],
            "pet_fx": float(self.x()), "pet_fy": float(self.y()), "phase": 0.0,
        }
        keys = ("jetpack_fly", "walk") if mode == "carry" else ("push_start", "push_loop", "walk", "walk_slow")
        self.set_action(next((k for k in keys if self.actions.get(k)), "idle"))
        return True

    # ---- Sitting on a window edge (real-time rig, side pack) ----
    SIT_FLOOR_CANVAS_Y = 1124.0  # rig canvas row the soles rest on when standing

    def _sit_anchor(self):
        """Widget-local (x, y) of the rig's centre line on what she sits on, at the sitting frame size.
        Seated on a window edge her seat (not her soles) is on the edge: the rig reports that row."""
        act = self.actions.get("sit_loop") or self.actions.get("idle")
        sf = self.scale_factor
        w = int(act["frame_w"] * sf) + 30 if act else self.width()
        x = 15 + 320.0 * sf
        if self._facing_left:
            x = w - x
        line = getattr(self._rig, "sit_line", self.SIT_FLOOR_CANVAS_Y) if self._rig is not None else self.SIT_FLOOR_CANVAS_Y
        y = 15 + 323.0 * sf + RIG_TO_LOGICAL * sf * (line - RIG_FEET_Y)
        return x, y

    def _sit_target(self, rect: dict, edge: str, rel_x: float, dpr: float, geom):
        """Pet top-left for sitting on `edge` of window `rect` (physical px) at `rel_x` logical px
        from its left side, or None if that spot is off screen or too close to the window's ends."""
        wl, wt, ww, wh = window_box(rect, self.screen() or QApplication.primaryScreen())
        if not (40.0 <= rel_x <= ww - 40.0):
            return None
        ax, ay = self._sit_anchor()
        edge_y = wt if edge == "top" else wt + wh
        px, py = int(round(wl + rel_x - ax)), int(round(edge_y - ay))
        # her head stays on screen, and below a bottom edge there is room for her legs to hang
        if edge_y < geom.y() + 120 or edge_y > geom.y() + geom.height() - 40:
            return None
        if px + ax < geom.x() + 30 or px + ax > geom.x() + geom.width() - 30:
            return None
        return px, py

    def trigger_window_sit(self, announce: bool = False) -> bool:
        """Go and sit on the top or bottom edge of a window and ride along with it, like a cat."""
        if (getattr(self, "_move_locked", False) or self.is_dragging or self._is_sleeping_anim
                or self._is_peeking or self._carry_state or self._sit_state is not None or self._air == "fall"):
            return False
        if not self._rig_handles("sit_loop"):
            if announce:
                self.show_critique("坐窗口边需要「实时 Live2D」立绘喵~", duration_ms=4000)
            return False
        dev_on = bool(self.config_mgr.get("dev_desktop_agent_enabled", False))
        if not (dev_on and bool(self.config_mgr.get("window_interaction_enabled", False))):
            return False
        walk_on, fly_on = self.config_mgr.move_modes()
        try:
            from perception.window_interaction import list_interactable_windows
            screen_obj = self.screen() or QApplication.primaryScreen()
            geom = screen_obj.availableGeometry() if screen_obj else None
            if not geom:
                return False
            dpr = max(1.0, float(screen_obj.devicePixelRatio()))
            from perception.window_interaction import get_window_frame_rect
            spots = []
            for rank, win in enumerate(list_interactable_windows(geom, limit=6)):
                rect = get_window_frame_rect(win["hwnd"])
                if rect is None:
                    continue
                ww = rect["width"] / dpr
                for edge in ("top", "bottom"):
                    rel = random.uniform(0.2, 0.8) * ww
                    tgt = self._sit_target(rect, edge, rel, dpr, geom)
                    if not tgt or not self._sit_edge_clear(win["hwnd"], rect, edge, rel, dpr):
                        continue        # a window in front hides that bit of the edge
                    dx, dy = tgt[0] - self.x(), tgt[1] - self.y()
                    if abs(dy) > 6 and not fly_on:
                        continue           # only the jetpack gets her up or down to a window edge
                    if abs(dy) <= 6 and abs(dx) > 12 and not (fly_on if self._air or self._aloft() else walk_on):
                        continue
                    weight = (3.0 if rank == 0 else 1.0) * (1.6 if edge == "top" else 1.0)
                    spots.append((weight / (1.0 + rank), win, edge, rel, tgt))
            if not spots:
                if announce:
                    self.show_critique("附近没有能坐的窗口边喵~（窗口上沿或下沿要在屏幕里）", duration_ms=4000)
                return False
            total = sum(sp[0] for sp in spots)
            pick = random.uniform(0.0, total)
            for weight, win, edge, rel, tgt in spots:
                pick -= weight
                if pick <= 0.0:
                    break
            self._perched_hwnd = 0
            self._sit_nav = {"hwnd": int(win["hwnd"]), "edge": edge, "rel": rel, "dpr": dpr, "tries": 0}
            if abs(tgt[0] - self.x()) <= 12 and abs(tgt[1] - self.y()) <= 6:
                self._arrive_to_sit()
            else:
                self.move_to_focus(tgt[0], tgt[1], focus_rect=None, fly=True)
            return True
        except Exception as e:
            print(f"[DynamicPet] window sit failed: {e}")
            self._sit_nav = None
            return False

    def trigger_floor_sit(self, announce: bool = False, style: Optional[str] = None) -> bool:
        """Sit down where she stands on the ground for a while. `style`: a FLOOR_SITS key (legs
        stretched out, typing on a laptop, hugging her knees), or None to pick one."""
        if (self.is_dragging or self._is_sleeping_anim or self._is_peeking
                or self._carry_state or self._sit_state is not None or self._is_moving_nav() or self._air):
            return False
        if not self._rig_handles("sit_loop"):
            if announce:
                self.show_critique("坐下需要「实时 Live2D」立绘喵~", duration_ms=4000)
            return False
        self._sit_nav = None                # (a window perch keeps carrying her while she sits)
        self._sit_state = {"hwnd": 0, "edge": "floor", "rel": 0.0, "dpr": 1.0,
                           "until": time.perf_counter() + random.uniform(20.0, 60.0), "tick": 0, "detached": False}
        self._wander_pause_ticks = random.randint(900, 2100)
        if style not in FLOOR_SITS:
            style = random.choices(list(FLOOR_SITS), list(FLOOR_SITS.values()))[0]
        self._rig.sit_style = style             # (the rig shows plain "floor" if the drawing is missing)
        self.set_action("sit_enter")
        return True

    def _sit_edge_clear(self, hwnd: int, rect: dict, edge: str, rel: float, dpr: float) -> bool:
        """The stretch of `edge` under her (+-60 px round her seat) is not hidden by another window."""
        from perception.window_interaction import edge_is_uncovered
        x = rect["left"] + rel * dpr
        y = rect["top"] + 3 if edge == "top" else rect["top"] + rect["height"] - 4
        return edge_is_uncovered(hwnd, int(x - 60 * dpr), int(x + 60 * dpr), int(y))

    def _arrive_to_sit(self):
        """Reached the window edge: snap onto it (re-aiming if the window moved meanwhile) and sit down."""
        nav, self._sit_nav = self._sit_nav, None
        if "job" in nav:
            self._arrive_at_window(nav)
            return
        self._air = None
        from perception.window_interaction import get_window_frame_rect, watch_window_moves
        screen_obj = self.screen() or QApplication.primaryScreen()
        geom = screen_obj.availableGeometry() if screen_obj else None
        rect = get_window_frame_rect(nav["hwnd"]) if geom else None
        tgt = self._sit_target(rect, nav["edge"], nav["rel"], nav["dpr"], geom) if rect else None
        if not tgt or not self._sit_edge_clear(nav["hwnd"], rect, nav["edge"], nav["rel"], nav["dpr"]):
            if self._on_ground() or not self.config_mgr.move_modes()[1]:
                self.set_action("idle")
            else:
                self._start_hover()
            return
        if (abs(tgt[0] - self.x()) > 60 or abs(tgt[1] - self.y()) > 60) and nav["tries"] < 3:
            nav["tries"] += 1
            self._sit_nav = nav
            self.move_to_focus(tgt[0], tgt[1], focus_rect=None, fly=True)
            return
        self.move(*tgt)
        self._sit_state = {"hwnd": nav["hwnd"], "edge": nav["edge"], "rel": nav["rel"], "dpr": nav["dpr"],
                           "until": time.perf_counter() + random.uniform(25.0, 75.0), "tick": 0, "detached": False}
        self._wander_pause_ticks = random.randint(900, 2100)
        self._rig.sit_style = "edge"
        self.set_action("sit_enter")
        # Move in the same instant the window does (not on our next frame), so the two travel as one
        self._unwatch_sit_window()
        self._sit_hook = watch_window_moves(nav["hwnd"], self._snap_to_sit_window)

    def _unwatch_sit_window(self):
        if self._sit_hook:
            from perception.window_interaction import unwatch_window_moves
            unwatch_window_moves(self._sit_hook)
            self._sit_hook = 0

    def _snap_to_sit_window(self):
        """Put her back on her edge of the window; if it has gone, she gets up and leaves."""
        st = self._sit_state
        if st is None or st["detached"] or self.is_dragging or not st["hwnd"]:
            return
        from perception.window_interaction import get_window_frame_rect
        screen_obj = self.screen() or QApplication.primaryScreen()
        geom = screen_obj.availableGeometry() if screen_obj else None
        rect = get_window_frame_rect(st["hwnd"]) if geom else None
        tgt = self._sit_target(rect, st["edge"], st["rel"], st["dpr"], geom) if rect else None
        if tgt is None:
            # Window closed, minimised, maximised or its edge left the screen: get up and go
            self._sit_leave()
        elif tgt != (self.x(), self.y()):
            self.move(*tgt)
            if self.bubble.isVisible():
                bx, by = self._calc_bubble_pos(self.bubble.width(), self.bubble.height())
                self.bubble.move(bx, by)

    def _sit_leave(self):
        st = self._sit_state
        st["detached"] = True
        st["fall"] = True
        st["until"] = 0.0
        self._unwatch_sit_window()

    def _follow_sit_window(self, fly_on: bool):
        """While sitting: ride along with the window; stand up when time is up, the window goes,
        or another window comes over her bit of the edge."""
        st = self._sit_state
        if self._operator_active and st.get("edge") == "floor":
            st["until"] = float("inf")
        if not st["detached"] and st["hwnd"]:
            st["tick"] += 1
            self._snap_to_sit_window()          # backup for the move hook
            if not st["detached"] and st["tick"] % 20 == 0:
                from perception.window_interaction import get_window_frame_rect
                rect = get_window_frame_rect(st["hwnd"])
                if rect and not self._sit_edge_clear(st["hwnd"], rect, st["edge"], st["rel"], st["dpr"]):
                    self._sit_leave()
        if time.perf_counter() >= st["until"] and self.current_action_key == "sit_loop":
            self.set_action("sit_exit")
        elif st.get("fall") and self.current_action_key == "sit_enter":
            self.set_action("sit_exit")

    def _finish_sit(self):
        """Stood up again: keep riding the window like a top perch, or come down if it went away."""
        st, self._sit_state = self._sit_state, None
        self._unwatch_sit_window()
        self.set_action("idle")
        if not st or not st["hwnd"]:
            self._flush_action_queue()
            return
        if st.get("fall"):
            self._lose_support()
            if self._air != "fall":                 # (else after the landing)
                self._flush_action_queue()
            return
        from perception.window_interaction import get_window_rect
        rect = get_window_rect(st["hwnd"])
        if rect:
            self._perched_hwnd = st["hwnd"]
            self._perched_win_offset = self._perch_offset(rect)
        self._flush_action_queue()

    def _perch_feet(self):
        """Her feet from the top left of her window, as a perch counts them (find_window_snap_target)."""
        return self.width() / 2, int(round(self._soles()))

    def _perch_offset(self, rect: dict):
        """Where her feet are on a window, in physical px from its corner. Win32 has physical px and
        her own position is in Qt's: the same only at 100 % scaling."""
        fx, fy = self._perch_feet()
        x, y = of(self.screen() or QApplication.primaryScreen()).phys(self.x() + fx, self.y() + fy)
        return x - rect["left"], y - rect["top"]

    def _perch_spot(self, rect: dict):
        """Her place (Qt) on the window she stands on, also when it is on a screen with another scaling."""
        x, y = rect["left"] + self._perched_win_offset[0], rect["top"] + self._perched_win_offset[1]
        lx, ly = nearest(now(), x, y).logical(x, y)
        fx, fy = self._perch_feet()
        return int(round(lx - fx)), int(round(ly - fy))

    def _watch_perch(self):
        """Standing on a window she moves in the same instant it does, as when she sits on its edge."""
        hwnd, hook = self._perch_hook
        if hwnd == self._perched_hwnd:
            return
        from perception.window_interaction import unwatch_window_moves, watch_window_moves
        unwatch_window_moves(hook)
        hwnd = self._perched_hwnd
        self._perch_hook = (hwnd, watch_window_moves(hwnd, self._ride_perch) if hwnd else 0)

    def _ride_perch(self):
        """Back to her place on the window she stands on; if that has gone, down she goes."""
        if not self._perched_hwnd or self.is_dragging or self._nav_state or self._is_peeking or self._carry_state:
            return
        from perception.window_interaction import get_window_rect
        rect = get_window_rect(self._perched_hwnd)
        if not rect:
            self._lose_support()
            return
        spot = self._perch_spot(rect)
        if spot != (self.x(), self.y()):
            self.move(*spot)
            if self.bubble.isVisible():
                self.bubble.move(*self._calc_bubble_pos(self.bubble.width(), self.bubble.height()))

    def _repin_perch(self) -> bool:
        """Walked while standing on a window: stay on it from the new spot, or come down if she
        walked off its end. True when she came down (the walk's other endings are skipped)."""
        from perception.window_interaction import get_window_rect
        rect = get_window_rect(self._perched_hwnd)
        screen_obj = self.screen() or QApplication.primaryScreen()
        offset = self._perch_offset(rect) if rect and screen_obj else None
        if offset and 0 <= offset[0] <= rect["width"]:
            self._perched_win_offset = offset
            return False
        self._perched_hwnd = 0
        if not screen_obj:
            return False
        if self._on_ground():
            return False
        self._lose_support()
        return True

    # ---- AI intent: the model chooses where she looks, where she goes and what she does ----
    INTENT_LOOK_SEC = 9.0
    INTENT_MOVE_DELAY_MS = 2200   # react and start talking first, then set off

    def apply_intent(self, intent: dict, look_phys=None):
        """intent from brain.intent.parse_intent; look_phys = (x, y) physical desktop px or None."""
        if not intent or (self._rig is not None and self._rig.face is not None):     # the user is moving her face
            return
        if look_phys is not None:
            pt = QPoint(*spot(*look_phys))
            self._intent_look = (pt, time.perf_counter() + self.INTENT_LOOK_SEC)
            if (not self._is_moving_nav() and self._sit_state is None and not self._is_peeking
                    and not self._carry_state and not self.is_dragging):
                self._facing_left = pt.x() < self.x() + self.width() / 2.0
        else:
            pt = None
        go, do = intent.get("go"), intent.get("do")
        self._intent_text = intent.get("text")
        if go == "stay":
            go = None
        if do == "none":
            do = None
        if go or do:
            QTimer.singleShot(self.INTENT_MOVE_DELAY_MS, lambda: self._run_intent(go, do, pt))

    def _intent_blocked(self) -> bool:
        """(「禁止移动」 keeps her in her place, but what she can do there she does)"""
        return bool(self.is_dragging or self._is_sleeping_anim or self._carry_state or not self.isVisible())

    def _run_intent(self, go, do, look, retried: bool = False):
        if self._intent_blocked():
            return
        walk_on, fly_on = self.config_mgr.move_modes()
        screen_obj = self.screen() or QApplication.primaryScreen()
        if not screen_obj:
            return
        geom = screen_obj.availableGeometry()
        bottom_y = self._ground_y(geom)
        body_pad = int(round(200 * self.scale_factor))
        if do == "peek" and go not in ("left", "right"):
            go = self._hiding_side()
            if not (walk_on or fly_on):
                go = None
        up = self._air == "hover" or self._aloft()       # from there she can only fly
        moving = go is not None and go != "window" and (fly_on if up else walk_on or fly_on)
        if (moving or go == "window") and self._is_peeking:
            return                                   # she comes out when clicked or when the timer ends
        if moving and self._sit_state is not None:
            if not retried:                          # stand up first, then set off
                self._sit_leave()
                QTimer.singleShot(1400, lambda: self._run_intent(go, do, look, True))
            return
        if self._is_moving_nav():
            return                                   # already on her way somewhere
        if go == "window":
            if self.trigger_window_sit():
                return
            go = None
        if moving:
            cur = QCursor.pos()
            ty = self.y()
            if go == "near" and look is not None:
                tx = look.x() - self.width() // 2
                if fly_on:
                    ty = look.y() - int(self.height() * 0.55)
            elif go == "closer":
                side = -1 if cur.x() < self.x() + self.width() / 2.0 else 1
                tx = cur.x() - self.width() // 2 - side * int(self.width() * 0.45)
                if fly_on:
                    ty = cur.y() - int(self.height() * 0.5)
            elif go == "away":
                tx = geom.x() + 12 if cur.x() > geom.x() + geom.width() / 2.0 else geom.x() + geom.width() - self.width() - 12
                ty = bottom_y if fly_on else self.y()
            elif go == "floor":
                tx, ty = self.x(), bottom_y
            elif go == "left":
                tx = geom.x() - body_pad + 4
            elif go == "right":
                tx = geom.x() + geom.width() - self.width() + body_pad - 4
            else:
                tx = self.x()
            if go not in ("left", "right"):
                tx = max(geom.x() + 12, min(geom.x() + geom.width() - self.width() - 12, tx))
            ty = max(geom.y() + 12, min(bottom_y, ty))
            if not fly_on and abs(ty - self.y()) >= 6:
                ty = self.y()                        # walking only: she keeps to the level she is on
            if not walk_on and not up and abs(ty - self.y()) < 140:
                tx = self.x() if abs(ty - self.y()) < 6 else tx
            if abs(tx - self.x()) > 12 or abs(ty - self.y()) > 6:
                if do:
                    self._enqueue_action("intent_do", (do, look))
                self.move_to_focus(tx, ty, focus_rect=None, fly=fly_on and abs(ty - self.y()) > 6)
                self._wander_pause_ticks = random.randint(900, 2100)
                return
        if do:
            self._do_intent_action((do, look))

    def _do_intent_action(self, what) -> bool:
        """what = (action, global point she was told to look at or None)"""
        if self._intent_blocked():
            return False
        do, look = what
        if do == "happy":
            self.trigger_happy_reaction()
        elif do == "shocked":
            self._play_emotion("shocked")
        elif do == "think":
            self._play_emotion("curious")
        elif do in GESTURE_KEYS:
            if not self.trigger_gesture(do, look.x() if look is not None else None, getattr(self, "_intent_text", None)):
                if self._is_peeking and do in ("shy", "cry"):
                    self._express(do)
                    return True
                if do not in ("wave", "heart", "hips"):
                    return False
                self.trigger_happy_reaction()
        elif do in ("work", "hug"):
            if not self._has_footing() or not self.trigger_floor_sit(style="floor_laptop" if do == "work" else "floor_hug"):
                return False
        elif do == "sit":
            if self._sit_state is not None:
                return False
            if not self.trigger_window_sit() and not (self._has_footing() and self.trigger_floor_sit()):
                return False
        elif do == "peek":
            if self._is_peeking or self._sit_state is not None or self._is_moving_nav() or self._move_locked:
                return False
            side = self._hiding_side()
            if side is None or not self._near_edge(side):
                return False
            self.enter_peek_mode(side, duration_ms=60000)
        elif do == "push":
            if not self.trigger_window_push():
                return False
        else:
            return False
        return True

    def _near_edge(self, side: str) -> bool:
        """She can slip behind that edge from here. (She walks there first; with walking and flying switched
        off she may be far away, and does not leap across the screen for it.)"""
        g = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        x = self.x() + self.width() / 2
        return (x - g.x() if side == "left" else g.x() + g.width() - x) <= 0.8 * self.width()

    def move_to_focus(self, target_x: int, target_y: int, focus_rect=None, fly: bool = False,
                      free: bool = False):
        """Navigates purposefully to (target_x, target_y) via jetpack flight (if Y changes) or walking, then emits focus_arrived.

        fly: take the jetpack for any height change (walking only moves sideways).
        free: the user asked for this flight, so it goes ahead with flying switched off."""
        if self.is_dragging:
            return
        flying = (self._air == "hover" or self._nav_state == "jetpack_fly"
                  or (self.current_action_key in JET_KEYS and not self._on_ground()))
        aloft = not flying and self._aloft()        # standing in the air: she takes off to go anywhere
        if self._sit_state is not None or self._is_peeking or self._air == "fall" or (
                (flying or aloft) and not free and not self.config_mgr.move_modes()[1]):
            # Sitting on a window edge, peeking, falling, or hovering with flying switched off: she stays
            # put and looks from where she is
            if focus_rect is not None:
                QTimer.singleShot(0, lambda: self.focus_arrived.emit(focus_rect))
            return
        if self._sit_nav is None:
            target_x = self._clear_of_others(target_x, target_y)
        dx = target_x - self.x()
        dy = target_y - self.y()
        if (flying or aloft or fly or abs(dy) >= 140) and self._sit_nav is None:
            ground = self._ground_y()
            if ground - 60 < target_y < ground:     # that close to the ground she lands on it
                target_y = ground
                dy = target_y - self.y()
        self._nav_target = (int(target_x), int(target_y))
        self._nav_focus_rect = focus_rect
        self._nav_fx = float(self.x())
        self._nav_fy = float(self.y())
        if abs(dx) > 4:
            self._facing_left = dx < 0

        if flying or abs(dy) >= 140 or (fly and abs(dy) > 6) or (aloft and max(abs(dx), abs(dy)) > 12):
            self._perched_hwnd = 0              # flying off the window she was standing on
            self._air = None
            self._jet_free = free
            self._fly_ticks = 0
            self._nav_state = "jetpack_fly" if flying else "jetpack_start"
            self.set_action(self._nav_state)
        elif abs(dx) > 12:
            self._nav_state = "walking"
            self._jet_free = free
            self._nav_target = (int(target_x), self.y())
            if abs(dx) > 520 or (abs(dx) > 320 and random.random() < 0.25):
                self._nav_walk_action = "ninja_run"
            elif abs(dx) > 260:
                self._nav_walk_action = "walk"
            else:
                self._nav_walk_action = "walk_slow"
            self.set_action(self._nav_walk_action)
        else:
            self._nav_state = None
            if focus_rect is not None:
                self.focus_arrived.emit(focus_rect)

    def _turning(self) -> bool:
        """She sets off, and the live drawing still turns from the front to the side (or the drawings are not there yet)."""
        r = self._rig
        return self.current_action_key in WALK_SPEED and (self._before is not None or (
            self._rig_active() and r.side is not None and (r._view != "side" or r._turn_u < 0.7)))

    def _step_60fps(self):
        # Clean facing-direction tracking (no whole-sprite jelly wobble)
        self._gaze_offset_x = 0.0
        self._gaze_offset_y = 0.0
        # Purposeful focus navigation (jetpack 2D flight or targeted walk)
        walk_on, fly_on = self.config_mgr.move_modes()
        dev_on = bool(self.config_mgr.get("dev_desktop_agent_enabled", False))
        win_interact_on = dev_on and bool(self.config_mgr.get("window_interaction_enabled", False))
        win_carry_on = dev_on and bool(self.config_mgr.get("window_carry_enabled", False))

        self._feel_hand()
        self.touch.tick()
        self._beside.tick()
        self._ride_ground()
        self._step_side()
        self._step_gravity(fly_on)

        if self._sit_state is not None and not self.is_dragging:
            self._follow_sit_window(fly_on)
        elif self._sit_state is None and self._sit_hook:
            self._unwatch_sit_window()           # sit ended elsewhere (picked up, fell asleep)
        self._watch_perch()
        if self._operator_active:
            self._wander_pause_ticks = max(self._wander_pause_ticks, 120)
            if (self._sit_state is None and not self.is_dragging and not self._air
                    and not self._is_moving_nav() and not self._is_sleeping_anim
                    and not self._is_peeking and self.current_action_key in ("idle", "land", "")):
                if self.trigger_floor_sit(announce=False, style="floor_laptop") and self._sit_state is not None:
                    self._sit_state["until"] = float("inf")

        # Fun interaction: push/carry active window
        if self._carry_state and not self.is_dragging:
            cs = self._carry_state
            if cs["ticks_left"] <= 0 or not dev_on:
                self._carry_state = None
                self.set_action("idle")
            elif cs.get("mode") == "push" and cs.get("stage") == "start":
                # Wait for push_start animation to finish before pushing window
                pass
            else:
                from perception.window_interaction import move_window_pos
                is_carry = (cs.get("mode") == "carry")
                dpr = max(1.0, float(cs.get("dpr", 1.0)))
                min_wx = cs.get("vx", 0)
                max_wx = cs.get("vx", 0) + cs.get("vw", 1920) - cs["win_w"]
                # Speed eases in at the start and out at the end, and slows down before the
                # window reaches the screen edge, so it glides to a stop instead of halting dead.
                base_px = (3.2 if is_carry else 2.4) * dpr
                room = (max_wx - cs["win_fx"]) if cs["dir"] > 0 else (cs["win_fx"] - min_wx)
                cs["moved"] = cs.get("moved", 0) + 1
                ease = min(1.0, 0.2 + cs["moved"] / 22.0, cs["ticks_left"] / 22.0, room / (base_px * 24.0))
                step_abs = base_px * max(0.15, ease)
                if room <= 0.5:
                    cs["ticks_left"] = 0
                    step_abs = 0.0
                elif step_abs >= room:
                    step_abs = room
                    cs["ticks_left"] = 1          # this is the last step: it lands on the edge
                step_px = step_abs * cs["dir"]
                new_wx = cs["win_fx"] + step_px
                if step_abs > 0.0:
                    new_wy = cs["win_y"]
                    if is_carry:
                        cs["phase"] = cs.get("phase", 0.0) + 0.22
                        bob_px = int(round(math.sin(cs["phase"]) * 10.0 * dpr))
                        new_wy = max(cs.get("vy", 0), min(cs.get("vy", 0) + cs.get("vh", 1080) - cs.get("win_h", 200), cs["win_y"] + bob_px))
                    if move_window_pos(cs["hwnd"], int(round(new_wx)), new_wy):
                        cs["win_fx"] = new_wx
                        cs["pet_fx"] += step_px / dpr
                        py = int(round(cs.get("pet_fy", self.y()) + (math.sin(cs.get("phase", 0.0)) * 10.0 if is_carry else 0.0)))
                        self.move(int(round(cs["pet_fx"])), py)
                        cs["ticks_left"] -= 1
                    else:
                        cs["ticks_left"] = 0
                if cs["ticks_left"] <= 0:
                    was_push = (cs.get("mode") == "push")
                    self._carry_state = None
                    self._wander_pause_ticks = random.randint(900, 2100)
                    if was_push and self.actions.get("push_end"):
                        self.set_action("push_end")
                    else:
                        if not was_push and not self._on_ground() and self.gravity_mode() == "normal":
                            self._start_hover()     # still up there on the jetpack
                        self.trigger_happy_reaction()
        elif self._perched_hwnd and not self.is_dragging and not self._nav_state and not getattr(self, "_is_peeking", False):
            if not win_interact_on:
                self._perched_hwnd = 0
            else:
                self._perched_check_tick += 1
                if self._perched_check_tick >= 12:
                    self._perched_check_tick = 0
                    self._ride_perch()              # backup for the move hook

        self._walk_was = self._walk_v
        if self._nav_state != "walking" or self.is_dragging or self.current_action_key not in WALK_SPEED:
            self._walk_v = 0.0                  # she starts from standing
        if self._trip is not None and not self.is_dragging:
            if not self._turning():
                self._step_trip()
                self._walk_v = WALK_SPEED.get(self.current_action_key, 0.0)
        elif self._nav_state and not self.is_dragging and self._nav_target:
            if (self._nav_state in JET_KEYS and not fly_on and not self._jet_free) or (
                self._nav_state == "walking" and not walk_on and not self._jet_free
            ):
                self._nav_state = None
                self._nav_target = None
                self._nav_focus_rect = None
                self._sit_nav = None
                self._put_down()
                return
            tx, ty = self._nav_target
            if self._nav_state == "jetpack_fly" and self.current_action_key == "jetpack_fly":
                dx = tx - self._nav_fx
                dy = ty - self._nav_fy
                dist = math.hypot(dx, dy)
                if dist <= 3.5:
                    self.move(tx, ty)
                    if self._sit_nav is not None and self._sit_nav.get("job") == "carry":
                        self._nav_state = self._nav_target = None       # she keeps the jetpack on for that
                        self._arrive_to_sit()
                        return
                    if self._sit_nav is not None or self._on_ground() or self.gravity_mode() == "anti":
                        self._nav_state = "jetpack_end"
                        self.set_action("jetpack_end")
                    else:                           # up in the air: she stays on the jetpack
                        rect = self._nav_focus_rect
                        self._start_hover(self._jet_free)
                        self._wander_pause_ticks = random.randint(900, 2100)
                        self._flush_action_queue()
                        if rect is not None:
                            self.focus_arrived.emit(rect)
                else:
                    self._fly_ticks += 1         # gathers speed, then eases off before she arrives
                    speed = min(JET_SPEED, max(1.2, dist * 0.04), 0.4 + self._fly_ticks * 0.08)
                    self._fly_v = (abs(dx) / dist * speed / JET_SPEED, -dy / dist * speed / JET_SPEED)
                    self._nav_fx += (dx / dist) * speed
                    self._nav_fy += (dy / dist) * speed
                    if abs(dx) > 4:
                        self._facing_left = dx < 0
                    self.move(int(round(self._nav_fx)), int(round(self._nav_fy)))
                if self.bubble.isVisible():
                    bx, by = self._calc_bubble_pos(self.bubble.width(), self.bubble.height())
                    self.bubble.move(bx, by)
            elif self._nav_state == "walking" and self.current_action_key in ("walk", "walk_slow", "ninja_run"):
                dx = tx - self._nav_fx
                top = WALK_SPEED[self._nav_walk_action]
                if abs(dx) <= max(0.5, self._walk_v):
                    self.move(tx, self.y())
                    rect = self._nav_focus_rect
                    self._nav_state = None
                    self._nav_target = None
                    self._nav_focus_rect = None
                    if self._sit_nav is not None:
                        self._arrive_to_sit()
                        return
                    if self._perched_hwnd and self._repin_perch():
                        return
                    screen_obj = self.screen() or QApplication.primaryScreen()
                    body_pad = int(round(200 * self.scale_factor))
                    near_left = bool(screen_obj and (tx + body_pad) <= screen_obj.availableGeometry().x() + 8)
                    near_right = bool(screen_obj and (tx + self.width() - body_pad) >= screen_obj.availableGeometry().x() + screen_obj.availableGeometry().width() - 8)
                    if (rect is None and (near_left or near_right) and self.actions.get("peek") and random.random() < 0.65
                            and self._can_hide("left" if near_left else "right")):
                        self.enter_peek_mode("left" if near_left else "right")
                    elif not self._flush_action_queue():
                        self.set_action("idle")
                    self._wander_pause_ticks = random.randint(900, 2100)
                    if rect is not None:
                        self.focus_arrived.emit(rect)
                else:
                    self._facing_left = dx < 0
                    if not self._turning():         # gathers speed, and slows down before she arrives
                        self._walk_v = min(top, self._walk_v + top / WALK_START, max(0.3, math.sqrt(2.0 * top / WALK_STOP * abs(dx))))
                    self._nav_fx += math.copysign(self._walk_v, dx)
                    self.move(int(round(self._nav_fx)), self.y())
                    if self.bubble.isVisible():
                        bx, by = self._calc_bubble_pos(self.bubble.width(), self.bubble.height())
                        self.bubble.move(bx, by)
        # Occasional wandering: mostly standing still (idle), occasionally strolling or flying to a focus spot
        elif not self._carry_state and not getattr(self, "_is_sleeping_anim", False) and not getattr(self, "_is_peeking", False) and self._air != "fall" and (fly_on if self._air or self._aloft() else walk_on or fly_on) and not self.is_dragging and (
                self._air or self.current_action_key in ("idle", "walk", "walk_slow", "ninja_run")):
            if self._rig is not None and self._rig.face is not None:
                self._wander_pause_ticks = max(self._wander_pause_ticks, 600)      # she stays while the user moves her face
            if self._wander_pause_ticks > 0:
                self._wander_pause_ticks -= 1
                if self.current_action_key in ("walk", "walk_slow", "ninja_run"):
                    self.set_action("idle")
                if self._wander_pause_ticks == 0:
                    screen_obj = self.screen() or QApplication.primaryScreen()
                    if screen_obj:
                        geom = screen_obj.availableGeometry()
                        bottom_y = self._ground_y(geom)
                        # Rarely, and only if the settings allow it: over to another screen
                        if self._roam():
                            pass
                        # Now and then go and sit on a window's top or bottom edge, like a cat
                        elif win_interact_on and random.random() < 0.2 and self.trigger_window_sit():
                            pass
                        # ...or just sit down on the ground for a bit, legs out in front
                        elif (self.y() >= bottom_y - 8 or self._aloft()) and random.random() < 0.15 and self.trigger_floor_sit():
                            pass
                        # Occasionally push/nudge active window if opt-in window_carry_enabled is on
                        elif win_interact_on and win_carry_on and random.random() < 0.18 and self.trigger_window_push():
                            pass
                        # If perched high up and flying is enabled, fly back down to bottom rest area
                        elif (fly_on and (self._air or self.y() < bottom_y - 140)
                              and random.random() < (0.25 if self.gravity_mode() == "anti" else 0.65)):
                            tx = max(geom.x() + 12, min(geom.x() + geom.width() - self.width() - 12, self.x() + random.randint(-120, 120)))
                            self.move_to_focus(tx, bottom_y, focus_rect=None)
                        else:
                            try:
                                from perception.window_tracker import get_foreground_window_info
                                from perception.focus_navigator import pick_focus_target
                                winfo = get_foreground_window_info()
                                wrect = None if winfo.get("is_self") else winfo.get("rect")
                                use_walk = (not fly_on) or (walk_on and random.random() < 0.65 and self.y() >= bottom_y - 30)
                                tx, ty, _ = pick_focus_target(wrect, geom.x(), geom.y(), geom.width(), geom.height(), self.width(), self.height(), current_y=self.y(), prefer_bottom_walk=use_walk)
                                if not walk_on and abs(ty - self.y()) < 140:
                                    # Only jetpack enabled: pick a vertical jump target
                                    ty = geom.y() + 40 if self.y() > geom.y() + geom.height() // 2 else bottom_y
                                self.move_to_focus(tx, ty, focus_rect=None)
                            except Exception:
                                self._wander_pause_ticks = random.randint(900, 1800)
            else:
                self._wander_pause_ticks = random.randint(900, 2100)
                if self.current_action_key in ("walk", "walk_slow", "ninja_run"):
                    self.set_action("idle")
        elif self.current_action_key in ("walk", "walk_slow", "ninja_run") and not self._nav_state:
            self.set_action("idle")

        now = time.perf_counter()
        dt = min(0.05, now - self.last_update_time)
        self.last_update_time = now
        self.time_counter += dt

        if self._before is not None:
            self._wait_for_pack(dt)
        elif act := self.actions.get(self.current_action_key):
            target_fps = act["base_fps"] * self.playback_speed_multiplier
            frame_duration = 1.0 / max(1.0, target_fps)
            self.frame_accumulator += dt

            while self.frame_accumulator >= frame_duration:
                self.frame_accumulator -= frame_duration
                self.current_frame += 1
                count = act["count"]
                if self._rig_active() and self.current_action_key != "idle":
                    # Rig-drawn action: its own length, counted in the pack's frame ticks
                    length = self._rig.action_length(self.current_action_key)
                    if length is not None:
                        count = max(1, int(round(length * target_fps)))
                if self.current_frame >= count:
                    if act["loop"]:
                        self.current_frame = 0
                    else:
                        self.current_frame = count - 1      # (what is shown until the next action, and fades out)
                        if self.current_action_key == "push_start":
                            if self._carry_state and self._carry_state.get("mode") == "push":
                                self._carry_state["stage"] = "loop"
                                self.set_action("push_loop" if self.actions.get("push_loop") else "walk")
                            else:
                                self.set_action("idle")
                            return
                        elif self.current_action_key == "push_end":
                            if not self._flush_action_queue():
                                self.set_action("idle")
                            return
                        if self.current_action_key == "sit_enter":
                            self.set_action("sit_loop")
                            return
                        elif self.current_action_key == "sit_exit":
                            self._finish_sit()
                            return
                        if self.current_action_key == "sleep_enter":
                            self.set_action("sleep_loop")
                            return
                        elif self.current_action_key == "sleep_wake":
                            self._is_sleeping_anim = False
                            if not self._flush_action_queue():
                                self.set_action("idle")
                            return
                        if self.current_action_key == "peek_enter":
                            self.set_action("peek")
                            return
                        elif self.current_action_key == "peek_exit":
                            self._finish_peek_exit()
                            return
                        if self.current_action_key == "jetpack_start" and self._nav_state == "jetpack_start":
                            self._nav_state = "jetpack_fly"
                            self._fly_ticks = 0
                            self.set_action("jetpack_fly")
                            return
                        elif self.current_action_key == "jetpack_end" and self._nav_state == "jetpack_end":
                            rect = self._nav_focus_rect
                            self._nav_state = None
                            self._nav_target = None
                            self._nav_focus_rect = None
                            if self._sit_nav is not None:
                                self._arrive_to_sit()
                                return
                            if not self._flush_action_queue():
                                self.set_action("idle")
                            self._wander_pause_ticks = random.randint(900, 2100)
                            if rect is not None:
                                self.focus_arrived.emit(rect)
                            return
                        if not self._flush_action_queue():
                            self.set_action("idle")
                        return

        # 60 FPS Physics (Breathing & Swing) — keep strictly steady when peeking or sleeping
        if getattr(self, "_is_peeking", False) or getattr(self, "_is_sleeping_anim", False) or self.current_action_key in ("peek_enter", "peek", "peek_exit", "sleep_enter", "sleep_loop", "sleep_wake"):
            self.scale_y_ease = 1.0
            self.scale_x_ease = 1.0
            self.target_tilt = 0.0
            self.tilt_angle = 0.0 if self._rig is None or abs(self.tilt_angle) < 0.05 else self.tilt_angle * 0.78
        elif not self.is_dragging and (self._rig_active() or (self.current_action_key == "idle" and "CropX" in self.actions.get("idle", {}).get("meta", {}))):
            # Live2D idle already breathes/sways inside the frames; don't stretch the whole sprite on top
            self.scale_y_ease = 1.0
            self.scale_x_ease = 1.0
            self.target_tilt = 0.0
        elif not self.is_dragging:
            breath = math.sin(self.time_counter * 3.5) * 0.018
            self.scale_y_ease = 1.0 + breath
            self.scale_x_ease = 1.0 - breath * 0.6
            self.target_tilt = math.sin(self.time_counter * 1.8) * 1.2
        else:
            if self._rig_active():
                # Real-time rig handles subtle hanging stretch internally; avoid double-thinning
                self.scale_y_ease = 1.0
                self.scale_x_ease = 1.0
            else:
                self.scale_y_ease = 1.015
                self.scale_x_ease = 0.985
            self.target_tilt = self._trail()

        squash = self._land_squash()
        if squash:
            self.scale_y_ease *= 1.0 - 0.10 * squash
            self.scale_x_ease *= 1.0 + 0.06 * squash

        self._sway_to_music(dt)

        if not (getattr(self, "_is_peeking", False) or self.current_action_key in ("peek_enter", "peek", "peek_exit")):
            if self.is_dragging or self._air == "fall" or self._held_k > 0.0:      # she hangs, and swings a little
                if self._air == "fall":
                    self.target_tilt = self._trail()
                n = max(1, math.ceil(dt * 120.0))
                for _ in range(n):
                    self._tilt_v += (121.0 * (self.target_tilt - self.tilt_angle) - 12.0 * self._tilt_v) * dt / n
                    self.tilt_angle += self._tilt_v * dt / n
            else:
                self._tilt_v = 0.0
                self.tilt_angle += (self.target_tilt - self.tilt_angle) * 0.22
        self._held_k = min(1.0, self._held_k + dt / 0.12) if self.is_dragging else max(0.0, self._held_k - dt / 0.4)

        if self.particles:
            self.particles = [p for p in self.particles if p.update()]

        self._step_rig(dt)
        self._ride_bubble()
        self._skip = not self._skip and self._standing_still()
        if not self._skip:
            self.update()

    def _standing_still(self) -> bool:
        """Nothing but her breathing to see: 30 pictures a second are enough for it, half the work."""
        now = time.perf_counter()
        if (self.current_action_key not in ("idle", "sit_loop", "sleep_loop", "peek") or self.is_dragging or self._nav_state or self._air
                or self._carry_state or self.particles or self._is_voice_listening or self._fade is not None or self._music_k > 0.01
                or self._held_k > 0.0 or abs(self.tilt_angle - self.target_tilt) > 0.3 or self._slide_now() != 0.0 or self._reaching()
                or now < self._speak_until or now - self._land_t < 0.5):
            self._still_key = None
            return False
        r = self._rig
        if self.touch.stroking or r is not None and hasattr(r, "touching") and r.touching():
            self._still_key = None
            return False
        key = (self.current_action_key, self._facing_left, self.pos(), self.scale_factor,
               *((r.mood, r.expression, r.headwear, r.scarf, r.sit_style, r.talk_level, r.carried) if r is not None else ()))
        if key != self._still_key or r is not None and (r.face is not None or r.pat_amt > 0.01 or r._turn_u < 1.0):
            self._still_key, self._still_since = key, now       # something has just changed: that is shown in full
        return now - self._still_since > 0.8 and not (r is not None and r.lively())      # (a blink, a glance)

    def _sway_to_music(self, dt: float):
        """Standing about while music plays she goes with its beat; the live drawing does it with head and body."""
        now = time.perf_counter()
        beat = self.music_beat() if self.current_action_key == "idle" and not self._is_peeking and not self.is_dragging and not self._is_moving_nav() else None
        if beat is not None and (now - beat.at > 3.0 or self.face_capture.on):
            beat = None
        self._music_k += ((1.0 if beat else 0.0) - self._music_k) * min(1.0, dt * 2.5)
        if beat is not None:
            turn = beat.count(now) % 2 + beat.phase(now)
            if self._music_k < 0.05:
                self._music_turn, self._music_beat_s = turn, beat.period
            else:                               # another tempo: she gets there gradually, never backwards
                self._music_beat_s += (beat.period - self._music_beat_s) * min(1.0, dt * 2.0)
                step, off = dt / self._music_beat_s, (turn - self._music_turn + 1.0) % 2.0 - 1.0
                self._music_turn = (self._music_turn + max(0.5 * step, min(1.5 * step, off))) % 2.0
        elif self._music_k > 0.01:
            self._music_turn = (self._music_turn + dt / self._music_beat_s) % 2.0
        live = self._rig_active()
        if self._rig is not None:
            self._rig.music = (self._music_k, self._music_turn, self._music_beat_s) if live and self._music_k > 0.01 else None
        if self._music_k <= 0.01:
            return
        if not live:
            dip = self._music_k * (0.5 + 0.5 * math.cos(2 * math.pi * self._music_turn))        # lowest on the beat
            self.scale_y_ease *= 1.0 - 0.022 * dip
            self.scale_x_ease *= 1.0 + 0.012 * dip
            self.target_tilt = 2.2 * self._music_k * math.cos(math.pi * self._music_turn)
        self._note_wait -= dt
        if self._note_wait <= 0 and beat is not None:
            self._note_wait = random.uniform(2.5, 5.0)
            p = FloatingParticle(self.width() * random.choice((0.3, 0.7)), self.height() * 0.3)
            p.char, p.vy = random.choice("♪♫"), p.vy * 0.5
            self.particles.append(p)

    def set_voice_listening(self, active: bool):
        self._is_voice_listening = bool(active)
        self.update()

    def _on_right_long_press(self):
        self._right_long_pressed = True
        self.voice_input_start.emit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global_pos = event.globalPosition().toPoint()
            self.touch.end()
            self._moved_while_pressed = False
            self.is_dragging = True
            if self._nav_state == "jetpack_fly" and self.gravity_mode() == "normal":
                self._air = "hover"             # a click in mid-flight: she stops there
            self._nav_state = None
            self._nav_target = None
            self._nav_focus_rect = None
            self._perched_hwnd = 0
            self._carry_state = None
            self._sit_nav = None
            hold = QPointF(event.globalPosition().toPoint() - self.frameGeometry().topLeft())
            if abs(self.tilt_angle) > 3.0 and not self._is_peeking:     # caught in the air, still swinging: by
                hold = self._swing().inverted()[0].map(hold)            # that bit of her, in the same picture
                self.move(event.globalPosition().toPoint() - hold.toPoint())
                self._held_k = 1.0
            self._drag_pos = hold.toPoint()
            self.last_global_pos = event.globalPosition().toPoint()
            self._drag_v, self._drag_seen = (0.0, 0.0), []
            self._throw, self._fall_v = None, 0.0
            self._press_rig_idle = self._rig_active()
            # Real-time idle: only start dangling once the mouse actually drags, so a click can be a head pat.
            # Asleep: being picked up does not wake her (a click still does, on release).
            if (not getattr(self, "_is_peeking", False) and not self._press_rig_idle
                    and not getattr(self, "_is_sleeping_anim", False)):
                self.set_action("dangling")
            event.accept()
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.cycle_next_outfit()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._right_long_pressed = False
            self._right_press_timer.start(350)
            event.accept()

    def mouseMoveEvent(self, event):
        if self.is_dragging:
            curr_pos = event.globalPosition().toPoint()
            if not getattr(self, "_moved_while_pressed", False):
                press_pos = getattr(self, "_press_global_pos", curr_pos)
                if (curr_pos - press_pos).manhattanLength() > 6:
                    self._moved_while_pressed = True
                    self._sit_state = None          # picked up off the window edge
                    self._air = None                # or out of the air
                    if getattr(self, "_is_sleeping_anim", False):
                        # Dragged while asleep: she sleeps on; the rig lets her limbs dangle
                        if self._rig is not None and self.current_action_key in ("sleep_enter", "sleep_loop"):
                            self._rig.carried = True
                    elif getattr(self, "_press_rig_idle", False) and not getattr(self, "_is_peeking", False):
                        self.set_action("dangling")
                    if getattr(self, "_is_peeking", False):
                        self._peek_timer.stop()
                        if self._top is not None:
                            self._taken_down(curr_pos.x() - press_pos.x())
                        else:                       # the window goes to where her body is drawn, so she stays under the mouse
                            shift_x = int(round(self._body_off()))
                            self._keep_picture()    # (the part of her behind the edge comes back into sight)
                            self._move_under(self.x() + shift_x)
                            self._drag_pos = QPoint(self._drag_pos.x() - shift_x, self._drag_pos.y())
                        self._is_peeking = False
                        if ("sleep", None) in self._action_queue:
                            self._flush_action_queue()
                        else:
                            self.set_action("dangling")
            self.last_global_pos = curr_pos
            self.move(curr_pos - self._drag_pos)
            self._show_bar()

            # Move bubble alongside in real time
            if self.bubble.isVisible():
                bx, by = self._calc_bubble_pos(self.bubble.width(), self.bubble.height())
                self.bubble.move(bx, by)
            if hasattr(self, 'interaction_dialog') and self.interaction_dialog.isVisible():
                dw = self.interaction_dialog.width()
                dh = self.interaction_dialog.height()
                self.interaction_dialog.move(self.x() - dw + 45, self.y() - dh - 10)
            event.accept()
        elif event.buttons() == Qt.MouseButton.NoButton:
            self.touch.moved(event.position(), event.globalPosition())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._double_click:
            self._double_click = False          # the second time: she was not picked up
            event.accept()
        elif event.button() == Qt.MouseButton.LeftButton:
            clicked = self.touch.on and not getattr(self, "_moved_while_pressed", False)
            self.is_dragging = False
            self._show_bar()                    # (gone)
            if self._rig is not None:
                self._rig.carried = False
            if getattr(self, "_is_sleeping_anim", False):
                if not getattr(self, "_moved_while_pressed", False):
                    self.wake_from_sleep_animation()
                    self.wake_from_sleep.emit()
                event.accept()
                return
            if getattr(self, "_is_peeking", False):
                if not getattr(self, "_moved_while_pressed", False):
                    if self.current_action_key != "peek_exit":
                        self._click_out()
                event.accept()
                return
            if getattr(self, "_press_rig_idle", False) and not getattr(self, "_moved_while_pressed", False):
                self._press_rig_idle = False
                if clicked:
                    self.touch.click(event.position())
                elif self._rig is not None and self._rig_hit_head(event.position()):
                    self._rig.pat()
                event.accept()
                return
            self._press_rig_idle = False
            hold = self._hold_here(fresh=True)
            if hold is not None:
                self._take_hold(hold)
            else:
                self._let_go()
            # Save pet desktop coordinates on drag end
            self.config_mgr.save({
                "pet_pos_x": self.x(),
                "pet_pos_y": self.y()
            })
            if clicked and not self._is_peeking:
                self.touch.click(event.position())
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._right_press_timer.stop()
            if self._right_long_pressed:
                self._right_long_pressed = False
                self.voice_input_stop.emit()
            else:
                self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseDoubleClickEvent(self, event):
        self._double_click = event.button() == Qt.MouseButton.LeftButton
        self._back_in()
        if not (self._double_click and self.touch.on and not self._is_sleeping_anim and not self._is_peeking
                and self.touch.double(event.position())):
            self.trigger_happy_reaction(event.position().x(), event.position().y())
        event.accept()

    def wheelEvent(self, event):
        self.cycle_next_outfit()
        event.accept()

    def _show_context_menu(self, global_pos: QPoint):
        menu = QMenu(self)
        menu.setStyleSheet(styled("""
            QMenu {
                background-color: #2b2b36;
                color: #e0e0e0;
                border: 1px solid #4a4a5a;
                border-radius: 8px;
                padding: 4px;
                font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;
                font-size: 13px;
            }
            QMenu::item {
                padding: 6px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #ff4e88;
                color: #ffffff;
            }
            QMenu::separator {
                height: 1px;
                background-color: #4a4a5a;
                margin: 4px 8px;
            }
        """))

        play_menu = pet_menu.begin(menu, self)
        if self._rig_handles("wave"):
            pose_menu = play_menu.addMenu(tr("摆个动作"))
            for k in GESTURE_KEYS:
                if not self._rig_handles(k):
                    continue
                if k == PROP_KEYS[0]:
                    pose_menu = play_menu.addMenu(tr("拿点东西"))
                a = QAction(tr(ACTION_DEFS[k]["title"]), self)
                a.triggered.connect(lambda _checked=False, k=k: self.request_pose(k))
                pose_menu.addAction(a)
            if self._rig_handles("sit_loop"):
                pose_menu = play_menu.addMenu(tr("坐下"))
                for st, title in (("floor", tr("伸腿坐着")), ("floor_laptop", tr("玩电脑")), ("floor_hug", tr("抱膝坐着"))):
                    a = QAction(title, self)
                    a.triggered.connect(lambda _checked=False, st=st: self.request_pose(st))
                    pose_menu.addAction(a)

        a = QAction(tr("降落") if self.is_flying() else tr("起飞"), self)
        a.triggered.connect(lambda _checked=False, up=not self.is_flying(): self.request_flight(up))
        play_menu.addAction(a)
        self.add_screen_entries(play_menu)
        if self._rig is not None:
            self.face_capture.fill(play_menu)
        if bool(self.config_mgr.get("dev_desktop_agent_enabled", False)):
            self._add_window_entries(play_menu)

        if self._rig is not None and "O:scarf" in self._rig.gest:
            wear_menu = menu.addMenu(tr("装扮"))
            cur = str(self.config_mgr.get("pet_headwear", "") or "")
            for k, title in HEADWEAR_TITLES.items():
                a = QAction(tr(title), self)
                a.setCheckable(True)
                a.setChecked(k == cur)
                a.triggered.connect(lambda _checked=False, k=k: self.set_outfit(headwear=k))
                wear_menu.addAction(a)
            wear_menu.addSeparator()
            a = QAction(tr("围巾"), self)
            a.setCheckable(True)
            a.setChecked(bool(self.config_mgr.get("pet_scarf", False)))
            a.triggered.connect(lambda checked=False: self.set_outfit(scarf=checked))
            wear_menu.addAction(a)
            wear_menu.addSeparator()
            a = QAction(tr("调色盘…"), self)
            a.triggered.connect(lambda _checked=False: self.open_palette())
            wear_menu.addAction(a)

        pet_menu.end(menu, self)
        menu.exec(global_pos)

    def _add_window_entries(self, menu):
        """What she can do with the user's windows, in 互动."""
        menu.addSeparator()
        act_carry = QAction(tr("扛着窗口跑一段"), self)
        act_carry.triggered.connect(lambda: self.trigger_window_carry(announce=True))
        menu.addAction(act_carry)

        act_push = QAction(tr("推一下当前窗口"), self)
        act_push.triggered.connect(lambda: self.trigger_window_push(announce=True))
        menu.addAction(act_push)

        act_sit = QAction(tr("去窗口边上坐着"), self)
        act_sit.triggered.connect(lambda: self.trigger_window_sit(announce=True))
        menu.addAction(act_sit)

        act_restore = QAction(tr("恢复被移动的窗口原位"), self)
        act_restore.triggered.connect(lambda: self.dev_action_requested.emit("restore_windows"))
        menu.addAction(act_restore)

        menu.addSeparator()
        stopped = bool(self.switch_states().get("stopped"))
        act_abort = QAction(tr("恢复桌面操作") if stopped else tr("紧急停止"), self)
        act_abort.triggered.connect(lambda: self.dev_action_requested.emit("resume" if stopped else "abort_all"))
        menu.addAction(act_abort)

    def paintEvent(self, event):
        act = self.actions.get(self.current_action_key)
        if not act:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        try:
            self._paint_now(painter)
            self._paint_overlays(painter)
        finally:
            # Not left to Python: while anything still refers to the painter it is at work on her window, and
            # when the window is deleted first the program goes down (the tests did, all in one process)
            painter.end()

    def _paint_now(self, painter):
        """Her, or two pictures of her fading over."""
        if self._fade is not None:
            old, was_at, since = self._fade
            now = time.perf_counter()
            if since is None:                       # it begins when it is seen: loading a pack takes a while
                since = now
                self._fade = (old, was_at, since)
            u = (now - since) / FADE_SEC
            if u < 1.0:
                k = max(0.0, u * u * (3.0 - 2.0 * u))

                def share(p):                       # (Plus with an opacity would not add up to a solid picture)
                    self._paint_her(p)
                    p.setClipping(False)
                    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                    p.fillRect(QRectF(0, 0, self.width() + 1, self.height() + 1), QColor(0, 0, 0, round(255 * k)))
                new = self._layer(share)
                painter.save()
                painter.setOpacity(1.0 - round(255 * k) / 255)     # the old one goes along with her body
                painter.drawPixmap(QPointF(self._body_off() + self._slide_now() - was_at, 0.0), old)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)    # (together solid)
                painter.setOpacity(1.0)
                painter.drawPixmap(QPointF(0.0, 0.0), new)
                painter.restore()
                return
            self._fade = None
        self._paint_her(painter)

    def _her_transform(self) -> QTransform:
        """Mirrored, tilted and moved, as she is drawn now."""
        cx, cy = self.width() / 2.0, self.height() - 15.0
        t = QTransform()
        t.translate(cx, cy)
        t.scale((-1.0 if self._facing_left else 1.0) * self.scale_x_ease, self.scale_y_ease)
        t.translate(-cx, -cy)
        return t * self._swing() * QTransform.fromTranslate(self._slide_now() + self._shift_now() + self._tucked() + self._gaze_offset_x,
                                                            self._gaze_offset_y) * self._top_transform()

    def _paint_her(self, painter):
        act, frame = self._before or (self.actions[self.current_action_key], self.current_frame)
        use_rig = self._rig_active()
        clip = self._peek_clip(use_rig)
        if clip is not None:                    # Peeking: the body slides past the edge of the screen or window
            painter.setClipRect(clip)

        transform = self._her_transform()
        painter.setTransform(transform)

        if use_rig:
            rig_tf = self._rig_transform()
            self._rig.prepare(RIG_TO_LOGICAL * self.scale_factor * (self.devicePixelRatioF() or 1.0), wait=False)
            # The mirror below and the rig's left/right eye colours must come from the same flag:
            # _facing_left can change between the 60 fps step and this paint (mouse, navigation)
            self._rig.facing_left = self._facing_left
            self._rig.paint(painter, rig_tf * transform)
            painter.resetTransform()
            return

        if not act["frames"]:
            self._ensure_action_loaded(self.current_action_key)
            if not act["frames"]:
                painter.resetTransform()
                return
        crop_x, crop_y, crop_w, crop_h = act["crop"]
        sf = self.scale_factor
        frames = act["frames"]
        frames.fit(crop_w * sf * (self.devicePixelRatioF() or 1.0) / frames.cell[0])
        frames.paint(painter, int(frame), QRectF(15 + crop_x * sf, 15 + crop_y * sf, crop_w * sf, crop_h * sf))
        painter.resetTransform()

    def _paint_overlays(self, painter):
        for p in self.particles:
            p.paint(painter)

        if self._is_voice_listening:
            draw_listening_mic(painter, self._mic_x(), self.time_counter)

    def showEvent(self, event):
        super().showEvent(event)
        from ui.macos_window import apply_macos_always_on_top
        apply_macos_always_on_top(self)
        if sys.platform != "darwin":
            self.raise_()
