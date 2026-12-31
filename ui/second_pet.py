"""A second pet beside the main one, in the same process: another window with a name and a look of its own.

`SecondPet` is the dynamic widget (gravity, jetpack, screens, dragging, sitting ...) with its own place and
colours, or with a picture of the user's instead of the drawn character. She has a character of her own
(brain/pet_duo.py) that also sets how she breathes. She does not look at the screen, has no voice and does not
touch windows.
`SecondPetKeeper` belongs to the controller: it brings her when the settings want her, keeps lock, sleep and
hiding the same for both, carries out what brain/pet_chat.py decides that the two do together, says her part of
what the AI wrote for the main pet, and lets her answer when the user speaks to her."""
from __future__ import annotations

import gc
import math
import os
import random
import threading
import time

from PyQt6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QImage, QPainter, QPixmap, QTransform
from PyQt6.QtWidgets import QMenu

from app_paths import USER_DATA_DIR
from brain import pet_duo
from brain.activity_log import is_private, last_input_idle_seconds, shows_keys
from brain.emotions import split_emotion
from brain.pet_chat import Seen, Together, day_part, reading_time
from brain.pet_duo import NAME
from brain.user_profile import without_secrets
from lang import styled, tr
from perception.window_tracker import front_window_info
from ui import companion, screens, touch
from ui.dynamic_pet_widget import DynamicDesktopPetWidget

PICTURES = os.path.join(USER_DATA_DIR, "second_pet")       # the user's own pictures for her
BODY = 0.36                     # of the widget's width is her body
HOP_SEC, HOP_FAR = 0.34, 1.3    # one hop, and how many bodies wide it is
NOBODY = 300.0                  # seconds without input: nobody is there to see them
LATE = 25.0                     # s: what she has to say to the main pet's line is no longer worth it
SCRIPT_GAP = 600.0              # s between two talks written by the AI, at least
SCRIPT_FOR = 900.0              # s one is good for
SMALLEST, LARGEST = 50, 150     # % of the main pet

# What she keeps for herself in the settings, and what is not for her
OWN = {"pet_pos_x": "second_pet_x", "pet_pos_y": "second_pet_y", "pet_palette": "second_pet_palette", "pet_name": "second_pet_name"}
FIXED = {"dynamic_idle_style": "live2d_rt", "pet_headwear": "", "pet_scarf": False, "dev_desktop_agent_enabled": False,
         "window_interaction_enabled": False, "window_carry_enabled": False}

MENU_QSS = """
QMenu { background-color: #2b2b36; color: #e0e0e0; border: 1px solid #4a4a5a; border-radius: 8px; padding: 4px;
        font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 13px; }
QMenu::item { padding: 6px 20px; border-radius: 4px; }
QMenu::item:selected { background-color: #ff4e88; color: #ffffff; }
QMenu::separator { height: 1px; background-color: #4a4a5a; margin: 4px 8px; }
"""


class SecondConfig:
    """The settings as the second pet sees them: her own place, colours and name, the rest shared."""

    def __init__(self, main):
        self._main = main

    def get(self, key, default=None):
        return FIXED[key] if key in FIXED else self._main.get(OWN.get(key, key), default)

    def save(self, new=None):
        return self._main.save({OWN.get(k, k): v for k, v in (new or {}).items() if k not in FIXED})

    def __getattr__(self, name):
        return getattr(self._main, name)


