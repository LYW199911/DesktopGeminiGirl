"""What two pets on one desktop do together: greet, chat, sit side by side, make room for each other.

Rules and lines of its own: no AI, no quota and no Qt; `script` may hold a talk somebody else has written. ui/second_pet.py tells `Together.step` a few times a
second where both are and does what it answers, a list of:
    ("say", who, text, gesture or "", seconds)      who: "a" the main pet, "b" the second one
    ("hush",)       the talk was broken off: its bubble goes away
    ("look",)       they look at each other
    ("wave",)       a short greeting without words
    ("go",)         b goes and stands beside a
    ("sit",)        both sit down where they are
    ("aside",)      b makes room, they stand on the same spot"""
from __future__ import annotations

import random
import time
from collections import deque
from typing import Callable, List, NamedTuple, Optional, Tuple

# In widths of a body, from middle to middle
SAME_SPOT = 0.75
BESIDE = 1.7
NEAR = 2.4
FAR = 3.6
LEVEL = 1.7                     # up or down
# Seconds
APART = 40.0                    # so long away before it is worth a greeting again
TALK_GAP = 600.0                # at least, from one talk to the next
FIRST_IDEA = (240.0, 600.0)     # after the start one of them has an idea: a chat, or sitting down together
NEXT_IDEA = (720.0, 1500.0)
GO_FOR = 60.0                   # b gives up if she is not there by then
GO_AGAIN = 5.0
SPOT_FOR = 1.2                  # so long on the same spot before b makes room
CALM = 6.0                      # after the main pet was busy
SCRIPT_AHEAD = 45.0             # so long before an idea a talk is written for it
DISTURBED = (90.0, 240.0)       # something is full screen, or nobody is there: later

# (when, lines); a line: (who, text, gesture of ui.dynamic_pet_widget.GESTURE_KEYS or "")
TALKS: Tuple[Tuple[str, Tuple[Tuple[str, str, str], ...]], ...] = (
    ("meet", (("b", "{a}！我来找你玩啦~", "wave"), ("a", "哼，来得正好，本喵刚好有空。", "hips"))),
    ("meet", (("a", "咦，{b}？你怎么过来了？", ""), ("b", "那边太安静了，想你了嘛。", "heart"), ("a", "……好、好吧，准你站这儿。", "shy"))),
    ("meet", (("b", "报告！{b}前来报到！", "wave"), ("a", "嗯，站直一点，尾巴收好。", ""))),
    ("meet", (("a", "哟，{b}，好久不见喵。", "wave"), ("b", "才一小会儿啦！", ""), ("a", "一小会儿也算好久。", ""))),
    ("meet", (("b", "嘿嘿，抓到你啦。", "poke"), ("a", "喵？！不许突然冒出来！", ""))),
    ("morning", (("b", "早上好呀，{a}~", "wave"), ("a", "早……再让本喵眯五分钟。", "rub_eye"), ("b", "你五分钟前也是这么说的。", ""))),
    ("morning", (("a", "早饭吃什么好呢？", ""), ("b", "小鱼干！", "fish"), ("a", "英雄所见略同。", "hips"))),
    ("noon", (("b", "肚子咕咕叫了……", ""), ("a", "到饭点了，先把饭吃了再说。", ""))),
    ("night", (("b", "这么晚了，还不睡吗？", "rub_eye"), ("a", "屏幕还亮着，本喵得守着。", ""), ("b", "那我陪你一起守。", "heart"))),
    ("night", (("a", "夜里的桌面好安静喵。", ""), ("b", "安静得能听见风扇在转。", ""))),
    ("chat", (("b", "{a}，你说鼠标是老鼠吗？", ""), ("a", "本喵追过，不好吃。", ""), ("b", "原来你真的追过……", ""))),
    ("chat", (("a", "你站在这儿，任务栏都热闹了。", ""), ("b", "那我以后常来！", "heart"))),
    ("chat", (("b", "你的尾巴今天好蓬松。", ""), ("a", "那当然，梳了一早上。", "hips"))),
    ("chat", (("b", "石头剪刀布，输的去打扫回收站！", "rps"), ("a", "……本喵才不跟你赌。", ""))),
    ("chat", (("a", "那个窗口开了好久都没关。", ""), ("b", "说不定是舍不得关。", ""), ("a", "人类真难懂喵。", ""))),
    ("chat", (("b", "我刚才数了一遍桌面图标。", ""), ("a", "多少个？", ""), ("b", "数到一半忘了……", "hide"))),
    ("chat", (("a", "阿嚏！", "sneeze"), ("b", "是不是有人在想你？", ""), ("a", "想本喵的人可多了。", "hips"))),
    ("chat", (("b", "要不要一起吃爆米花？", "popcorn"), ("a", "分本喵一半，不，一大半。", ""))),
    ("chat", (("a", "{b}，你最近是不是胖了？", ""), ("b", "是像素变多了！", ""), ("a", "噗。", ""))),
    ("chat", (("b", "如果我们掉进回收站怎么办？", ""), ("a", "点一下还原就好了，别怕。", ""))),
    ("chat", (("b", "{a}，你有什么愿望吗？", ""), ("a", "多一点小鱼干，少一点弹窗。", ""), ("b", "我也是！", "flag"))),
    ("chat", (("a", "嘘——人家在忙，小声点。", ""), ("b", "（小小声）好的喵。", "hide"))),
    ("chat", (("b", "我给你比个心~", "heart"), ("a", "哼，收、收下了。", "shy"))),
    ("sit", (("b", "坐着真舒服~", ""), ("a", "偶尔歇一会儿也不错喵。", ""))),
    ("sit", (("a", "往那边挪一点，挤到本喵了。", ""), ("b", "挤一挤才暖和嘛。", ""))),
    ("sit", (("b", "这里的风景真好。", ""), ("a", "你说的是壁纸吧。", ""))),
    ("sit", (("b", "{a}，你在看什么？", ""), ("a", "看云。", ""), ("b", "屏幕里哪有云……啊，网盘！", ""))),
)


