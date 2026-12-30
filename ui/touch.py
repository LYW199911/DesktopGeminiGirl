"""She feels the mouse: a click on some part of her, or stroking (to and fro over one place, no button held).

Each pet has its own Touch. The pet says what is under the mouse (`touch_part`), shows the reaction (`touch_react`)
and when she may be stroked (`may_be_stroked`). Her words are written here; no AI is asked."""
from __future__ import annotations

import random
import time
from collections import Counter, deque
from urllib.parse import urlsplit

from PyQt6.QtWidgets import QApplication

from brain import relationship

# Parts that count as one place while she is stroked; the face and "keep_off" only take clicks
PLACE = {"ear_L": "top", "ear_R": "top", "head": "top", "hair": "top", "hand": "hand", "belly": "belly", "tail": "tail", "leg": "leg"}
LOOK = 0.04                 # s; what is under the mouse is asked at most this often
RUB, TURNS = 0.6, 2         # s and changes of direction that make it stroking, not passing by
TURN_WITHIN = 1.2           # s; so soon after the last change of direction the next one belongs to it
REST, OFF = 0.5, 0.35       # s the mouse may rest, or be off the place
SAME = 4.0                  # s between two clicks on the same part that belong together
TIRED = {"keep_off": 3}     # from so many of them on she complains
TIRED_ELSE = 4
GAP, GAP_TIRED = 40.0, 12.0     # s she says nothing more about it
SHOWN_MS = 4000
ELSEWHERE = 2               # clicks in a row on other parts than the one she is speaking about: she drops that line for a new one
HEARD = 2.0                 # s a line stays at least, before the next one takes its place

