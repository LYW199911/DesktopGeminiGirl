"""The second pet's own character, and how the two answer each other. No Qt and no calls to the AI: words only.

Mostly it costs no request of its own: now and then the AI is asked to add to the main pet's line what the other
one says to it, as tags at the end:   [BUDDY: happy|对对对，我也看见了] [BACK: smirk|你看见什么了你]
BUDDY is the other pet, BACK the one whose line it was. Only a talk between the two (brain/pet_chat.py) and an answer of the second pet to the user are asked for by themselves."""
from __future__ import annotations

import random
import re
import time
from typing import List, NamedTuple, Optional, Tuple

from lang import room, tr
from .emotions import EMOTIONS, known, split_emotion
from .prompts import PERSONA_GUIDES

NAME = "小Gemi"
MAX_LINE = 60
ABOUT_CHARS = 300               # of what the user writes about her


class Character(NamedTuple):
    title: str                  # in the settings
    about: str                  # for the AI
    pace: float                 # how fast she breathes, sways and blinks; the main pet: 1
    depth: float                # and how much


CHARACTERS = {
    "sunny": Character("天然呆，爱捧场", "天然呆、慢半拍，什么都觉得好厉害，总是无条件站在主人这边：{a}损主人，她就抓住{a}刚说的那一点认真反驳，替主人说话、安慰主人；常常抓错重点，把话题带偏，自己却很认真。说话软软的、短短的，自称「我」。",
                       0.80, 1.25),
    "tease": Character("机灵鬼，专拆台", "古灵精怪、嘴快，最爱拆{a}的台，专挑{a}话里的漏洞起哄，主人和{a}斗嘴时在一旁煽风点火；其实很黏{a}。说话又快又跳，自称「人家」。", 1.24, 0.9),
    "calm": Character("高冷，话很少", "冷静、惜字如金，几个字就戳中要害，面无表情地讲冷笑话；从不撒娇，偶尔漏出一点关心又马上收回去。自称「我」。", 0.66, 0.75),
    "custom": Character("自己写…", "", 0.88, 1.1),
}
DEFAULT_CHARACTER = "sunny"


class Talk(NamedTuple):
    """How often she joins in."""
    title: str                  # in the settings
    every: Optional[float]      # seconds between two times, for what the main pet says by herself; None: without the AI
    chatting: float             # the same while the user is talking with them
    lively: float               # x how long until they have the next idea together


TALK = {
    "rare": Talk("很少", 900.0, 300.0, 1.6),
    "some": Talk("偶尔", 240.0, 60.0, 1.0),
    "often": Talk("经常", 90.0, 0.0, 0.7),
    "local": Talk("只说本地台词，不用 AI", None, 0.0, 1.0),
}
DEFAULT_TALK = "some"


def character(cfg) -> Character:
    return CHARACTERS.get(str(cfg.get("second_pet_character", "") or ""), CHARACTERS[DEFAULT_CHARACTER])


def about(cfg, a: str) -> str:
    """Her character in words, for the AI."""
    c = character(cfg)
    own = re.sub(r"\s+", " ", str(cfg.get("second_pet_character_text", "") or "")).strip()[:ABOUT_CHARS]
    if c is CHARACTERS["custom"]:
        if own:
            return own
        c = CHARACTERS[DEFAULT_CHARACTER]
    return c.about.replace("{a}", a)


# ---------------------------------------------------------------- tags
_TAG = re.compile(r"[\[【]\s*(BUDDY|BACK)\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_LEFT = re.compile(r"[\[【]\s*(?:BUDDY|BACK)\b[^\]】]*(?:[\]】]|$)", re.I)        # also one that was cut off


def _line(text: str) -> str:
    text = re.sub(r"[\[【{][^\]】}]*[\]】}]|[{}\[\]【】]", "", text or "")
    return re.sub(r"\s+", " ", text).strip(" \t\"“”「」|｜")[:room(MAX_LINE)]


def _feeling(text: str) -> Tuple[str, str]:
    """「happy|…」 or 「[happy] …」 → (emotion, words)"""
    m = re.match(r"\s*([A-Za-z]{2,16}(?=\s*[|｜:：])|[^|｜]{1,6}(?=[|｜]))\s*[|｜:：]\s*(.*)$", text or "", re.S)
    emotion, words = (known(m[1]), m[2]) if m else split_emotion(text or "")
    return emotion, _line(words)