def day_part(hour: int) -> str:
    return "morning" if 6 <= hour < 10 else "noon" if 11 <= hour < 13 else "night" if hour >= 22 or hour < 5 else ""


def reading_time(text: str) -> float:
    return max(2.6, min(6.0, 1.5 + 0.18 * len(text)))


class Seen(NamedTuple):
    """One pet, in Qt's coordinates."""
    screen: str
    x: float                    # her middle
    y: float                    # her soles
    body: float                 # how wide she is
    still: bool = True          # not carried, not on her way, not hiding
    free: bool = True           # and with nothing to do: she can wave, sit down or go somewhere


def distance(a: Seen, b: Seen) -> float:
    """From middle to middle in widths of a body; far away on another screen or on another level."""
    body = max(1.0, (a.body + b.body) / 2)
    if a.screen != b.screen or abs(a.y - b.y) > LEVEL * body:
        return 99.0
    return abs(a.x - b.x) / body


class Together:
    """`disturbs` is asked before they begin anything: true if it would be in somebody's way just now."""

    def __init__(self, now: Callable[[], float] = time.monotonic, rng=None, hour: Callable[[], int] = None,
                 disturbs: Callable[[], bool] = lambda: False):
        self.now, self.rng, self.disturbs = now, rng or random.Random(), disturbs
        self.hour = hour or (lambda: time.localtime().tm_hour)
        t = now()
        self._away_since: Optional[float] = t - 2 * APART       # the first time they meet they say hello
        self._talk_at = t                   # not before
        self._idea_at = t + self.rng.uniform(*FIRST_IDEA)
        self._calm_at = t + 2.0
        self._spot_since: Optional[float] = None
        self._plan: Optional[Tuple[str, float]] = None          # (what to do once b is there, until when)
        self._go_at = 0.0
        self._lines: List[Tuple[str, str, str]] = []            # of the talk that is going on
        self._line_at = 0.0
        self._sit_talk_at: Optional[float] = None
        self._told = deque(maxlen=9)
        self.script: Optional[Tuple[tuple, float]] = None       # (lines of a talk like those in TALKS, good until when)
        self.lively = 1.0                   # x the time until the next idea

    @property
    def talking(self) -> bool:
        return bool(self._lines) or self.now() < self._line_at

    def wants_script(self) -> bool:
        """They will have something to talk about before long."""
        return self.script is None and not self.talking and self._idea_at - self.now() < SCRIPT_AHEAD and self.now() + SCRIPT_AHEAD >= self._talk_at

    def step(self, a: Seen, b: Seen, quiet: bool = False, fixed: bool = False, can_go: bool = True) -> list:
        """quiet: the main pet is busy or asleep, or they are not to do anything. fixed: b must not leave her
        place, not even by a hop. can_go: b may walk or fly."""
        t, d = self.now(), distance(a, b)
        still = a.still and b.still
        if d < FAR:
            greet = d < NEAR and still and self._away_since is not None
        else:
            greet = False
            self._away_since = t if self._away_since is None else self._away_since
        if quiet:
            self._calm_at, self._plan, self._sit_talk_at = t + CALM, None, None

        # Room for both comes first
        if fixed or not still or d >= SAME_SPOT:
            self._spot_since = None
        else:
            self._spot_since = t if self._spot_since is None else self._spot_since
            if t - self._spot_since >= SPOT_FOR:
                self._spot_since = None
                return self._break_off() + [("aside",)]
            return []

        if self.talking:
            if quiet or not still or d > FAR:
                return self._break_off()
            return self._go_on(t)
        if quiet or t < self._calm_at:
            return []

        if greet:
            away, self._away_since = t - self._away_since, None
            if away < APART:
                return []
            self._plan = None
            if self.disturbs():
                return []
            if t < self._talk_at:
                return [("look",), ("wave",)] if a.free and b.free else [("look",)]
            return self._begin("meet", t)

        if self._sit_talk_at is not None and t >= self._sit_talk_at:
            self._sit_talk_at = None
            return self._begin("sit", t) if still and d < NEAR and t >= self._talk_at else []

        if self._plan:
            return self._carry_out(t, d, a, b, can_go)
        if t >= self._idea_at and still and a.free and b.free:
            if self.disturbs():
                self._idea_at = t + self.rng.uniform(*DISTURBED)
                return []
            self._idea_at = t + self.lively * self.rng.uniform(*NEXT_IDEA)
            self._plan, self._go_at = ("sit" if self.rng.random() < 0.45 else "chat", t + GO_FOR), t
            return self._carry_out(t, d, a, b, can_go)
        return []

    def _carry_out(self, t: float, d: float, a: Seen, b: Seen, can_go: bool) -> list:
        what, until = self._plan
        if t >= until:
            self._plan = None
        elif not b.free or not a.still:
            pass                            # on her way, or the other one is just going somewhere
        elif d <= (BESIDE if can_go else NEAR):
            self._plan = None
            if what == "sit" and a.free:
                self._sit_talk_at = t + self.rng.uniform(4.0, 8.0)
                return [("look",), ("sit",)]
            return self._begin("chat", t) if t >= self._talk_at else [("look",), ("wave",)]
        elif not can_go:
            self._plan = None
        elif t >= self._go_at:
            self._go_at = t + GO_AGAIN
            return [("go",)]
        return []

    # ---- a talk ----
    def _pick(self, when: str):
        """One they have not had lately; now and then one for the time of day."""
        if self.script and when in ("chat", "sit"):
            (lines, until), self.script = self.script, None
            if self.now() < until:
                return lines
        kinds = {when}
        part = day_part(self.hour())
        if part and when in ("meet", "chat") and self.rng.random() < 0.35:
            kinds = {part}
        for group in (kinds, {when}):
            fresh = [i for i, (k, _) in enumerate(TALKS) if k in group and i not in self._told]
            if fresh:
                break
        else:
            fresh = [i for i, (k, _) in enumerate(TALKS) if k == when and i != self._told[-1]]
        i = self.rng.choice(fresh)
        self._told.append(i)
        return TALKS[i][1]

    def _begin(self, when: str, t: float) -> list:
        self._lines, self._line_at = list(self._pick(when)), t
        self._talk_at = t + TALK_GAP
        return [("look",)] + self._go_on(t)

    def _go_on(self, t: float) -> list:
        if t < self._line_at or not self._lines:
            return []
        who, text, gesture = self._lines.pop(0)
        seconds = reading_time(text)
        self._line_at = t + seconds + 0.5
        return [("say", who, text, gesture, seconds)]

    def _break_off(self) -> list:
        was = self.talking
        self._lines, self._line_at = [], 0.0
        return [("hush",)] if was else []