class SecondPet(DynamicDesktopPetWidget):
    _picture = None                 # QImage, if she wears the user's picture
    _drawn = None                   # (size, that picture in the size of the screen)
    _hop = None                     # (from x, y, to x, how many hops, since when)

    def __init__(self, config_mgr):
        self.phase = random.Random().uniform(3.0, 40.0)  # never in step with the main pet
        super().__init__(config_mgr=SecondConfig(config_mgr))
        self.set_name()
        self.set_character()

    def set_name(self):
        name = str(self.config_mgr.get("pet_name", "") or "").strip() or tr(NAME)
        self.bubble.name = name
        self.bubble.apply_style_settings()
        self.setWindowTitle(name)
        self.interaction_dialog.set_name(name)

    def set_character(self):
        """How fast and how much she breathes, sways and blinks."""
        c = pet_duo.character(self.config_mgr)
        self.pace, self.depth = c.pace, c.depth
        if self._rig is not None:
            self._rig.pace, self._rig.depth, self._rig.phase = self.pace, self.depth, self.phase

    # ---- the user's picture instead of the drawn character ----
    def _load_rig(self):
        self._picture = self._drawn = None
        name = str(self.config_mgr.get("second_pet_picture", "") or "")
        if self.config_mgr.get("second_pet_look", "rig") == "picture" and name:
            img = QImage(os.path.join(PICTURES, os.path.basename(name)))
            if not img.isNull():
                self._picture, self._rig = img, None
                return
        super()._load_rig()
        self.set_character()

    def _rig_handles(self, key: str) -> bool:
        self._sleep_curled = False              # asleep curled up there is only the main character, in her colours
        return super()._rig_handles(key)

    def _ensure_action_loaded(self, key: str, later: bool = False) -> bool:
        if self._picture is not None:
            return key in self.actions          # the main character's frames are not hers
        return super()._ensure_action_loaded(key, later)

    def _picture_size(self):
        """In Qt's pixels: as high as the character, unless it is a very wide picture."""
        w, h = max(1, self._picture.width()), max(1, self._picture.height())
        k = min(301.0 * self.scale_factor / h, 0.8 * self.width() / w)
        return w * k, h * k

    def body(self) -> float:
        """How wide she is."""
        return BODY * self.width() if self._picture is None else max(0.2 * self.width(), self._picture_size()[0])

    def _bubble_anchor(self):
        head, body = super()._bubble_anchor()
        if self._picture is not None:
            wide, top = round(self.body()), round(self._soles() - self._picture_size()[1])
            head = QPoint(head.x(), self.y() + top)
            body = QRect(self.x() + (self.width() - wide) // 2, head.y(), wide, round(self._soles()) - top)
        return head, body

    def touch_voice(self) -> str:
        return str(self.config_mgr.get("second_pet_character", "") or pet_duo.DEFAULT_CHARACTER)

    def touch_part(self, widget_pos) -> str:
        if self._picture is None:
            return super().touch_part(widget_pos)
        return touch.by_height(widget_pos.y(), self._soles() - self._picture_size()[1], self._soles())

    def _pose(self):
        """(up, turned by, wider, higher) for the picture, from what she is doing."""
        t, key, sf = self.time_counter * self.pace + self.phase, self.current_action_key, self.scale_factor
        if self.is_dragging or self._is_sleeping_anim:
            return 0.0, 0.0, 1.0, 1.0 + (0.012 * self.depth * math.sin(t * 1.4) if self._is_sleeping_anim else 0.0)
        side = -1.0 if self._facing_left else 1.0
        if self._nav_state == "walking":
            fast = 15.0 if key == "ninja_run" else 8.0
            return abs(math.sin(t * fast)) * 7 * sf, side * 3.0 + 3.0 * math.sin(t * fast), 1.0, 1.0
        if self._nav_state or self._air == "hover":
            return 6 * sf * math.sin(t * 3.0), side * 12.0 * self._fly_v[0], 1.0, 1.0
        if key == "happy":
            return abs(math.sin(t * 7.0)) * 26 * sf, 0.0, 1.0, 1.0
        if key == "shocked":
            return 0.0, 3.0 * math.sin(t * 40.0), 1.0, 1.0
        breath = 0.014 * self.depth * math.sin(t * 2.6)
        return 0.0, 0.0, 1.0 - 0.5 * breath, 1.0 + breath

    def paintEvent(self, event):
        if self._picture is None:
            super().paintEvent(event)
            return
        w, h = self._picture_size()
        dpr = self.devicePixelRatioF() or 1.0
        size = (max(1, round(w * dpr)), max(1, round(h * dpr)))
        if self._drawn is None or self._drawn[0] != size:
            self._drawn = size, QPixmap.fromImage(self._picture.scaled(
                *size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation))
        up, turned, wider, higher = self._pose()
        squash = self._land_squash()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        tf = QTransform()
        tf.translate(self.width() / 2, self._soles() - up)
        tf.rotate(turned)
        tf.scale(wider * (1 + 0.06 * squash), higher * (1 - 0.10 * squash))
        p.setTransform(tf * self._swing())
        p.drawPixmap(QRectF(-w / 2, -h, w, h), self._drawn[1], QRectF(self._drawn[1].rect()))
        p.resetTransform()
        if self._is_sleeping_anim:
            p.setPen(QColor("#8fa8ff"))
            for i in range(3):
                k = (self.time_counter * 0.35 + i / 3) % 1.0
                p.setOpacity(math.sin(math.pi * k))
                p.setFont(QFont("Segoe UI", int(9 + 9 * k), QFont.Weight.Bold))
                p.drawText(int(self.width() / 2 + w * (0.25 + 0.2 * k)), int(self._soles() - h * (0.95 + 0.12 * k) + 10), "z")
            p.setOpacity(1.0)
        self._paint_overlays(p)
        p.end()

    def _as_seen(self) -> QPixmap:
        return super()._as_seen() if self._picture is None else self.grab()

    def _standing_still(self) -> bool:
        """For her also while she speaks or makes a gesture: 30 pictures a second, unless she moves about."""
        return not (self.is_dragging or self._nav_state or self._air or self._hop or self.particles or self.touch.stroking
                    or self._held_k > 0.0 or self._slide_now() != 0.0)

    # ---- what is different from the main pet ----
    def _on_right_long_press(self):
        pass                                    # no voice input: releasing the button opens the menu

    def reopen_last_bubble(self):
        """Her bubble clicked, or 「和她说话」: a box for words to her."""
        self.bubble.hide()
        self.interaction_dialog.open_for_critique(self.last_critique_text or "嗯？找我呀？", self._dialog_from())

    def cycle_next_outfit(self):
        if self._picture is None:
            super().cycle_next_outfit()
        else:
            self.trigger_happy_reaction()

    def greet(self, gesture: str = "wave") -> bool:
        """A drawn gesture, or a hop on the spot if she has none."""
        if self.trigger_gesture(gesture):
            return True
        if self._picture is None or self._nav_state or self._is_sleeping_anim or self.is_dragging:
            return False
        self.set_action("happy")
        return True

    def _can_hide(self, side: str) -> bool:
        return self._picture is None and super()._can_hide(side)       # (a picture cannot hold on to the edge)

    # ---- beside the main pet ----
    def move_to_focus(self, *where, **how):
        if not self._hop:
            super().move_to_focus(*where, **how)

    def request_pose(self, key: str) -> bool:
        """Also "visit", from her menu: like the poses it waits until she has got up, woken up or landed."""
        busy = self._sit_state is not None or self._is_sleeping_anim or self._is_peeking or self._is_moving_nav() or self._air
        return self.visit(asked=True) if key == "visit" and not busy else super().request_pose(key)

    def visit(self, asked: bool = False) -> bool:
        """She goes and stands beside the main pet. asked: the user wants it, also with walking switched off."""
        others = self.company()
        if not others or self._hop:
            return False
        scrs, c = screens.now(), others[0].center()
        there = screens.at(scrs, c.x(), c.y())
        if there is not None and there.key != self._here(scrs).key:
            return self.send_to_screen(there.key) if asked else self.travel(there.key)
        x, up = self.beside(others[0]), others[0].center().y() - self._bubble_anchor()[1].center().y()
        if x is None:
            return False
        if self._aloft() and abs(up) > 12:
            self.move_to_focus(x, self.y() + up, fly=True, free=asked)
        elif self.config_mgr.move_modes()[0] or self._air == "hover":
            self.move_to_focus(x, self.y() if self._aloft() else self._ground_y(), free=asked)
        else:
            return asked and self.hop_to(x)
        return self._is_moving_nav()

    def hop_to(self, x: int) -> bool:
        """Little hops to the side: to make room, also when walking is switched off."""
        if (self._hop or self.is_dragging or self._nav_state or self._air or self._is_peeking or self._is_sleeping_anim
                or self._sit_state is not None or x == self.x()):
            return False
        n = max(1, math.ceil(abs(x - self.x()) / (HOP_FAR * max(1.0, self.body()))))
        self._hop = self.x(), self.y(), x, n, time.perf_counter()
        self._facing_left = x < self.x()
        self._wander_pause_ticks = max(self._wander_pause_ticks, 600)
        if self.current_action_key != "idle":
            self.set_action("idle")
        return True

    def _standing_y(self) -> int:
        return self._hop[1] if self._hop else self.y()

    def _go_with_ground(self, by: int):
        if self._hop:
            self._hop = self._hop[0], self._hop[1] + by, *self._hop[2:]
        else:
            super()._go_with_ground(by)

    def _step_gravity(self, fly_on: bool):
        if self._hop is None:
            super()._step_gravity(fly_on)
            return
        self._air_t = now = time.perf_counter()
        x0, y0, x1, n, since = self._hop
        k = (now - since) / HOP_SEC
        if self.is_dragging or self._is_sleeping_anim or k >= n:
            self._hop = None
            if not self.is_dragging:
                self.move(x1, y0)
                self._land_t = now
                self._remember_place()
        else:
            part = k % 1.0
            self.move(round(x0 + (x1 - x0) * k / n), round(y0 - 0.5 * self.body() * 4 * part * (1 - part)))
        self._bubble_follow()

    # ---- her menu ----
    def _show_context_menu(self, global_pos: QPoint):
        menu = QMenu(self)
        menu.setStyleSheet(styled(MENU_QSS))

        def add(title, slot):
            a = QAction(title, self)
            a.triggered.connect(lambda _checked=False: slot())
            menu.addAction(a)
        add(tr("和她说话…"), self.reopen_last_bubble)
        if not self._move_locked:
            add(tr("去她旁边"), lambda: self.request_pose("visit"))
        self.add_screen_entries(menu)
        if self._rig is not None:
            add(tr("换颜色…"), self.open_palette)
        add(tr("设置中心"), self.open_settings.emit)
        menu.addSeparator()
        add(tr("让她先回去"), lambda: self.dev_action_requested.emit("go_home"))
        add(tr("退出程序"), self.quit_app.emit)
        menu.exec(global_pos)

    def leave(self):
        """She is taken away for good."""
        for t in (self.physics_timer, self.eviction_timer, self._peek_timer, self._right_press_timer,
                  self._curious_reset_timer, self._thinking_safety_timer):
            t.stop()
        self.company = self.speech = lambda: ()
        for w in (getattr(self, "_palette_dialog", None), self.bubble, self.interaction_dialog, self):
            if w is not None:
                w.hide()
                w.close()
                w.deleteLater()


class SecondPetKeeper(QObject):
    TICK_MS = 400
    _answered = pyqtSignal(int, str)    # which question, her words
    _written = pyqtSignal(object)

    def __init__(self, controller):
        super().__init__(controller)
        self.c, self.cfg = controller, controller.config_mgr
        self.pet = self.rules = None
        self._watched = None                # the main widget whose hiding and resizing is followed at once
        self._look = self._style = None
        self._asleep = False
        self._at = {}                       # where both were a moment ago
        self._said = self._kept = None      # what the main pet says in a talk, and her own last words
        self.partner = pet_duo.Partner(self.cfg)
        if getattr(controller, "engine", None) is not None:
            controller.engine.partner = self.partner
        self._next = []                     # (who, emotion, words): one answering the other, in this order
        self._turn = 0.0, 0.0               # the first of them: not before, not after
        self._caught = False                # it began with a whisper the main pet has heard
        self._choices = []                  # the quick replies to the main pet's line; they stay while the two go on
        self._speaks_until = 0.0            # her own bubble is being read
        self._asking, self._asked = "", 0       # the user's words she is thinking about, and how many times they asked
        self._writing = self._secret = False
        self._script_at = -SCRIPT_GAP
        self._answered.connect(self._on_answer)
        self._written.connect(self._on_script)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        controller.settings_win.settings_applied.connect(self.tick)
        QTimer.singleShot(0, self.tick)

    # ---- coming and going ----
    def tick(self):
        if not self.cfg.get("second_pet_enabled", False):
            self.close()
            return
        if not self.timer.isActive():
            self.timer.start(self.TICK_MS)
        main = self.c.pet
        if main is None:
            return
        if self._watched is not main:
            self._watched, self._said = main, None
            main.company = lambda: self._body(self.pet)     # neither bubble covers the other's face, or words
            main.speech = lambda: self._words_of(self.pet)
            main.installEventFilter(self)
        if self.pet is not None and self._look != self._wanted_look():
            self._leave()
        if self.pet is None:
            if not main.isVisible():
                return                      # nothing is loaded before there is something to see
            self._arrive(main)
        self._keep_up(main)
        self.partner.here = self._may_speak(main)
        if self.pet.isVisible():
            quiet, *rest = self._state(main)
            self._do(self.rules.step(*self._both(), quiet, *rest))
            if not quiet:
                self._have_a_talk_written()
        self._say_next()
        self._give_back(main)

    def close(self):
        self.timer.stop()
        self.partner.here, self._next = False, []
        self._leave()

    def _wanted_look(self):
        return self.cfg.get("second_pet_look", "rig"), self.cfg.get("second_pet_picture", "")

    def _arrive(self, main):
        self._look = self._wanted_look()
        self._asleep, self._at, self._style = False, {}, None
        p = self.pet = SecondPet(self.cfg)
        p.company = lambda: self._body(self.c.pet)
        p.speech = lambda: self._words_of(self.c.pet)
        touch.listen(self.c, p)
        p.open_settings.connect(self.c.show_settings)
        p.quit_app.connect(self.c.quit)
        p.user_replied.connect(self._written_to_her)
        p.dev_action_requested.connect(lambda what: QTimer.singleShot(0, self._go_home) if what == "go_home" else None)
        p.wake_from_sleep.connect(lambda: self.c.set_sleep_mode(False) if self.c._is_sleeping else None)
        self._same_size(main)
        if self.cfg.get("second_pet_x") is None:            # her first time: beside the main pet, on the ground
            here, x = main._here(screens.now()), p.beside(main._bubble_anchor()[1], 1.4)
            if x is not None:
                p.move(x, p._ground_y(QRect(*here.avail)))
        self.rules = Together(time.monotonic, disturbs=self._in_the_way)
        p.show()

    def _leave(self):
        if self.pet is None:
            return
        self._do([("hush",)])
        p, self.pet, self.rules = self.pet, None, None
        p.leave()
        del p
        gc.collect()

    def _go_home(self):
        """「让她先回去」: the same switch as in the settings."""
        self.cfg.save({"second_pet_enabled": False})
        self._show_in_settings()
        self.close()

    def _show_in_settings(self):
        """What was changed in her menu, on the settings page that is perhaps open."""
        win = self.c.settings_win
        card, loaded = getattr(win, "card_second", None), getattr(win, "_as_loaded", None)
        if card is not None and loaded:
            card.load(self.cfg)
            loaded.update(card.values())

    # ---- the same for both ----
    def eventFilter(self, o, e):
        if o is self._watched and e.type() in (QEvent.Type.Hide, QEvent.Type.Show, QEvent.Type.Resize) and self.pet is not None:
            QTimer.singleShot(0, self._follow)
        return False

    def _follow(self):
        if self.pet is not None and self.c.pet is not None:
            self._keep_up(self.c.pet)

    def _same_size(self, main):
        height = round(main.scale_factor * 380) if hasattr(main, "scale_factor") else int(main.target_height)
        size = max(SMALLEST, min(LARGEST, int(self.cfg.get("second_pet_size", 100) or 100)))
        height = round(height * size / 100)
        if abs(max(0.35, min(0.85, height / 380.0)) - self.pet.scale_factor) > 0.002:
            self.pet.update_size(height)

    def _keep_up(self, main):
        p, cfg = self.pet, self.cfg
        if main.isVisible() != p.isVisible():
            p._hop = None
            p.set_sprite_enabled(main.isVisible())
            self._asleep = p._is_sleeping_anim = False
        self._same_size(main)
        locked = bool(cfg.get("move_locked", False))
        if locked != p._move_locked:
            p.set_move_locked(locked)
        style = [cfg.get(k) for k in ("second_pet_name", "second_pet_palette", "bubble_scale", "bubble_font_size", "dynamic_fps", "second_pet_character", "language")]
        if style != self._style:
            if self._style is not None:
                self._show_in_settings()
            self._style = style
            p.set_name()
            p.set_character()
            p._apply_outfit()
            p.bubble._style_loaded = False          # (reads the settings again for its next line)
            p.set_dynamic_fps(int(style[4] or 15))
        asleep = bool(self.c._is_sleeping) and p.isVisible()
        if asleep != self._asleep:
            self._asleep = asleep
            p.enter_sleep_animation() if asleep else p.wake_from_sleep_animation()

    # ---- what the rules want to know ----
    def _see(self, pet) -> Seen:
        moved = self._at.get(id(pet), (pet.x(), pet.y())) != (pet.x(), pet.y())
        screen = pet._here(screens.now()).key
        x = pet.x() + pet.width() / 2
        if not hasattr(pet, "_sit_state"):              # the still picture
            return Seen(screen, x, pet.y() + pet.height(), 0.7 * pet.width(), not moved, not moved)
        still = not (moved or pet.is_dragging or pet._is_sleeping_anim or pet._is_peeking or pet._carry_state or pet._nav_state
                     or pet._air == "fall" or getattr(pet, "_hop", None))
        if pet._is_peeking:
            x = pet._bubble_anchor()[1].center().x()
        body = pet.body() if hasattr(pet, "body") else BODY * pet.width()
        return Seen(screen, x, pet.y() + pet._soles(), body, still,
                    still and pet._sit_state is None and pet._air is None and pet.current_action_key == "idle")

    @staticmethod
    def _body(pet) -> list:
        return [pet._bubble_anchor()[1]] if pet is not None and pet.isVisible() else []

    @staticmethod
    def _words_of(pet) -> list:
        return [pet.bubble.geometry()] if pet is not None and pet.isVisible() and pet.bubble.isVisible() else []

    def _both(self):
        pets = self.c.pet, self.pet
        seen = [self._see(p) for p in pets]
        self._at = {id(p): (p.x(), p.y()) for p in pets}
        return seen

    def _state(self, main):
        """(quiet, fixed, can_go) for Together.step"""
        c, cfg = self.c, self.cfg
        locked = bool(cfg.get("move_locked", False))
        own_words = main.bubble.isVisible() and main.bubble._full_text != self._said
        live, face = getattr(c, "live", None), getattr(main, "face_capture", None)
        # (a focus session, 陪看, or the user's face on the main pet: no chatting meanwhile)
        taken = companion.keeps_quiet(c) or live and live.running or face and face.on
        own_words = own_words or bool(self._next) or self._asking or time.monotonic() < self._speaks_until
        quiet = bool(taken or locked or c._is_sleeping or not c.auto_mode or c._is_analyzing or own_words or not cfg.get("enable_bubble", True)
                     or c._voice_recording or c._voice_transcribing or c.click_consent.pending() or c.speaker.is_playing()
                     or main.interaction_dialog.isVisible() or getattr(main, "_api_thinking", False))
        walk, fly = cfg.move_modes()
        a, b = main._here(screens.now()).key, self.pet._here(screens.now()).key
        return quiet, locked, (fly if self.pet._aloft() else walk or fly) and (a == b or bool(cfg.get("roam_screens", False)))

    def _in_the_way(self) -> bool:
        """Something is full screen where they are, or nobody is at the computer."""
        idle = last_input_idle_seconds()
        if idle is not None and idle > NOBODY:
            return True
        scrs = screens.now()
        busy = screens.full_screen_keys(scrs)
        return any(p._here(scrs).key in busy for p in (self.c.pet, self.pet))

    # ---- words from the AI ----
    def _may_speak(self, main) -> bool:
        """She may answer the main pet now."""
        live, face = getattr(self.c, "live", None), getattr(main, "face_capture", None)
        return bool(self.pet is not None and self.pet.isVisible() and self.cfg.get("enable_bubble", True) and not self.c._is_sleeping
                    and not companion.keeps_quiet(self.c) and not (live and live.running) and not (face and face.on))

    def hush(self):
        """The user has something to say: she stops, and what the two still had to say to each other is dropped."""
        self._next, self._speaks_until = [], 0.0
        if self.pet is not None:
            self._do(self.rules._break_off())
            self.pet.stop_speaking()

    def answers(self, chain, line: str, choices=()):
        """`chain` (pet_duo.split): what the two say to each other after `line`, which the main one says just now."""
        if self.pet is not None and self.partner.here:
            self._goes_on(chain, "a", line)
            self._choices = list(choices)

    def _goes_on(self, chain, first: str, line: str, caught: bool = False):
        """first: who has said `line`."""
        other = "b" if first == "a" else "a"
        self._next = [(other if by_other else first, emotion, words) for by_other, emotion, words in chain]
        self._choices, self._caught = [], caught
        self._wait_for(line)
        self.partner.spoke()

    def _wait_for(self, line: str):
        now = time.monotonic()
        self._turn = now + min(3.5, 0.7 * reading_time(line)), now + LATE

    def _say_next(self):
        """One after the other: each waits until the other has finished her line, also aloud."""
        if not self._next:
            return
        (who, emotion, words), (begin, end) = self._next[0], self._turn
        now, c = time.monotonic(), self.c
        if c._voice_recording or c._voice_transcribing:
            self._next = []                     # the user has something to say
            return
        if now < begin or c.speaker.is_playing() and now < end:
            return
        del self._next[0]
        if self.pet is None or not self._may_speak(c.pet) or now > end + 5.0:
            self._next = []
            return
        self._wait_for(words)
        if who == "b":
            self._speak(emotion, words)
            if self._caught:
                self.pet.greet("hide")
        elif c._is_analyzing or c.speaker.is_playing() or c.click_consent.pending():
            self._next = []                     # she has something else to do, or to ask
        else:
            choices = f" [REPLIES: {'|'.join(self._choices)}]" if self._choices else ""
            c.engine.context_memory.record_second(words, self.partner.a, second=False)
            c.critique_ready.emit(f"[{emotion}] {words}{choices}")
            self._look_at(c.pet, self.pet, reading_time(words) + 2.0)

    def _speak(self, emotion: str, words: str):
        """Her own line, in her own bubble."""
        main, p = self.c.pet, self.pet
        seconds = max(5.0, reading_time(words) + 2.5)
        self.rules._break_off()
        p.set_thinking(False)
        p.show_critique(words, duration_ms=int(seconds * 1000))
        p.set_emotion(emotion, int(seconds * 1000))
        p.set_speaking(int(min(3.0, 0.12 * len(words)) * 1000))
        self._look_at(p, main, seconds)
        self._speaks_until = time.monotonic() + seconds
        log, engine = getattr(self.c, "logger", None), getattr(self.c, "engine", None)
        if log is not None:
            log.critique(f"[{self.partner.b} · {emotion.upper()}] {words}")
        if engine is not None:
            engine.context_memory.record_second(words, self.partner.b)

    def _written_to_her(self, text: str):
        self.c.make_way_for_user()
        self.takes_reply(text, to_her=True)

    def takes_reply(self, comment: str, to_her: bool = False) -> bool:
        """The user speaks to her: she answers, not the main pet. to_her: it was typed into her own box."""
        p, main = self.pet, self.c.pet
        if p is None or not p.isVisible() or not self.cfg.get("enable_bubble", True):
            return False
        if not to_her and pet_duo.called(comment, self.partner.a, self.partner.b) != "b":
            self._next = []                     # the talk goes on with what the user says now
            return False
        if self.partner.every is None or getattr(self.c, "engine", None) is None:
            if to_her:                          # only the lines written here: she has none for this
                self._speak("shy", "我现在只会说固定的几句……设置里能让我用 AI 说话。")
            return to_her
        self.c.logger.info(f"主人对{self.partner.b}说: \"{without_secrets(comment)}\"")
        comment = f"{self._asking}\n{comment}" if self._asking else comment      # she answers both in one go
        self._asked += 1
        number, self._asking, self._next = self._asked, comment, []
        self._secret = pet_duo.whispers(comment)
        self._look_at(p, main, 4.0)
        p.set_thinking(True)

        def worker():
            try:
                text = self.c.engine.second_reply(comment)
            except Exception as e:
                self.c.logger.error(f"{self.partner.b}回话出错: {type(e).__name__}: {e}")
                text = ""
            self._answered.emit(number, str(text or ""))
        threading.Thread(target=worker, name="second-reply", daemon=True).start()
        return True

    def _on_answer(self, number: int, text: str):
        if number != self._asked:
            return                              # the user has said something more since
        self._asking = ""
        if self.pet is None:
            return
        self.pet.set_thinking(False)
        text, chain = pet_duo.split(text)
        emotion, words = split_emotion(text.strip().split("\n")[0])
        if not words.strip():
            return self._speak("dizzy", "唔，刚才走神了，再跟我说一遍？")
        self._speak(emotion, words.strip())
        if chain and self._may_speak(self.c.pet):
            self._goes_on(chain, "b", words, caught=self._secret)
            self._look_at(self.c.pet, self.pet, 8.0)            # she has pricked up her ears

    def _have_a_talk_written(self):
        """A talk between the two about today, for the next time they have one. Without it they have the lines written here."""
        now, r = time.monotonic(), self.rules
        r.lively = self.partner.lively
        if (self._writing or self.partner.every is None or not self.partner.here or getattr(self.c, "engine", None) is None
                or now - self._script_at < SCRIPT_GAP or not r.wants_script() or self._in_the_way()):
            return
        self._writing, self._script_at = True, now
        w = front_window_info() or {}
        title, process = str(w.get("title", "") or ""), str(w.get("process", "") or "")
        if w.get("is_self") or is_private(process, title, self.c.activity.blocklist()) or shows_keys(process, title):
            title = ""
        day = {"morning": "早上", "noon": "中午", "night": "深夜"}.get(day_part(r.hour()), "")
        b_first = random.random() < 0.5

        def worker():
            try:
                lines = self.c.engine.pet_talk(title[:80], day, b_first)
            except Exception as e:
                self.c.logger.error(f"两只桌宠的闲聊没写出来: {type(e).__name__}: {e}")
                lines = ()
            self._written.emit(lines)
        threading.Thread(target=worker, name="pet-talk", daemon=True).start()

    def _on_script(self, lines):
        self._writing = False
        if lines and self.rules is not None:
            self.rules.script = tuple(lines), self.rules.now() + SCRIPT_FOR

    # ---- what the rules decide ----
    def _do(self, commands):
        main, p = self.c.pet, self.pet
        for what, *more in commands:
            if what == "say":
                self._say(*more)
            elif what == "hush":
                p.bubble.hide()
                if main is not None and self._said and main.bubble._full_text == self._said:
                    main.bubble.hide()
            elif what == "look":
                self._look_at(main, p, 6.0)
                self._look_at(p, main, 6.0)
            elif what == "wave":
                p.greet()
                if hasattr(main, "trigger_gesture"):
                    main.trigger_gesture("wave")
            elif what == "go":
                p.visit()
            elif what == "sit":
                self._sit_down(main, p)
            elif what == "aside":
                x = p.beside(main._bubble_anchor()[1])
                if p._sit_state is not None:
                    p._sit_state["until"] = 0.0     # she gets up first
                elif x is not None:
                    p.hop_to(x)

    def _say(self, who: str, text: str, gesture: str, seconds: float):
        main, p = self.c.pet, self.pet
        text = text.format(a=str(self.cfg.get("pet_name", "") or "").strip() or "哈Gemi",
                           b=str(self.cfg.get("second_pet_name", "") or "").strip() or tr(NAME))
        speaker, listener = (main, p) if who == "a" else (p, main)
        self._look_at(main, p, seconds + 1.0)
        self._look_at(p, main, seconds + 1.0)
        if gesture and hasattr(speaker, "trigger_gesture"):
            if gesture.startswith("="):         # a feeling, in a talk the AI wrote
                speaker.set_emotion(gesture[1:], int(seconds * 1000) + 500)
            else:
                speaker.greet(gesture) if speaker is p else speaker.trigger_gesture(gesture)
        listener.bubble.hide()                      # one after the other
        ms = int(seconds * 1000)
        if speaker is p:
            p.show_critique(text, duration_ms=ms)
            p.set_speaking(int(ms * 0.55))
            return
        # Her own last line stays what 「打开刚才的评论」 and a click on the bubble open
        if self._kept is None:
            self._kept = main.last_critique_text if hasattr(main, "last_critique_text") else main.bubble._full_text
        self._said = text
        main.show_critique(text, duration_ms=ms)
        if hasattr(main, "last_critique_text"):
            main.last_critique_text = self._kept

    def _give_back(self, main):
        """The talk is over: her bubble remembers her own words again."""
        if self._said is None or main.bubble.isVisible() or self.rules.talking:
            return
        if main.bubble._full_text == self._said:
            main.bubble._full_text = self._kept or ""
        self._said = self._kept = None

    @staticmethod
    def _look_at(pet, other, seconds: float):
        if not hasattr(pet, "_intent_look"):
            return
        head = QPoint(other.x() + other.width() // 2, other.y() + other.height() // 4)
        pet._intent_look = head, time.perf_counter() + seconds
        pet._wander_pause_ticks = max(pet._wander_pause_ticks, int(60 * seconds))      # and stays for it
        if pet._sit_state is None and not pet._nav_state and not pet._is_peeking:
            pet._facing_left = head.x() < pet.x() + pet.width() / 2

    def _sit_down(self, main, p):
        """Side by side, for the same time."""
        until = time.perf_counter() + self.rules.rng.uniform(35.0, 70.0)
        for pet in (main, p):
            if hasattr(pet, "trigger_floor_sit") and pet.trigger_floor_sit(style="floor_hug"):
                pet._sit_state["until"] = until + (1.5 if pet is p else 0.0)