Chain = Tuple[Tuple[bool, str, str], ...]


def split(text: str) -> Tuple[str, Chain]:
    """(the text without the tags, what is said after it: (the other pet?, emotion, words), one after the other)"""
    out: List[Tuple[bool, str, str]] = []
    for m in _TAG.finditer(text or ""):
        other, (emotion, words) = m[1].upper() == "BUDDY", _feeling(m[2])
        if words and other != (out[-1][0] if out else False):
            out.append((other, emotion, words))
    return _LEFT.sub("", text or "").strip(), tuple(out[:3])


# ---------------------------------------------------------------- who is meant
_BOTH = re.compile(r"你们|妳们|你俩|你两个|两只|两个人|一起说")
_EDGE = r"[\s，,。.!！?？~～、:：]*"
_WHISPER = re.compile(r"悄悄|偷偷|小小?声|嘘|(?:别|不要|不许|不能)(?:告诉|跟.{0,8}说|让.{0,8}(?:知道|听))|保密|秘密|背着")
_FILL = r"(?:(?:悄悄|偷偷|小声)地?)?(?:跟|和|对|告诉)?(?:嘿|喂|哎|诶|欸|哈喽|hello|hi|那个|呃+|嗯+|我问|问问?|让|叫|请)?"


def _heard(name: str) -> str:
    """Her name as speech recognition may write it."""
    n = re.sub(r"\s+", "", name).lower()
    m = re.fullmatch(r"(.*?)gemi(?:ni)?", n)
    if m and m[1]:
        return re.escape(m[1]) + r"\s*(?:gemini|gemi|jemi|杰米|吉米|哥米|咪咪|gimi)"
    return r"\s*".join(map(re.escape, n))


def whispers(comment: str) -> bool:
    """The user does not want the main pet to hear it."""
    return bool(_WHISPER.search(comment or ""))


def about_her(comment: str, a: str) -> bool:
    return bool(a.strip()) and bool(re.search(_heard(a), (comment or "").lower()))


def called(comment: str, a: str, b: str) -> str:
    """"b": the user speaks to the second pet; "both"; "": to the main one, as usual."""
    c = (comment or "").strip().lower()
    if not c or not b.strip():
        return ""
    name, first = _heard(b), _heard(a) if a.strip() else r"(?!)"
    if re.sub(r"\s", "", a).lower() == re.sub(r"\s", "", b).lower():
        return ""
    if re.search(name, c):
        rest = re.sub(name, " ", c)
        if _BOTH.search(rest):
            return "both"
        # 「小Gemi，别告诉哈Gemi」 is for her alone, 「小Gemi和哈Gemi谁更聪明」 is not
        if re.match(_EDGE + _FILL + _EDGE + name + (r"" if whispers(c) else r"\s*[，,。.!！?？~～:：]"), c):
            return "b"
        if re.search(first, rest):
            return "both"
        return "b" if re.match(_EDGE + _FILL + _EDGE + name, c) or re.search(r"[，,。.!！?？~～\s]" + name + _EDGE + "$", c) else "both"
    return "both" if _BOTH.search(c) else ""


# ---------------------------------------------------------------- for the AI
_FEELINGS = "/".join(EMOTIONS)

ADD_PROMPT = """【你的同伴 {b}】
{b}也在桌面上，你们说的话互相都听得见。她的性格：{about}
这次说完你自己的话以后，在末尾再附标签，写{b}接着你这句说的话：
[BUDDY: 情绪|她的话]
- 你的话照常只对主人说，可以顺口叫她一声、让她评评理。
- 她要抓住你刚说的某一点往下接：反驳、拆台、补一刀、打圆场都行，说得出具体的理由（比如“其实……”）；不要只喊加油，不要换个说法重复你的意思。
- 你这句要是在损主人，她可以按她的性格站出来反驳你，告诉主人其实没你说的那么糟；主人难过的时候，这一句要真的能安慰到人。
- 她的话 5 到 30 个字，只按她的性格来，口气和用词都要跟你明显不同。{back}
- 情绪选一个：{feelings}。标签不算在字数限制里，正文里不要提到它们。"""
BACK_PROMPT = """
- 接着你再回她一句，附在后面：[BACK: 情绪|你回她的话]，5 到 22 个字，按你自己的性格对着她刚说的理由来（不服气、嘴硬、被说中了都行）。她要是还有更好笑的一句，可以再附一个 [BUDDY: 情绪|她的话]，到此为止。"""

