"""Her company, worked out here without an AI: the reminders (brain/reminders.py), focus sessions
(brain/focus.py) and the weekly summary (brain/weekly.py) get their view of the desktop from this
object, and it lets her say what they decide.

The controller owns one. Its methods are reached through the functions at the end, which do nothing
for a controller without one (tests).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtGui import QAction

from brain import relationship, weekly
from brain.activity_log import ActivityLog, last_input_idle_seconds
from brain.focus import PRESETS, Focus
from brain.reminders import BUTTONS, TITLES, Moment, Reminders, first_time, in_quiet_hours
from perception.fullscreen import is_fullscreen
from perception.window_tracker import get_foreground_window_info


class Companion(QObject):
    TICK_MS = 5000
    NOBODY = 120.0              # s without input: maybe not looking (except at a film)
    AFTER_HER_WORDS = 20.0      # s her last line is left alone
    BUTTONS_MS = 30000
    LOOK, NO_LOOK = "看看", "不用了"

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.get = owner.config_mgr.get
        self.reminders = Reminders(self.get)
        self.focus = Focus(self.reminders.lines)
        self._asked = ("", 0.0, None)           # her line with buttons, when, and whose question it is
        self._weekly = None                     # the window, once it was opened
        self._week_checked = ""                 # the Monday whose last week is not worth announcing
        page = getattr(getattr(owner, "settings_win", None), "page_companion", None)
        if page is not None:
            page.open_weekly = self.open_weekly
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(self.TICK_MS)

    # ------------------------------------------------------------------ the desktop
    def _occupied(self) -> bool:
        """She is busy, gone, or in the middle of something with the user."""
        o, pet = self.owner, self.owner.pet
        live = getattr(o, "live", None)         # 陪看: she is talking with the user, about something else
        return bool(live and live.running or o._game_hwnd or o._is_sleeping or o._is_analyzing or o._voice_recording or o._voice_transcribing or o._code_dialog
                    or o.click_consent.pending() or o.speaker.is_playing()
                    or time.time() - o._last_line[1] < self.AFTER_HER_WORDS
                    or pet is None or (self.get("enable_pet_sprite", True) and not pet.isVisible())
                    or pet.interaction_dialog.isVisible())

    def tick(self):
        try:
            self._look_round()
        except Exception as e:                  # (one escaping a Qt slot would end the whole app)
            self.owner.logger.error(f"陪伴功能出错: {e}")

    def _look_round(self):
        info, idle, now = get_foreground_window_info(), last_input_idle_seconds(), time.time()
        scene = "general" if info.get("is_self") else info.get("scene", "general")
        away = idle is not None and idle >= self.NOBODY and scene != "video"
        taken = away or not (info.get("title") or info.get("process")) or self._occupied()
        said = self.focus.tick(Moment(now, idle, scene, taken))
        if said:
            self._say_focus(said)
        focusing = self.focus.phase == "focus"
        if focusing:
            self._work_along()
        busy = bool(taken or said or focusing or scene == "game" or is_fullscreen(info))
        line = self.reminders.tick(Moment(now, idle, scene, busy))
        if line:
            self.owner.logger.info(f"到点提醒：{TITLES[self.reminders.asked[0]]}")
            if not self.get("remind_intro_shown", False):
                self.owner.config_mgr.save({"remind_intro_shown": True})
                line = first_time(line)
            self.say(line, BUTTONS, self._answer_reminder)
        elif not busy and self.reminders.may_speak(now):
            self._announce_week(now)

    # ------------------------------------------------------------------ her words
    def say(self, line: str, buttons=(), answer=None):
        """answer: takes the user's reply and says something to it, or returns False."""
        self.owner._on_critique_ready(relationship.say(line, self.get), buttons)
        self._asked = (self.owner._last_line[0], time.time(), answer) if buttons else ("", 0.0, None)

    def reply(self, text: str) -> bool:
        """The user's answer to a line with buttons; False: it is about something else."""
        if not self._asked[0] or self.owner._last_line[0] != self._asked[0]:
            return False                        # she has said something else since
        return bool(self._asked[2](text))

    def _answer_reminder(self, text: str) -> bool:
        line = self.reminders.answer(text, time.time())
        if line:
            self.owner.logger.info(f"主人回复提醒: \"{text}\"")
            self.say(line)
        return bool(line)

    def quiet(self) -> bool:
        """No remarks of her own now: a focus session, or her question is still on the screen."""
        return self.focus.phase == "focus" or bool(self._asked[0]) and time.time() - self._asked[1] < self.BUTTONS_MS / 1000

    # ------------------------------------------------------------------ focus sessions
    def start_focus(self, minutes: int):
        live = getattr(self.owner, "live", None)
        if live and live.running:
            live.stop("开始专注", say=False)
        self._say_focus(self.focus.start(minutes, time.time()))

    def choose_focus(self):
        from .focus_dialog import FocusDialog
        d = FocusDialog(self.get("focus_minutes", 25))
        if d.exec():
            self.owner.config_mgr.save({"focus_minutes": d.minutes()})
            self.start_focus(d.minutes())

    def stop_focus(self):
        said = self.focus.stop(time.time())
        self._get_up()
        if said:
            self._say_focus(said)

    def _say_focus(self, said):
        if self.focus.phase == "break":         # the end of a session: she tells the user to get up herself
            self.reminders.had_break()
            self._get_up()
        self.say(said.line, said.buttons, self._answer_focus)

    def _answer_focus(self, text: str) -> bool:
        said = self.focus.answer(text, time.time())
        if said:
            self._say_focus(said)
        return bool(said)

    # ------------------------------------------------------------------ the weekly summary
    def _announce_week(self, now: float):
        log = ActivityLog.instance()
        monday = weekly.notice_due(now, str(self.get("weekly_announced", "") or ""))
        if not monday or monday == self._week_checked or not self.get("weekly_notice", True) or not log.enabled() \
                or in_quiet_hours(now, self.get("remind_quiet_from", "23:00"), self.get("remind_quiet_to", "08:00")):
            return
        try:
            worth = weekly.read(log, now, 1)[0].total >= weekly.ENOUGH
        except Exception as e:
            self.owner.logger.warning(f"读取上周的记录时出错：{e}")
            worth = False
        if not worth:
            self._week_checked = monday         # last week does not change any more
            return
        self.owner.config_mgr.save({"weekly_announced": monday})
        self.reminders.spoke(now)
        self.say(self.reminders.lines.pick("week_notice"), (self.LOOK, self.NO_LOOK), self._answer_week)

    def _answer_week(self, text: str) -> bool:
        text = text.strip(" 。.!！~～喵")
        if text in (self.LOOK, "看", "看一下", "看一眼", "好", "好的", "要"):
            self._asked = ("", 0.0, None)
            self.owner.pet.bubble.hide()
            self.open_weekly(1)
        elif text in (self.NO_LOOK, "不看", "不用", "不要"):
            self.say(self.reminders.lines.pick("week_no"))
        else:
            return False
        return True

    def open_weekly(self, weeks_ago: int = 0):
        from .weekly_dialog import WeeklyDialog
        if self._weekly is None:
            self._weekly = d = WeeklyDialog(self.owner.config_mgr, getattr(self.owner, "engine", None))
            d.settings_wanted.connect(self.owner.show_settings)
            d.recording_changed.connect(lambda: self.owner.settings_win.tab_tags.load())
        self._weekly.open_week(weeks_ago)

    def _work_along(self):
        """She sits on the ground typing (real-time Live2D) or codes standing (WebP); a drawing just stands there."""
        pet = self.owner.pet
        action, seat = getattr(pet, "current_action_key", None), getattr(pet, "_sit_state", None)
        if action is None or pet.face_capture.on:       # (with the user's face she stands and looks at them)
            return
        if pet._rig_handles("sit_loop"):
            if seat is None and action == "idle" and pet._has_footing():
                pet.trigger_floor_sit(style="floor_laptop")
                seat = pet._sit_state
            if seat and seat["edge"] == "floor" and seat["until"]:          # 0: she is about to get up for something
                seat["until"] = time.perf_counter() + 60.0
        elif action == "idle" and not pet._rig_handles("idle"):
            pet.set_action("coding")

    def _get_up(self):
        pet = self.owner.pet
        seat = getattr(pet, "_sit_state", None)
        if seat and seat["edge"] == "floor":
            seat["until"] = 0.0
        elif getattr(pet, "current_action_key", None) == "coding":
            pet.set_action("idle")

    def add_menu(self, menu, pet):
        """专注模式 in her menu."""
        sub = menu.addMenu("专注模式")
        sub.setStyleSheet(menu.styleSheet() + "QMenu::item:disabled { color: #8f88a3; background: transparent; }")

        def add(title, slot=None):
            a = QAction(title, pet)
            a.setEnabled(slot is not None)
            if slot:
                a.triggered.connect(lambda _checked=False: slot())
            sub.addAction(a)
        left = self.focus.left(time.time())
        if self.focus.phase:
            resting = self.focus.phase == "break"
            add(f"休息中，还剩 {left} 分钟" if resting else f"专注中，还剩 {left} 分钟")
            if resting:
                add("不休息了，再来一轮", lambda: self.start_focus(self.focus.minutes))
            add("结束休息" if resting else "结束专注", self.stop_focus)
        else:
            for n in PRESETS:
                add(f"专注 {n} 分钟", lambda n=n: self.start_focus(n))
            add("专注多久我来定…", self.choose_focus)
        sub.addSeparator()
        add("每周总结…", self.open_weekly)


def attach(owner, pet):
    """A new pet widget: her menu reaches the controller's companion."""
    pet.companion = getattr(owner, "companion", None)


def add_menu(menu, pet):
    c = getattr(pet, "companion", None)
    if c is not None:
        c.add_menu(menu, pet)


def keeps_quiet(owner) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and c.quiet()


def takes_reply(owner, text: str) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and c.reply(text)
