"""陪伴 → 专注: a session of so many minutes, a gentle word when the user drifts off, a short break.

Pure rules like brain/reminders.py: tick() is told the time and the kind of window in front (from
the window tracker, no pictures). The session ends by the clock; time away or at videos and games
is only counted, for the summary.
"""
from __future__ import annotations

import random
from typing import Callable, NamedTuple, Optional, Tuple

from .companion_lines import Picker
from .reminders import ANSWER_WITHIN, AWAY, AWAY_WATCHING, MINUTE, Moment, span

SHORTEST, LONGEST = 5, 180
PRESETS = (25, 45)
DRIFT = 3 * MINUTE              # so long at a video or a game without a pause
NUDGE_APART = 10 * MINUTE
NUDGES = 3
KEEP = 30 * MINUTE              # after so long nobody wants to hear that time is up
BACK, FINE, REST, AGAIN, ENOUGH = "这就回去", "这是正事", "休息一下", "再来一轮", "先到这儿"
_ELSEWHERE = {"video": "视频", "game": "游戏"}


class Say(NamedTuple):
    line: str
    buttons: Tuple[str, ...] = ()


def rest_minutes(focus_minutes: int) -> int:
    return 5 if focus_minutes < 45 else 10 if focus_minutes < 90 else 15


class Focus:
    def __init__(self, picker: Optional[Picker] = None, rng=random):
        self.lines = picker or Picker(rng=rng)
        self.phase = ""                         # "", "focus" or "break"
        self.minutes = PRESETS[0]
        self._begin(0.0)

    def _begin(self, now: float):
        self.began = self._last = now
        self.away = self.drifted = 0.0
        self._absent = False
        self._run = 0.0                         # at a video or a game without a pause
        self._where = ""                        # which of them took the most recent time
        self._nudged = 0
        self._nudged_at = float("-inf")
        self._allowed = set()                   # scenes the user called work
        self._asked = ("", 0.0)

    # ------------------------------------------------------------------ from the menu
    def start(self, minutes: int, now: float) -> Say:
        self.minutes = min(LONGEST, max(SHORTEST, int(minutes)))
        self._begin(now)
        self.phase, self.ends = "focus", now + self.minutes * MINUTE
        return Say(self.lines.pick("focus_start", n=self.minutes))

    def stop(self, now: float) -> Optional[Say]:
        phase, self.phase = self.phase, ""
        if phase != "focus":
            return Say(self.lines.pick("focus_break_off")) if phase else None
        real = self.focused(now)
        return Say(self.lines.pick("focus_stop", span=span(real)) if real >= 5 * MINUTE else self.lines.pick("focus_stop_early"))

    def left(self, now: float) -> int:
        """Minutes to go, rounded up."""
        return max(0, int(-(-(self.ends - now) // MINUTE))) if self.phase else 0

    def focused(self, now: float) -> float:
        return max(0.0, min(now, self.ends) - self.began - self.away - self.drifted)

    # ------------------------------------------------------------------ as time goes by
    def tick(self, m: Moment) -> Optional[Say]:
        """busy: nobody would hear her now."""
        if not self.phase:
            return None
        if self.phase == "focus":
            self._count(m)
        if m.now >= self.ends:
            if m.now - self.ends > KEEP:
                self.phase = ""
                return None
            return None if m.busy else self._over(m.now)
        if self.phase == "focus" and not m.busy and self._run >= DRIFT and self._nudged < NUDGES and m.now - self._nudged_at >= NUDGE_APART:
            self._nudged += 1
            self._nudged_at = m.now
            self._asked = ("drift", m.now)
            return Say(self.lines.pick("focus_drift"), (BACK, FINE))
        return None

    def _count(self, m: Moment):
        gone = max(0.0, min(m.now, self.ends) - self._last)
        self._last = min(m.now, self.ends)
        off = m.scene in _ELSEWHERE and m.scene not in self._allowed
        if gone >= AWAY or (m.idle is not None and m.idle >= (AWAY_WATCHING if m.scene in _ELSEWHERE else AWAY)):
            if not self._absent and m.idle is not None:                         # noticed late: it began with the last input
                gone = max(gone, min(m.idle, self._last - self.began))
            self.away += gone
            self._run, self._absent = 0.0, True
            return
        self._absent = False
        if off:
            self.drifted += gone
            self._run += gone
            self._where = _ELSEWHERE[m.scene]
        else:
            self._run = 0.0

    def _over(self, now: float) -> Say:
        rest = rest_minutes(self.minutes)
        if self.phase == "break":
            self.phase = ""
            self._asked = ("over", now)
            return Say(self.lines.pick("focus_break_over", rest=rest), (AGAIN, ENOUGH))
        line = self.lines.pick("focus_done", n=self.minutes, rest=rest)
        if self.drifted >= MINUTE or self.away >= 2 * MINUTE:
            took = [f"{self._where}拐走了{self._minutes(self.drifted)}"] if self.drifted >= MINUTE else []
            took += [f"离开了{self._minutes(self.away)}"] if self.away >= 2 * MINUTE else []
            line += f"（真正专注{self._minutes(self.focused(now))}，{'，'.join(took)}）"
        self.phase, self.ends = "break", now + rest * MINUTE
        self._asked = ("done", now)
        return Say(line, (REST, AGAIN))

    @staticmethod
    def _minutes(seconds: float) -> str:
        return f"{max(1, int(round(seconds / MINUTE)))}分钟"

    # ------------------------------------------------------------------ the user's answer
    def answer(self, text: str, now: float) -> Optional[Say]:
        asked, when = self._asked
        if not asked or not 0 <= now - when <= ANSWER_WITHIN:
            return None
        text = (text or "").strip(" 。.!！~～喵")
        say = None
        if asked == "drift" and text == BACK:
            say = Say(self.lines.pick("focus_back"))
        elif asked == "drift" and text == FINE:
            self._allow()
            say = Say(self.lines.pick("focus_fine"))
        elif asked in ("done", "over") and text == AGAIN:
            return self.start(self.minutes, now)
        elif asked == "done" and text == REST:
            say = Say(self.lines.pick("focus_rest", rest=self.left(now)))
        elif asked == "over" and text == ENOUGH:
            say = Say(self.lines.pick("focus_enough"))
        if say:
            self._asked = ("", 0.0)
        return say

    def _allow(self):
        """Both kinds: a lecture may lead to a game of the lesson. What was counted as lost was not."""
        self._allowed = set(_ELSEWHERE)
        self.drifted = self._run = 0.0
