"""What she does about a desktop pet of another program: she greets it, goes over, talks to it, makes room.

All of it is hers alone; the other one does not know her and never answers, and her lines are written that way. No AI,
no quota, no Qt. ui/neighbour.py tells `Neighbour.step` about once a second where both are and does what it answers:
    ("say", emotion, words, gesture or "")
    ("look",)       she looks at it
    ("go",)         she goes and stands beside it
    ("aside",)      the same, because they stand on the same spot"""
from __future__ import annotations

import random
import time
from collections import deque
from typing import Callable, Optional

from .pet_chat import BESIDE, FAR, NEAR, SAME_SPOT, Seen, distance

# Seconds
SURE = 3.0                      # so long there before it counts, and so long gone
HELLO_AGAIN = 1800.0            # the same one is greeted again
HELLO_LATE = 180.0              # she was busy: later than this she says nothing any more
STAYED = 60.0                   # it was there at least so long: worth a goodbye
FIRST_IDEA = (300.0, 720.0)
NEXT_IDEA = (1200.0, 2400.0)
LATER = (120.0, 300.0)          # something is full screen, or nobody is there
CLOSE_GAP = 600.0               # between two lines about it having come close
TALK_GAP = 60.0                 # between any two of her lines to it
SPOT_FOR = 3.0
ASIDE_AGAIN = 30.0
GO_FOR = 40.0
CALM = 8.0                      # after she was busy

# {b}: the other one's name
LINES = {
    "hello": (("curious", "咦，桌面上来新朋友了？你好呀，{b}~", "wave"),
              ("confident", "{b}是吧？这块桌面是本喵先来的，分你一半好了。", "hips"),
              ("happy", "哇，{b}！以后我们就是邻居啦。", "wave"),
              ("shy", "那个……{b}，要不要一起晒太阳？", "shy")),
    "bye": (("sad", "{b}走了……桌面一下子空了一块。", ""),
            ("confident", "{b}下班了？那本喵继续看家。", "hips"),
            ("happy", "{b}拜拜，下次再来玩呀~", "wave")),
    "close": (("curious", "{b}，靠这么近，是有悄悄话要说吗？", ""),
              ("smirk", "嘿嘿，{b}，戳你一下。", "poke"),
              ("shy", "{b}过来了……本喵先把尾巴收一收。", "shy")),
    "chat": (("curious", "{b}，你平时都在看什么呀？", ""),
             ("smirk", "{b}不说话，本喵就当你同意了。", "hips"),
             ("happy", "{b}，给你比个心，不用还~", "heart"),
             ("hungry", "{b}，爆米花分你一半。……你不吃？那本喵吃了。", "popcorn"),
             ("helpless", "跟{b}聊天好省力，都是本喵在说。", ""),
             ("confident", "{b}，石头剪刀布！你没出，算本喵赢。", "rps"),
             ("curious", "{b}，你那边的任务栏暖和吗？", ""),
             ("sleepy", "{b}站了好久都不累，本喵可要打哈欠了。", "rub_eye"),
             ("love", "有{b}在旁边，桌面热闹多了。", "")),
}


class Neighbour:
    """`disturbs`: true if a line would be in somebody's way just now."""

    def __init__(self, now: Callable[[], float] = time.monotonic, rng=None, disturbs: Callable[[], bool] = lambda: False):
        self.now, self.rng, self.disturbs = now, rng or random.Random(), disturbs
        self.name = ""                              # of the one that is there, once it counts
        self._new, self._new_since = "", 0.0
        self._since = self._gone_since = None
        self._greeted = {}                          # name -> when
        self._hello_until: Optional[float] = None
        self._idea_at = self._calm_at = self._go_until = self._aside_at = 0.0
        self._talk_at = self._close_at = 0.0        # not before
        self._was_far = False
        self._spot_since: Optional[float] = None
        self._told = deque(maxlen=6)

    def step(self, name: str, me: Seen, other: Optional[Seen], quiet: bool = False, can_go: bool = True) -> list:
        """name: "" while there is no other pet. other: None if nobody can tell where it stands (its window covers
        the whole screen). quiet: she is busy, asleep or not to chat."""
        t = self.now()
        if quiet:
            self._calm_at, self._go_until = t + CALM, 0.0
        if name != self.name:
            gone = self._changes(t, name, quiet)
            if gone or not self.name or not name:
                return gone
        else:
            self._new, self._gone_since = "", None
        if not self.name:
            return []
        d = distance(me, other) if other is not None else None

        # Not on top of each other: it does not know her, so it is always she who makes room
        if d is not None and d < SAME_SPOT and me.free and other.still and can_go:
            self._spot_since = t if self._spot_since is None else self._spot_since
            if t - self._spot_since >= SPOT_FOR and t >= self._aside_at:
                self._spot_since, self._aside_at = None, t + ASIDE_AGAIN
                return [("aside",)]
        else:
            self._spot_since = None
        if d is not None and d > FAR:
            self._was_far = True
        if quiet or t < self._calm_at or t < self._talk_at:
            return []

        if self._hello_until is not None:
            if t > self._hello_until:
                self._hello_until = None
            elif not self.disturbs():
                self._hello_until, self._was_far = None, False
                self._greeted[self.name] = t
                return self._say("hello", t)
            return []
        if self._go_until:                          # on her way over, with something to say
            if d is None or d <= BESIDE * 1.2 and me.still or t >= self._go_until:
                there = d is not None and d <= NEAR
                self._go_until, self._was_far = 0.0, False
                return self._say("chat", t) if there else []
            return []
        if d is not None and d < NEAR and self._was_far and me.still and other.still:
            self._was_far = False                   # the user has put them together, or it came over by itself
            if t < self._close_at or self.disturbs():
                return [("look",)]
            self._close_at = t + CLOSE_GAP
            return self._say("close", t)
        if t >= self._idea_at and me.free:
            if self.disturbs():
                self._idea_at = t + self.rng.uniform(*LATER)
                return []
            self._idea_at = t + self.rng.uniform(*NEXT_IDEA)
            if d is not None and d > BESIDE and me.screen == other.screen and can_go:
                self._go_until = t + GO_FOR
                return [("go",)]
            return self._say("chat", t)
        return []

    def _changes(self, t: float, name: str, quiet: bool) -> list:
        """Another one than before, or none: only after a while, windows flicker."""
        if name:
            if self._new != name:
                self._new, self._new_since = name, t
            if t - self._new_since < SURE:
                return []
            self.name, self._since, self._new, self._gone_since = name, t, "", None
            self._idea_at, self._go_until, self._spot_since = t + self.rng.uniform(*FIRST_IDEA), 0.0, None
            again = self._greeted.get(name)
            self._hello_until = t + HELLO_LATE if again is None or t - again >= HELLO_AGAIN else None
            return []
        self._new = ""
        self._gone_since = t if self._gone_since is None else self._gone_since
        if t - self._gone_since < SURE:
            return []
        old, stayed = self.name, self._gone_since - self._since
        met = self._greeted.get(old, -1.0) >= self._since
        line = self._say("bye", t) if met and stayed >= STAYED and not quiet and t >= self._calm_at and not self.disturbs() else []
        self.name, self._gone_since, self._hello_until, self._go_until = "", None, None, 0.0
        return line

    def _say(self, when: str, t: float) -> list:
        self._talk_at = t + TALK_GAP
        fresh = [x for x in LINES[when] if x not in self._told] or list(LINES[when])
        emotion, words, gesture = one = self.rng.choice(fresh)
        self._told.append(one)
        return [("look",), ("say", emotion, words.replace("{b}", self.name), gesture)]