# (now and then, when it goes on, while she is stroked). 「主人」 becomes whatever she calls the user.
LINES = {
    "main": {
        "ear": (("耳朵会痒的喵！", "轻点，耳朵可灵了喵。", "嗯？耳朵后面，再往左一点。"),
                ("耳朵要被你戳歪了喵！", "再戳耳朵，本喵就当没听见你说话。", "耳朵不是按钮，按多少下都一样喵。"),
                ("唔……耳朵后面，挺会挑地方的嘛。", "呼噜……就这里，别停喵。")),
        "head": (("嗯哼，准你摸头喵。", "干嘛，本喵头上有东西？", "头顶是本喵的宝座，要轻轻的。"),
                 ("别敲啦，再敲就变笨了喵！", "咚咚咚的，本喵的头又不是门。", "停！要摸就好好摸，不许敲。"),
                 ("呼噜呼噜……才没有很舒服喵。", "哼，手法还行，再摸一会儿。", "主人今天很闲嘛……继续喵。")),
        "hair": (("别弄乱，本喵梳了好久的喵。", "头发好看吧？只能看一下下。"),
                 ("都打结了喵，你来梳！", "再扯头发，本喵可要生气了。"),
                 ("顺着摸，对，就是这样喵。", "嗯……梳得还不错。")),
        "face": (("别戳脸喵。", "唔，脸上有米粒吗？", "看什么看，没见过这么可爱的猫？"),
                 ("脸都被你戳扁了喵！", "再戳，本喵就咬手指了哦。", "哼，脸不给戳了。"), ()),
        "hand": (("要握手吗？给你三秒喵。", "爪子借你一下，要还的。"),
                 ("爪子要被你按麻了喵！", "握手一次就够了，主人。"),
                 ("爪子暖乎乎的吧？", "牵一会儿也不是不行喵。")),
        "belly": (("喂，肚子可是要害喵！", "咕……不是肚子叫，你听错了。"),
                  ("再戳肚子，本喵就要蹬人了喵！", "晚饭都要被你戳出来了。"),
                  ("嘿、嘿嘿……痒，停一下喵！", "只给揉一小会儿哦。")),
        "tail": (("尾巴不是玩具喵！", "别碰，尾巴自己会动的。", "抓到尾巴也没有奖励喵。"),
                 ("再玩尾巴，本喵就把它藏起来！", "尾巴要罢工了喵，都怪你。", "够啦够啦，尾巴累了。"),
                 ("尾巴才没有在高兴，是它自己要晃的。", "唔，毛要顺着摸喵。")),
        "leg": (("别挠，痒喵！", "干嘛，想绊倒本喵？"),
                ("再闹，本喵就踩你的光标了。", "腿站累了，你还来捣乱喵。"),
                ("痒、痒死了喵，换个地方！",)),
        "keep_off": (("不许乱摸喵！", "喂！手拿开喵！", "这里禁止通行，绕路喵。", "没礼貌，手放好！"),
                     ("说了不许就是不许喵！", "再来就不理你了，本喵认真的。", "罚你面壁十秒，手背到后面去！", "才没有脸红，是被你气的喵！"), ()),
    },
    "sunny": {
        "": (("诶？找我吗？", "哇，被点到了。", "嘿嘿，我在呢。"), ("唔，点了好多下呀，是在数数吗？", "慢一点嘛，我要晕了。"),
             ("好舒服呀……我都要睡着了。", "主人的手暖暖的。")),
        "tail": (("呀，尾巴自己动了！",), ("尾巴说它想歇一会儿。",), ("尾巴好像很喜欢你诶。",)),
        "keep_off": (("呀！这里不可以的。", "不行不行，会生气的哦。"), ("我真的要生气了哦！", "不可以就是不可以，我要躲起来了。"), ()),
    },
    "tease": {
        "": (("干嘛干嘛，想人家啦？", "戳一下收费一条小鱼干哦。"), ("哟，手指停不下来啦？", "再戳，人家就去告状咯。"),
             ("嘻嘻，手法不错嘛，再来。", "这么会摸，练过吧？")),
        "tail": (("抓尾巴？你抓不住的啦。",), ("尾巴说你好烦哦，嘻嘻。",), ("痒痒痒，尾巴投降啦！",)),
        "keep_off": (("喂喂，手往哪儿放呢，拿开！", "这里不行，想都别想。"), ("再来人家可真翻脸了！", "警告一次，没有第二次哦。"), ()),
    },
    "calm": {
        "": (("有事？", "嗯。", "……看到了。"), ("够了。", "你很闲。"), ("……还行。", "别告诉别人。")),
        "tail": (("别动尾巴。",), ("尾巴，还我。",), ("……它自己晃的。",)),
        "keep_off": (("不行。手拿开。", "别碰。"), ("最后一次警告。", "我走开了。"), ()),
    },
    "custom": {                             # (how she speaks is not known: plain words)
        "": (("嗯？怎么了？", "我在。"), ("好啦，别点了。", "点太多下啦。"), ("嗯，挺舒服的。",)),
        "keep_off": (("不行，手拿开。", "这里不可以碰。"), ("说了不可以！", "再这样我要生气了。"), ()),
    },
}
ONCE, AGAIN, STROKED = 0, 1, 2


def lines(who: str, part: str, kind: int) -> tuple:
    hers = LINES.get(who) or LINES["custom"]
    part = "ear" if part.startswith("ear") else part
    return (hers.get(part) or hers.get("") or ((), (), ()))[kind]


class _Axis:
    """Changes of direction along x or y, each way at least `least` long."""

    def __init__(self):
        self.far, self.way, self.began, self.turns, self.since = None, 0, 0.0, deque(), 0.0

    def moved(self, t: float, v: float, least: float):
        if self.far is None:
            self.far, self.began = v, t
        d = v - self.far
        if self.way and d * self.way > 0:
            self.far = v
        elif abs(d) >= least:
            if self.way:
                if not self.turns:
                    self.since = max(self.began, t - 0.4)       # (a long way to her is not yet stroking)
                self.turns.append(t)
            self.far, self.way, self.began = v, (1 if d > 0 else -1), t
        self.forget(t)

    def forget(self, t: float):
        if self.turns and t - self.turns[-1] > TURN_WITHIN:
            self.turns.clear()

    def rubs(self, t: float) -> bool:
        return len(self.turns) >= TURNS and t - self.since >= RUB


