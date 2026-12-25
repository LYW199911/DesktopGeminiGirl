"""Water, sitting too long, tired eyes, bedtime: when she says something about them.

Pure rules: tick() is told the time and what the user is doing, so everything can be tested with a
clock of one's own. Time counts only while the user is at the computer. A reminder that is due waits
until nothing is in the way (`busy`), and then for a quiet moment; two never come close together.
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta
from typing import Callable, Dict, NamedTuple, Optional, Tuple

from .companion_lines import FIRST_TIME, Picker

MINUTE = 60.0
AWAY = 5 * MINUTE               # no input for this long: a real break
AWAY_WATCHING = 60 * MINUTE     # films and gamepads leave the keyboard alone too
LONG_AWAY = 30 * MINUTE         # long enough to have had a drink
SLEPT = 120 * MINUTE            # so long after bedtime: the user has been to bed
SETTLE = 45.0                   # so long nothing may have been in the way
APART = 10 * MINUTE             # between any two reminders
LATER = {"water": 10, "sit": 10, "eyes": 10, "sleep": 20}       # 「等会儿」, minutes
BED_WINDOW = timedelta(hours=6)
BED_AGAIN = 30 * MINUTE
BED_TIMES = 3
ANSWER_WITHIN = 180.0
KINDS = ("sleep", "sit", "water", "eyes")                       # what comes first when several are due
TITLES = {"sleep": "睡觉", "sit": "坐太久", "water": "喝水", "eyes": "歇歇眼睛"}
DEFAULT_MINUTES = {"water": 60, "sit": 90, "eyes": 40}
DONE, NOT_NOW = "好了", "等会儿"
BUTTONS = (DONE, NOT_NOW)
_DONE = re.compile(r"^(好了?|好啦|好的|好哒|喝了|喝过了|喝完了|起来了|动了|睡了|这就睡|这就去|马上去?|知道了|收到|ok|okay)$", re.I)
_LATER = re.compile(r"^(等会儿?|等一会儿?|等下|等一下|等等|一会儿|待会儿?|晚点|过会儿?|稍后|再说|先不|不要)$")
_EDGE = " \t\r\n。.!！~～,，喵"


class Moment(NamedTuple):
    now: float                  # time.time()
    idle: Optional[float]       # seconds without input; None: not known
    scene: str = "general"
    busy: bool = False          # a game, a film on the whole screen, she is talking, …


def minutes(get: Callable, kind: str) -> int:
    try:
        return min(600, max(5, int(float(get(f"remind_{kind}_minutes", DEFAULT_MINUTES[kind])))))
    except (TypeError, ValueError):
        return DEFAULT_MINUTES[kind]


def clock(text) -> Optional[int]:
    """Minutes since midnight of "23:30"; None: no such time."""
    m = re.fullmatch(r"\s*(\d{1,2})[:：](\d{2})\s*", str(text or ""))
    return int(m.group(1)) * 60 + int(m.group(2)) if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 else None


def in_quiet_hours(now: float, start, end) -> bool:
    a, b = clock(start), clock(end)
    if a is None or b is None or a == b:
        return False
    t = datetime.fromtimestamp(now)
    m = t.hour * 60 + t.minute
    return a <= m < b if a < b else m >= a or m < b


def span(seconds: float) -> str:
    """90 minutes → 一个半小时; said aloud, so in round numbers."""
    m = int(round(seconds / 60 / 5.0)) * 5
    if m < 60:
        return f"{max(5, m)}分钟"
    h, rest = divmod(m, 60)
    half = 20 <= rest < 45
    h += rest >= 45
    number = {1: "一", 2: "两", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九", 10: "十"}.get(h, str(h))
    return f"{number}个半小时" if half else f"{number}个小时"


def reading(text: str) -> Optional[str]:
    """What an answer in the user's own words means: DONE, NOT_NOW or None."""
    t = (text or "").strip(_EDGE)
    return DONE if _DONE.match(t) else NOT_NOW if _LATER.match(t) else None