ANSWER_PROMPT = """你是桌宠「{b}」，和另一只桌宠「{a}」一起住在主人的电脑桌面上。
你的性格：{about}
{a}是另一个性格：{a_about}
主人现在是在跟你说话，不是跟{a}。只输出一行，格式：[情绪] 你说的话
- 8 到 45 个字，口语，像朋友聊天；始终按你自己的性格，不要学{a}的口气和口癖。
- 你看不到屏幕，也不会操作电脑、上网、定闹钟。主人要这些时，老实说你不会，让主人叫{a}来；不要假装做了，也不要编。
- 情绪选一个：{feelings}。{more}"""
CHIME_PROMPT = """
- 说完后在末尾附一个标签，写{a}在旁边听了会插的一句话（5 到 25 个字，按{a}的性格，接着你刚说的那一点）：[BUDDY: 情绪|{a}的话]"""
GOSSIP_PROMPT = """
- 主人的话里提到了{a}，而{a}就在旁边，听得一清二楚。说完后在末尾附两个标签，先是{a}忍不住插进来的话，再是你回{a}的话，各 5 到 25 个字，各按各的性格：
[BUDDY: 情绪|{a}的话] [BACK: 情绪|你的话]"""
SECRET_PROMPT = """
- 主人在跟你说悄悄话，不想让{a}听见。你压低声音回答，用「（小声）」开头，像在守一个小秘密。"""
CAUGHT_PROMPT = SECRET_PROMPT + """
- 可是{a}全听见了，只是你和主人都还没发现，所以你回答的那句里不要提。说完后在末尾附两个标签，先是{a}当场抓包的话，再是你被抓包以后的话，各 6 到 28 个字，各按各的性格：
[BUDDY: 情绪|{a}的话] [BACK: 情绪|你的话]
- {a}要点出她听见了悄悄话里的哪件事（吃醋、得意、假装不在意都行）；你可以慌忙打圆场，也可以干脆招了。
- 悄悄话要是真的难过的事，{a}就不要笑话人，别别扭扭地凑过来关心一句。"""
OVERHEARD = {"chime": CHIME_PROMPT, "gossip": GOSSIP_PROMPT, "secret": SECRET_PROMPT, "caught": CAUGHT_PROMPT}

# For a small model on this computer, which is asked for each line by itself
LINE_PROMPT = """你是桌宠「{me}」，和另一只桌宠「{other}」一起住在主人的电脑桌面上。
你的性格：{about}
只输出一行，格式：[情绪] 你说的话。5 到 25 个字，口语，按你自己的性格。情绪选一个：{feelings}。"""

TALK_PROMPT = """给桌面上的两只桌宠写一小段闲聊，她们彼此很熟。
A 是「{a}」：{a_about}
B 是「{b}」：{about}
要求：
- 2 到 4 句，轮流说，{first}先开口；每句 5 到 24 个字，两个人的口气要一听就分得出来。
- 有来有回，最后一句要好笑或者可爱，不要讲道理，不要都在夸对方。
- 每行一句，只输出这几行，格式：A[情绪] 她的话
- 情绪选一个：{feelings}。"""


def ask_answer(cfg, a: str, a_about: str, b: str, kind: str = "") -> str:
    """kind: what the main pet hears of it (Partner.overhears)."""
    more = OVERHEARD[kind].format(a=a) if kind else ""
    return ANSWER_PROMPT.format(a=a, b=b, a_about=a_about, about=about(cfg, a), feelings=_FEELINGS, more=more)


def ask_talk(cfg, a: str, a_about: str, b: str, b_first: bool) -> str:
    return TALK_PROMPT.format(a=a, b=b, a_about=a_about, about=about(cfg, a), first="B " if b_first else "A ", feelings=_FEELINGS)


def ask_line(me: str, my_about: str, other: str) -> str:
    return LINE_PROMPT.format(me=me, other=other, about=my_about, feelings=_FEELINGS)


