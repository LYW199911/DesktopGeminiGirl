import re
import time
from typing import Dict, Optional, Tuple


class CritiqueRateLimiter:
    """When she may comment on her own.

    With `adaptive` on, staying on the same thing makes her wait longer each time; something new
    gets the plain cooldown. Films and games keep changing, so they slow down less than a document.
    """
    STEPS_LIVELY = (1.0, 1.25, 1.5, 2.0)              # video, game
    STEPS_QUIET = (1.0, 2.0, 3.0, 4.0, 5.0)           # work, everything else
    LIVELY_PROCESSES = ("mumu", "ldplayer", "dnplayer", "bluestacks", "hd-player", "nox")   # phone games
    FORGET_AFTER = 30 * 60.0                          # a thing not commented on for this long is new again
    MAX_SILENT = 4                                    # after this many silent looks in a row she has to speak

    def __init__(self, cooldown_seconds: float = 45.0, adaptive: bool = True, clock=time.time):
        self.cooldown_seconds = cooldown_seconds
        self.adaptive = adaptive
        self.last_critique_time = 0.0
        self.last_title = ""
        self.last_scene = ""
        self.silent_runs = 0
        self._clock = clock
        self._seen: Dict[Tuple[str, str], list] = {}  # what → [comments in a row, time of the last]

    @staticmethod
    def _key(scene: str, title: str, process: str) -> Tuple[str, str]:
        """The thing itself: a project, a video, a game, not the exact window title."""
        name = title or ""
        try:
            from .activity_log import clean_title
            source, content = clean_title(process or "", name, scene)
            name = f"{source}|{content}"
        except Exception:
            pass
        # counters and progress marks change by themselves: "(3) …", "● …", "45% …"
        name = re.sub(r"[(（\[]\d+\+?[)）\]]|\d+\s*%", "", name)
        return scene, re.sub(r"[^\w|]+", " ", name).strip().lower()

    def wait_for(self, scene: str, window_title: str, process: str = "") -> float:
        """Seconds that must have passed since the last comment on this."""
        if not self.adaptive:
            same = window_title == self.last_title
            return self.cooldown_seconds * (1.5 if same else 1.0)
        seen = self._seen.get(self._key(scene, window_title, process))
        if not seen or self._clock() - seen[1] > self.FORGET_AFTER:
            return self.cooldown_seconds
        lively = scene in ("video", "game") or (process or "").lower().startswith(self.LIVELY_PROCESSES)
        steps = self.STEPS_LIVELY if lively else self.STEPS_QUIET
        return self.cooldown_seconds * steps[min(seen[0], len(steps) - 1)]

    def should_trigger_auto(self, scene: str, window_title: str, process: str = "") -> bool:
        now = self._clock()
        if now - self.last_critique_time < self.cooldown_seconds:
            return False
        last = self.last_critique_time
        if self.adaptive:
            seen = self._seen.get(self._key(scene, window_title, process))
            last = seen[1] if seen else 0.0
        return now - last >= self.wait_for(scene, window_title, process)

    def record_critique(self, scene: str, window_title: str, process: str = ""):
        now = self._clock()
        self.last_critique_time = now
        self.last_title = window_title
        self.last_scene = scene
        self._seen = {k: v for k, v in self._seen.items() if now - v[1] <= self.FORGET_AFTER}
        seen = self._seen.setdefault(self._key(scene, window_title, process), [0, now])
        seen[0] += 1
        seen[1] = now

    # ---- silence ----
    def may_stay_silent(self) -> bool:
        return self.adaptive and self.silent_runs < self.MAX_SILENT

    def record_outcome(self, silent: bool):
        self.silent_runs = self.silent_runs + 1 if silent else 0

    def user_engaged(self):
        """The user talked to her: she may be livelier again."""
        self._seen.clear()
        self.silent_runs = 0

    def reset_cooldown(self):
        self.last_critique_time = 0.0