class Reminders:
    def __init__(self, get: Callable, picker: Optional[Picker] = None, rng=random):
        self.get = get
        self.lines = picker or Picker(rng=rng)
        self.present: Dict[str, float] = {k: 0.0 for k in DEFAULT_MINUTES}   # at the computer since the last one
        self.sat = 0.0                              # at the computer without a real break
        self.again: Dict[str, float] = {}           # 「等会儿」: not before this time
        self.asked: Optional[Tuple[str, float]] = None
        self._last: Optional[float] = None
        self._free_since: Optional[float] = None
        self._shown_at = float("-inf")
        self._bed = [None, 0, 0.0]                  # [the night, how often said, not before]

    def on(self, kind: str) -> bool:
        return bool(self.get(f"remind_{kind}", kind == "sit"))

    # ------------------------------------------------------------------ time
    def _count(self, m: Moment):
        gone = 0.0 if self._last is None else max(0.0, m.now - self._last)
        self._last = m.now
        watching = m.scene in ("video", "game")
        if gone >= AWAY:                            # the computer slept
            self._rested(gone, m.now)
        elif m.idle is not None and m.idle >= (AWAY_WATCHING if watching else AWAY):
            self._rested(m.idle, m.now)
        else:
            self.sat += gone
            for k in self.present:
                self.present[k] += gone

    def _rested(self, seconds: float, now: float):
        """The user was away for so long."""
        for k in ("sit", "eyes") + (("water",) if seconds >= LONG_AWAY else ()):
            self.present[k] = 0.0
            self.again.pop(k, None)
        self.sat = 0.0
        if seconds >= SLEPT:
            night = self._night(now)
            if night and now - night.timestamp() >= SLEPT:
                self._bed = [night, BED_TIMES, 0.0]

    def _night(self, now: float) -> Optional[datetime]:
        """The bedtime that has passed no more than BED_WINDOW ago."""
        at = clock(self.get("remind_sleep_at", "23:30"))
        if at is None:
            return None
        t = datetime.fromtimestamp(now)
        start = t.replace(hour=at // 60, minute=at % 60, second=0, microsecond=0)
        if start > t:
            start -= timedelta(days=1)
        return start if t - start < BED_WINDOW else None

    # ------------------------------------------------------------------ which one
    def _due(self, now: float) -> Optional[str]:
        quiet = in_quiet_hours(now, self.get("remind_quiet_from", "23:00"), self.get("remind_quiet_to", "08:00"))
        for k in KINDS:
            if not self.on(k):
                continue
            if k == "sleep":
                night = self._night(now)
                if night and self._bed[0] != night:
                    self._bed = [night, 0, 0.0]
                if night and self._bed[1] < BED_TIMES and now >= self._bed[2]:
                    return k
            elif not quiet:
                if k in self.again:
                    if now >= self.again[k]:
                        return k
                elif self.present[k] >= minutes(self.get, k) * MINUTE:
                    return k
        return None

    def tick(self, m: Moment) -> Optional[str]:
        """A line to say now, or None."""
        self._count(m)
        if m.busy:
            self._free_since = None
        elif self._free_since is None:
            self._free_since = m.now
        kind = self._due(m.now) if self.may_speak(m.now) else None
        return self._say(kind, m.now) if kind else None

    def may_speak(self, now: float) -> bool:
        """A quiet moment, and long enough after the last thing of this sort."""
        return self._free_since is not None and now - self._free_since >= SETTLE and not 0 <= now - self._shown_at < APART

    def spoke(self, now: float):
        """She has said something else of this sort (the weekly summary)."""
        self._shown_at = now

    def _say(self, kind: str, now: float) -> str:
        self._shown_at = now
        self.asked = (kind, now)
        self.again.pop(kind, None)
        t = datetime.fromtimestamp(now)
        line = self.lines.pick(kind, without=() if self.sat >= 30 * MINUTE else ("span",),
                               span=span(self.sat), clock=f"{t.hour}点" + (f"{t.minute}分" if t.minute else ""))
        if kind == "sleep":
            self._bed[1] += 1
            self._bed[2] = now + BED_AGAIN
        else:
            self.present[kind] = 0.0
            if kind == "sit":                       # who gets up rests the eyes too
                self.present["eyes"] = 0.0
                self.again.pop("eyes", None)
        return line

    # ------------------------------------------------------------------ the user's answer
    def answer(self, text: str, now: float) -> Optional[str]:
        """What she says to 「好了」 or 「等会儿」; None: the words are about something else."""
        said = reading(text)
        if not self.asked or not said or not 0 <= now - self.asked[1] <= ANSWER_WITHIN:
            return None
        kind, self.asked = self.asked[0], None
        if said == NOT_NOW:
            wait = LATER[kind]
            if kind == "sleep":
                self._bed[1] = min(self._bed[1], BED_TIMES - 1)     # asked for, so it comes
                self._bed[2] = now + wait * MINUTE
            else:
                self.again[kind] = now + wait * MINUTE
            return self.lines.pick("later", span=f"{wait}分钟")
        if kind == "sleep":
            self._bed[1] = BED_TIMES
            return self.lines.pick("goodnight")
        if kind == "sit":
            self.sat = 0.0
        return self.lines.pick("done")

    def had_break(self):
        """The user takes a break anyway (after a focus session)."""
        self.sat = 0.0
        for k in ("sit", "eyes"):
            self.present[k] = 0.0
            self.again.pop(k, None)


def first_time(line: str) -> str:
    return line + FIRST_TIME
