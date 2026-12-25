"""Her company, worked out here without an AI: the reminders (brain/reminders.py) get their view of
the desktop from this object, and it lets her say what they decide.

The controller owns one. Its methods are reached through the functions at the end, which do nothing
for a controller without one (tests).
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QObject, QTimer

from brain import relationship
from brain.activity_log import last_input_idle_seconds
from brain.reminders import BUTTONS, Moment, Reminders, first_time
from perception.fullscreen import is_fullscreen
from perception.window_tracker import get_foreground_window_info


class Companion(QObject):
    TICK_MS = 5000
    NOBODY = 120.0              # s without input: maybe not looking (except at a film)
    AFTER_HER_WORDS = 20.0      # s her last line is left alone
    BUTTONS_MS = 30000

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.get = owner.config_mgr.get
        self.reminders = Reminders(self.get)
        self._asked = ("", 0.0)                 # her line with buttons, and when
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(self.TICK_MS)

    # ------------------------------------------------------------------ the desktop
    def _occupied(self) -> bool:
        """She is busy, gone, or in the middle of something with the user."""
        o, pet = self.owner, self.owner.pet
        return bool(o._is_sleeping or o._is_analyzing or o._voice_recording or o._voice_transcribing or o._code_dialog
                    or o.click_consent.pending() or o.speaker.is_playing()
                    or time.time() - o._last_line[1] < self.AFTER_HER_WORDS
                    or pet is None or (self.get("enable_pet_sprite", True) and not pet.isVisible())
                    or pet.interaction_dialog.isVisible())

    def tick(self):
        info, idle, now = get_foreground_window_info(), last_input_idle_seconds(), time.time()
        scene = "general" if info.get("is_self") else info.get("scene", "general")
        away = idle is not None and idle >= self.NOBODY and scene != "video"
        busy = away or scene == "game" or not (info.get("title") or info.get("process")) or is_fullscreen(info) or self._occupied()
        line = self.reminders.tick(Moment(now, idle, scene, busy))
        if line:
            self.owner.logger.info(f"到点提醒：{self.reminders.asked[0]}")
            if not self.get("remind_intro_shown", False):
                self.owner.config_mgr.save({"remind_intro_shown": True})
                line = first_time(line)
            self.say(line, BUTTONS)

    # ------------------------------------------------------------------ her words
    def say(self, line: str, buttons=()):
        self.owner._on_critique_ready(relationship.say(line, self.get), buttons)
        self._asked = (self.owner._last_line[0], time.time()) if buttons else ("", 0.0)

    def reply(self, text: str) -> bool:
        """The user's answer to a line with buttons; False: it is about something else."""
        if not self._asked[0] or self.owner._last_line[0] != self._asked[0]:
            return False                        # she has said something else since
        line = self.reminders.answer(text, time.time())
        if not line:
            return False
        self.owner.logger.info(f"主人回复提醒: \"{text}\"")
        self.say(line)
        return True

    def quiet(self) -> bool:
        """No remarks of her own now: her question is still on the screen."""
        return bool(self._asked[0]) and time.time() - self._asked[1] < self.BUTTONS_MS / 1000


def keeps_quiet(owner) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and c.quiet()


def takes_reply(owner, text: str) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and c.reply(text)