def main_about(cfg) -> str:
    """The main pet's character in a few words."""
    own = re.sub(r"\s+", " ", str(cfg.get("custom_system_prompt", "") or "")).strip()
    return own[:ABOUT_CHARS] if own else PERSONA_GUIDES.get(cfg.get("persona_style", ""), next(iter(PERSONA_GUIDES.values())))["desc"]


_SAID = re.compile(r"^\W{0,3}([AaBb])\W{0,2}\s*[\[【(（]\s*([A-Za-z]{2,16})\s*[\]】)）]\s*[:：]?\s*(.+)$")


def read_talk(text: str) -> Tuple[Tuple[str, str, str], ...]:
    """((who, words, "=emotion"), …) like the talks in brain/pet_chat.py, which have gestures there; () if it is not one."""
    out: List[Tuple[str, str, str]] = []
    for raw in (text or "").splitlines():
        m = _SAID.match(raw.strip())
        words = _line(m[3]) if m else ""
        if words and (not out or out[-1][0] != m[1].lower()):
            out.append((m[1].lower(), words, "=" + known(m[2])))
    return tuple(out[:4]) if len(out) >= 2 else ()


class Partner:
    """What the AI client has to know of the second pet; ui/second_pet.py keeps it up to date."""

    RETORTS = 0.65                  # how often the main pet answers back when the other one joins in
    CAUGHT = 0.7                    # how often she hears a whisper; the first one always

    def __init__(self, cfg, now=time.monotonic, rng=None):
        self.cfg, self.now, self.rng = cfg, now, rng or random.Random()
        self._caught = False
        self.here = False               # she can be seen and may speak
        self._last = now() - 1e6

    @property
    def a(self) -> str:
        return str(self.cfg.get("pet_name", "") or "").strip() or "哈Gemi"

    @property
    def b(self) -> str:
        return str(self.cfg.get("second_pet_name", "") or "").strip() or tr(NAME)

    @property
    def talk(self) -> Talk:
        return TALK.get(self.cfg.get("second_pet_talk", DEFAULT_TALK), TALK[DEFAULT_TALK])

    @property
    def every(self) -> Optional[float]:
        """Seconds; None: only the lines written here."""
        return self.talk.every

    @property
    def lively(self) -> float:
        return self.talk.lively

    def due(self, comment: str = "") -> bool:
        """She joins in this time: long enough since the last, or the user means both."""
        if not self.here or self.every is None:
            return False
        return self.now() - self._last >= (self.talk.chatting if comment else self.every) or bool(comment) and called(comment, self.a, self.b) == "both"

    def spoke(self):
        self._last = self.now()

    def prompt(self, comment: str = "") -> str:
        if not self.due(comment):
            return ""
        back = BACK_PROMPT if self.rng.random() < self.RETORTS else ""
        return ADD_PROMPT.format(b=self.b, about=about(self.cfg, self.a), feelings=_FEELINGS, back=back)

    def overhears(self, comment: str) -> str:
        """What the main pet makes of something the user says to the second one: a key of OVERHEARD, or ""."""
        if not self.here or self.every is None:
            return ""
        if whispers(comment):
            first, self._caught = not self._caught, True
            return "caught" if first or self.rng.random() < self.CAUGHT else "secret"
        return "gossip" if about_her(comment, self.a) else "chime" if self.due(comment) else ""


def second_pet_names(cfg) -> tuple[str, ...]:
    """Non-empty names used for the second pet, excluding the main pet's own name."""
    main_name = str(cfg.get("pet_name", "") or "").strip().lower()
    raw = (str(cfg.get("second_pet_name", "") or "").strip(), NAME, "Mini Gemi")
    out = []
    for n in raw:
        if n and n.lower() != main_name and n not in out:
            out.append(n)
    return tuple(out)


def mentions_second_pet(text: str, cfg) -> bool:
    """Whether `text` mentions the second pet by her configured or default name."""
    low = (text or "").lower()
    main = str(cfg.get("pet_name", "") or "").strip().lower()
    if main:                                # her name may hold the other's: 哈Gemi is not about a pet called Gemi
        low = low.replace(main, "\0")
    return any(n.lower() in low if len(n) > 1 else low.startswith((n.lower() + ":", n.lower() + "："))
               for n in second_pet_names(cfg))     # one character (喵) would be in nearly every line