class Strokes:
    """`part`: what is being stroked, or "". Fed with every move of the mouse; `looked` now and then."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.part, self._place, self._off = "", "", None
        self._axes, self._parts, self._last = (_Axis(), _Axis()), deque(maxlen=12), None

    def looked(self, t: float, part: str):
        """This is under the mouse now."""
        place = PLACE.get(part, "")
        if place and place == self._place:
            self._off = None
        elif not self._place:
            self._place = place
        else:                               # over her face, a gap between two locks, another part: for a moment only
            self._off = t if self._off is None else self._off
            if t - self._off > OFF:
                self.reset()
                self._place = place
        if place and place == self._place:
            self._parts.append(part)

    def moved(self, t: float, x: float, y: float, least: float):
        if self._last is not None and t - self._last > REST:
            place = self._place
            self.reset()
            self._place = place
        self._last = t
        for axis, v in zip(self._axes, (x, y)):
            axis.moved(t, v, least)
        self._judge(t)

    def tick(self, t: float):
        """(a mouse that rests, or has left her, reports nothing)"""
        if self._last is not None and t - self._last > REST:
            self.reset()
        elif self.part:
            for axis in self._axes:
                axis.forget(t)
            self._judge(t)

    def _judge(self, t: float):
        on = self._place and self._parts and any(a.rubs(t) for a in self._axes)
        self.part = Counter(self._parts).most_common(1)[0][0] if on else ""


class Touch:
    def __init__(self, pet):
        self.pet = pet
        self.say = lambda line, instead=False: False    # listen() puts the way to her voice here; False: not now
        self.speaking = lambda: False       # and this: a line of hers about a touch can still be seen or heard
        self.line = None                    # set by speak()
        self._about, self._said_at, self._elsewhere, self._elsewhere_at = "", -99.0, 0, -99.0      # that line, and the clicks on other parts since
        self._strokes, self._was = Strokes(), None
        self._seen = self._looked = self._feeling = 0.0
        self._part, self._stroked_since, self._told = "", 0.0, False
        self._clicks, self._click_part, self._click_at = 0, "", -99.0
        self._words = None                  # (when, part, kind, instead of the line before): what she is about to say
        self._quiet = {"any": -99.0, "tired": -99.0}
        self._recent = deque(maxlen=6)

    @property
    def on(self) -> bool:
        return bool(self.pet.config_mgr.get("touch_reactions_enabled", True))

    # ---- clicks ----
    def click(self, pos) -> str:
        """Pressed and let go at the same place. The part of her, or ""."""
        self.end()
        part = self.pet.touch_part(pos)
        if part:
            self._clicked(part)
        return part

    def _clicked(self, part: str):
        now = time.perf_counter()
        self._clicks = self._clicks + 1 if part == self._click_part and now - self._click_at < SAME else 1
        self._click_part, self._click_at = part, now
        if self.pet.touch_react(part, "click", 0.0, 0.0) is False:
            return                          # she takes no notice, so she says nothing either
        tired = self._clicks >= TIRED.get(part, TIRED_ELSE)
        if self._moved_on(part, now):
            self._words = max(now, self._said_at + HEARD), part, AGAIN if tired else ONCE, True
        elif self._words and self._words[3]:
            pass                            # (that one is still to come)
        elif tired or random.random() < (0.6 if part == "keep_off" else 0.25):
            # (after the time for a second click: a double click is something else)
            self._words = now + QApplication.doubleClickInterval() / 1000.0, part, AGAIN if tired else ONCE, False

    def _moved_on(self, part: str, now: float) -> bool:
        """She is still speaking about one part, and the user keeps clicking elsewhere."""
        if _name(part) == self._about or not self.speaking():
            self._elsewhere = 0
            return False
        self._elsewhere = self._elsewhere + 1 if self._elsewhere and now - self._elsewhere_at < SAME else 1
        self._elsewhere_at = now
        return self._elsewhere >= ELSEWHERE

    def double(self, pos) -> bool:
        """The second click of a double click. True: it is one more poke, not a double click that pleases her."""
        now, part = time.perf_counter(), self.pet.touch_part(pos)
        if part and part != "keep_off" and _name(part) != self._about and self.speaking():
            self._clicked(part)             # quickly somewhere else while she speaks
            return True
        if part == "keep_off" or part and self._clicks > 1 and part == self._click_part and now - self._click_at < SAME:
            self._clicked(part)
            return True
        self._words = None
        if self._click_part:
            self.pet.touch_react(self._click_part, "end", 0.0, 0.0)
        self._clicks, self._click_part, self._click_at = 2, part, now       # (clicks that follow are pokes)
        return False

    # ---- stroking ----
    def moved(self, pos, where):
        """The mouse, no button held, at `pos` of her window and `where` on the desktop."""
        t = time.perf_counter()
        if t - self._seen < 0.007:          # (a mouse may report 1000 times a second)
            return
        self._seen = t
        if t - self._looked >= LOOK:
            self._looked = t
            if not self.on or not self.pet.may_be_stroked():
                self.end()
                return
            self._strokes.looked(t, self.pet.touch_part(pos))
        self._strokes.moved(t, where.x(), where.y(), max(8.0, 22.0 * getattr(self.pet, "scale_factor", 0.6)))
        self._feel(t, where)

    def tick(self):
        """At each step of hers."""
        t = time.perf_counter()
        if self._strokes._last is not None:
            self._strokes.tick(t)
            if self._part and not self.pet.may_be_stroked():
                self.end()
            self._feel(t, None)
        if self._words and t >= self._words[0]:
            (_, part, kind, instead), self._words = self._words, None
            self._speak(t, part, kind, instead)

    def _feel(self, t: float, where):
        part = self._strokes.part
        if part != self._part:
            if self._part:
                self.pet.touch_react(self._part, "end", 0.0, 0.0)
            if part and not self._part:
                self._stroked_since, self._told = t, False
                self._was = where
            self._part, self._feeling = part, 0.0
        if part and where is not None and t - self._feeling >= LOOK:
            d = where - self._was if self._was is not None else where - where
            self._was, self._feeling = where, t
            notices = self.pet.touch_react(part, "stroke", d.x(), d.y()) is not False
            if notices and not self._told and t - self._stroked_since > 1.5:
                self._told = True
                if random.random() < 0.4:
                    self._words = self._words or (t, part, STROKED, False)

    def end(self):
        """No more stroking (she is picked up, clicked, put to sleep)."""
        self._strokes.reset()
        if self._part:
            self.pet.touch_react(self._part, "end", 0.0, 0.0)
            self._part = ""

    def forget(self):
        """What she was going to say about the last click."""
        self._words = None

    @property
    def stroking(self) -> bool:
        return bool(self._part)

    # ---- words ----
    def _speak(self, t: float, part: str, kind: int, instead: bool = False):
        """instead: in place of her line about another part, however short ago that was."""
        stern = kind == AGAIN or part == "keep_off"
        if not instead and (t - self._quiet["tired"] < GAP_TIRED or not stern and t - self._quiet["any"] < GAP):
            return
        said = lines(self.pet.touch_voice(), part, kind)
        fresh = [s for s in said if s not in self._recent] or list(said)
        if not fresh:
            return
        line = random.choice(fresh)
        if self.say(line, True) if instead else self.say(line):
            self._about, self._said_at, self._elsewhere = _name(part), t, 0
            self._recent.append(line)
            self._quiet = {"any": t, "tired": t}


# ---------------------------------------------------------------- her voice
def listen(controller, pet):
    """She may speak when she is touched."""
    if hasattr(pet, "touch"):
        pet.touch.say = lambda line, instead=False: speak(controller, pet, line, instead)
        pet.touch.speaking = lambda: hers_now(controller, pet)


def _name(part: str) -> str:
    """Both ears are one part."""
    return "ear" if part.startswith("ear") else part


def _shown(pet) -> str:
    """The last line in her bubble, also if bubbles are switched off."""
    return pet.last_critique_text if hasattr(pet, "last_critique_text") else pet.bubble._full_text


def hers_now(c, pet) -> bool:
    """What can be seen in her bubble or heard now is her line about a touch, and nobody has said anything since."""
    mine = pet.touch.line       # (her words, what the controller keeps as the last line)
    if mine is None or _shown(pet) != mine[0]:
        return False
    if pet.bubble.isVisible() and pet.bubble._full_text != mine[0]:
        return False
    if pet is c.pet:
        if c._last_line is not mine[1]:
            return False
        return bool(pet.bubble.isVisible() or c.speaker.is_playing())
    return bool(pet.bubble.isVisible())


def free_to_speak(c, pet, instead: bool = False) -> bool:
    """Nobody is talking, thinking or reading, and nothing is going on in which she keeps quiet.
    instead: her own line about a touch does not count."""
    from ui import companion
    keeper = getattr(c, "second_pet", None)
    other = getattr(keeper, "pet", None)
    live, picture = getattr(c, "live", None), getattr(c, "picture", None)
    face = getattr(c.pet, "face_capture", None)
    return not (live and live.running or face and face.on or picture and picture.busy or c._game_hwnd or c._is_sleeping
                or c._is_analyzing or c._voice_recording or c._voice_transcribing or c._code_dialog or c.click_consent.pending()
                or c.speaker.is_playing() and not (instead and pet is c.pet) or companion.keeps_quiet(c) or getattr(c.pet, "_api_thinking", False)
                or keeper is not None and (keeper._next or keeper._asking)
                or any(p.bubble.isVisible() and not (instead and p is pet) or p.interaction_dialog.isVisible() for p in (c.pet, pet, other) if p is not None))


def costs_nothing(cfg) -> bool:
    """Whether reading a line aloud is free with the voice that is set."""
    engine = cfg.get("tts_engine", "edge_tts") or "edge_tts"
    if engine == "openai_tts":
        return (urlsplit(str(cfg.get("tts_api_url", "") or "")).hostname or "") in ("127.0.0.1", "localhost", "::1")
    return engine in ("edge_tts", "hachimic")


def speak(c, pet, line: str, instead: bool = False) -> bool:
    """instead: her line about another part, if she is still at it, makes way."""
    instead = instead and hers_now(c, pet)
    if not free_to_speak(c, pet, instead):
        return False
    if instead:
        if pet is c.pet:
            c.speaker.cut_off()
        if hasattr(pet, "stop_speaking"):
            pet.stop_speaking()
    text = relationship.say(line, c.config_mgr.get)
    second = pet is not c.pet
    c.logger.critique(f"[{'第二只' if second else '被摸'}] {text}")
    pet.show_critique(text, duration_ms=SHOWN_MS)
    if second:                              # she has no voice; her mouth moves
        pet.set_speaking(int(min(3.0, 0.12 * len(text)) * 1000))
        c.second_pet._speaks_until = time.monotonic() + SHOWN_MS / 1000
    else:
        c._last_line = (text, time.time())
        if costs_nothing(c.config_mgr):
            c.speaker.speak_async(text)
    pet.touch.line = text, None if second else c._last_line
    return True


def by_height(y: float, top: float, bottom: float) -> str:
    """For a picture without layers."""
    return "head" if y < top + 0.45 * (bottom - top) else "belly"
