"""「20分钟后叫我关火」「明早8点提醒我开会」: understood here without an AI, and kept until the time has come.

read() is strict on purpose: only a sentence that is an order from beginning to end counts, everything else is
talk for the AI. The book is a small file on this computer (app_paths.TIMERS_FILE).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta
from typing import List, NamedTuple, Optional, Tuple

from perception.simplified import simplified

DAY = 86400.0
MOST = 50                       # timers at a time
FARTHEST = 60 * DAY
SNOOZE = 10                     # minutes

_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")}
_DIGITS["两"] = 2
_N = r"(?:\d{1,4}|[零一二两三四五六七八九十]{1,3})"
_SPAN = rf"(?P<h>{_N}|半)?\s*(?P<hu>个半小时|个半钟头|个小时|个钟头?|小时半|小时|钟头)?(?:零|又)?\s*(?P<m>{_N}|半)?\s*(?P<mu>分钟|分)?\s*(?P<s>{_N})?\s*(?P<su>秒钟?)?"
_LATER = r"\s*(?:以后|之后|过后|后)"
_CLOCK = (r"(?P<day>今天|明天|后天|今|明|后天)?(?P<part>早上|早晨|上午|中午|下午|傍晚|晚上|夜里|凌晨|早|晚)?的?\s*"
          rf"(?P<hour>{_N})\s*(?:(?:点钟?|时)\s*(?:(?P<frac>半|一刻|三刻)|(?P<min>{_N})\s*分?)?|[:：](?P<min2>\d{{2}}))")
_CALL = r"(?:提醒(?:一下)?我?(?:一下|一声)?|叫(?:一下)?我(?:一下|一声)?|喊(?:一下)?我(?:一下|一声)?|通知我(?:一下|一声)?)"
_SET = r"(?:(?:定|设|订|开|来)(?:一?个|一下)?(?:闹钟|闹铃|提醒|倒计时|计时器?)|倒计时|计时)"
_START = r"(?:[^，,。\s]{1,8}[，,]\s*)?(?:你|请|麻烦|帮我|帮忙|给我|记得|到时候|能不能|可不可以|可以|能|要|在|等|过|再过)*\s*"
_FILL = r"(?:的时候|时|整|左右|的)?[，,\s]*(?:你|请|记得|再|就|要|帮我|给我|来)*\s*"
_END = " \t\r\n。.!！~～,，、；;喵吧哦呀啊"
_LIST = re.compile(r"(?:看看|看一下|查看|列出)?(?:我|现在|还)*(?:有|定了|设了)?(?:哪些|什么|几个)(?:定时)?(?:提醒|闹钟)(?:呢|啊|呀)?|(?:看看|看一下|查看|列出)(?:我的|所有|全部)?(?:的)?(?:定时)?(?:提醒|闹钟)")
_CANCEL = re.compile(r"(?:你|请|帮我|把)*(?:取消|删掉|删除|去掉)(?:掉)?(?P<which>.*?)(?:的)?(?:定时)?(?:提醒|闹钟|倒计时|计时)(?:了)?"
                     r"|(?:把)(?P<which2>.*?)(?:的)?(?:定时)?(?:提醒|闹钟|倒计时)(?:取消|删|去)(?:掉|了)*")
_ALL = re.compile(r"所有|全部|全都|都")
_ODD_REPEAT = re.compile(r"每(?:隔|周|个?星期|月|个?小时|半|\d|过)|工作日|周[一二三四五六日天]|星期[一二三四五六日天]")


class Timer(NamedTuple):
    at: float
    what: str = ""
    daily: bool = False


class Order(NamedTuple):
    kind: str                   # "set", "list", "cancel", "when" (no time given), "past", "odd" (each week and so on)
    timer: Optional[Timer] = None
    which: str = ""


def number(text: Optional[str]) -> Optional[int]:
    """"20", "二十", "两" → a number."""
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if "十" in text:
        a, _, b = text.partition("十")
        if (a and a not in _DIGITS) or (b and b not in _DIGITS):
            return None
        return (_DIGITS[a] if a else 1) * 10 + (_DIGITS[b] if b else 0)
    return _DIGITS.get(text)


def _seconds(m: "re.Match") -> Optional[float]:
    """How long the words of _SPAN are."""
    h, hu, mi, mu, s, su = m.group("h", "hu", "m", "mu", "s", "su")
    if h and not hu:                            # the first number belongs to the minutes or seconds
        if mi or (s and mu):
            return None
        if mu:
            mi = h
        elif su and not s:
            s = h
        else:
            return None
        h = None
    if bool(h) != bool(hu) or bool(mi) != bool(mu) or bool(s) != bool(su) or not (h or mi or s):
        return None
    total = 0.0
    if h:
        n = 0.5 if h == "半" else number(h)
        if n is None:
            return None
        total += (n + (0.5 if "半" in hu else 0)) * 3600
    if mi:
        n = 0.5 if mi == "半" else number(mi)
        if n is None:
            return None
        total += n * 60
    if s:
        n = number(s)
        if n is None:
            return None
        total += n
    return total or None


def _moment(m: "re.Match", now: float, daily: bool) -> Optional[float]:
    """The time that the words of _CLOCK mean: the next one, where they leave it open. 0.0: it has passed."""
    hour = number(m.group("hour"))
    minute = {"半": 30, "一刻": 15, "三刻": 45}.get(m.group("frac") or "", None)
    if minute is None:
        given = m.group("min") or m.group("min2")
        minute = number(given) if given else 0
    if hour is None or minute is None or hour > 24 or minute > 59:
        return None
    t = datetime.fromtimestamp(now)
    day, part = m.group("day") or "", m.group("part") or ""
    ahead = {"明天": 1, "明": 1, "后天": 2}.get(day, 0)
    base = t.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=ahead)
    if part in ("下午", "傍晚", "晚上", "夜里", "晚", "中午"):
        if hour == 12 and part not in ("中午", "下午"):
            hour = 24                           # 今晚12点 is the end of this day
        elif hour < 12 and not (part == "中午" and hour >= 10) and not (part == "夜里" and hour < 6):
            hour += 12
        elif part == "夜里" and hour < 6 and t.hour >= 6:
            hour += 24
    elif part == "凌晨" and hour == 12:
        hour = 0
    hours = [hour]
    if not part and 0 < hour <= 12:             # 3点: in the morning or in the afternoon
        if ahead or daily:
            hours = [hour + 12 if hour < 6 else hour]
        else:
            hours = [hour, hour + 12]
    times = [base + timedelta(hours=h, minutes=minute) for h in hours]
    if not day:
        times += [x + timedelta(days=1) for x in times]
    later = [x for x in times if x > t]
    return min(later).timestamp() if later else 0.0


def _clean(what: str) -> str:
    what = re.sub(r"[\[\]【】<>《》{}|`]", "", what or "").strip(_END + "：:「」\"“”")
    return re.sub(r"^(?:要|去|该|一下|一声|我)(?=.)", "", what)[:40]


def _shapes(when: str) -> list:
    return [re.compile(p) for p in (
        rf"{_START}{when}{_FILL}(?:{_CALL}|{_SET})(?P<what>.*)",           # 20分钟后 叫我 关火
        rf"{_START}{_CALL}{_FILL}{when}{_FILL}(?P<what>.*)",               # 提醒我 明天8点 开会
        rf"{_START}{_SET}[，,\s]*{when}(?:的)?(?:闹钟|提醒)?[，,\s]*(?:{_CALL})?(?P<what>.*)",   # 定个闹钟 7点半
        rf"{_START}(?:定|设|订)(?:一?个)?{when}的?(?:闹钟|闹铃|提醒|倒计时)[，,\s]*(?:{_CALL})?(?P<what>.*)")]


_IN = _shapes(_SPAN + _LATER)
_FOR = [re.compile(rf"{_START}{_SET}[，,\s]*{_SPAN}[，,\s]*(?:{_CALL})?(?P<what>.*)"),
        re.compile(rf"{_START}(?:定|设|订)(?:一?个)?{_SPAN}的?(?:闹钟|闹铃|提醒|倒计时|计时器?)[，,\s]*(?:{_CALL})?(?P<what>.*)"),
        re.compile(rf"{_START}(?:过|再过|等){_SPAN}{_FILL}{_CALL}(?P<what>.*)")]
_AT = _shapes(_CLOCK)
_NO_TIME = re.compile(r"(?:你|请|麻烦|帮我|记得|到时候|能不能|可以|能)*提醒我(?P<what>.+)")


# What speech recognition makes of 提醒 and 后: 齐醒, 题型, 分钟好, …
_MISHEARD = ((re.compile(r"[提题体替齐其起启奇骑][醒型行形](?=我|一下)"), "提醒"),
             (re.compile(r"(分钟|小时|钟头|秒钟?)(?:后|好|候|号|否则)?[，,\s]*(?=提醒|叫我|喊我|通知我)"), r"\1后"))
_TIME = re.compile(rf"{_N}\s*(?:个|多)?\s*(?:半)?\s*(?:分钟|小时|钟头|秒|点|刻钟)|半(?:个)?(?:小时|钟头)|\d[:：]\d\d")
_MAYBE = re.compile(r"闹钟|闹铃|提醒|定时|倒计时|到点|待会|一会|明天|明早|后天|今晚|每天")
_TAG = re.compile(r"[\[【]\s*TIMER\s*[:：]\s*([^\]】|｜]+?)\s*(?:[|｜]\s*([^\]】]*))?[\]】]", re.IGNORECASE)

TAG_PROMPT = """【你有闹钟功能】
主人要你到某个时间叫他、提醒他时，在末尾附 [TIMER: 时间|要做的事]，程序会准时让你叫他。
他的话常是语音识别来的，「提醒」会听成「决心」「心情」「其实」「齐醒」：「两分钟，否则其实我喝水」就是「两分钟后提醒我喝水」，要附 [TIMER: 2分钟后|喝水]。
时间写成「5分钟后」「明天早上8:00」「每天22:00」这样，例如 [TIMER: 5分钟后|喝水]。主人没要你叫他，只是聊到时间，或者没说什么时候，就不要附；没附就别说已经定好了。"""


def maybe(text: str) -> bool:
    """Whether the words have to do with a time at all: only then is the AI told that it can set a timer."""
    return names_time(text) or bool(_MAYBE.search(simplified(text)))


def names_time(text: str) -> bool:
    """Only then may the AI set one: asked 「你有闹钟吗」, a small model set one of its own."""
    return bool(_TIME.search(simplified(text)))


def take_tag(text: str, now: float) -> Tuple[str, Optional[Order], bool]:
    """(her answer without the tag, the timer she sets with it, whether there was a tag)."""
    m = _TAG.search(text or "")
    if not m:
        return text, None, False
    when, what = m.group(1).strip(), _clean(m.group(2) or "")
    o = read(f"{when}提醒我", now)
    o = o._replace(timer=o.timer._replace(what=what)) if o and o.kind == "set" else None
    return _TAG.sub("", text).strip(), o, True


def read(text: str, now: float) -> Optional[Order]:
    """The order in the user's words; None: they are about something else."""
    text = simplified(text)
    o = _read(text, now)
    if o is None:
        mended = text
        for wrong, right in _MISHEARD:
            mended = wrong.sub(right, mended)
        o = _read(mended, now) if mended != text else None
    return o


def _read(text: str, now: float) -> Optional[Order]:
    t = (text or "").strip(_END)
    if not t or len(t) > 80 or re.search(r"昨天|刚才|刚刚|为什么|怎么|[?？].", t):
        return None
    t = re.sub(r"(?:好吗|行吗|可以吗|好不好|吗|嘛)?[?？]?$", "", t).strip(_END)
    if _LIST.fullmatch(t):
        return Order("list")
    m = _CANCEL.fullmatch(t)
    if m:
        return Order("cancel", which=(m.group("which") or m.group("which2") or "").strip(_END))
    if not re.search(rf"{_CALL}|{_SET}|(?:定|设|订).*(?:闹钟|提醒|倒计时)", t):
        return None
    daily = bool(re.search(r"每天|每日|天天", t))
    plain = re.sub(r"(?:每天|每日|天天)都?", "", t)
    for shape in _IN + _FOR:
        m = shape.fullmatch(plain)
        seconds = _seconds(m) if m else None
        if seconds:
            if daily or _ODD_REPEAT.search(t):
                return Order("odd")
            return Order("set", Timer(now + seconds, _clean(m.group("what")))) if seconds <= FARTHEST else Order("odd")
    for shape in _AT:
        m = shape.fullmatch(plain)
        at = _moment(m, now, daily) if m else None
        if at is not None:
            if _ODD_REPEAT.search(t):
                return Order("odd")
            return Order("set", Timer(at, _clean(m.group("what")), daily)) if at else Order("past")
    if _ODD_REPEAT.search(t) and re.search(r"提醒我|叫我|闹钟", t):
        return Order("odd")
    m = _NO_TIME.fullmatch(plain)
    return Order("when", which=_clean(m.group("what"))) if m else None


def clock(at: float, now: float) -> str:
    """今天 15:00, 明天 08:30, 1月3日 09:00; with seconds when it is near."""
    t, n = datetime.fromtimestamp(at), datetime.fromtimestamp(now)
    days = (t.date() - n.date()).days
    day = {0: "今天", 1: "明天", 2: "后天"}.get(days, f"{t.month}月{t.day}日")
    return f"{day} {t.hour}:{t.minute:02d}"


def tell(timer: Timer, now: float) -> str:
    left = timer.at - now
    if timer.daily:
        when = "每天 " + clock(timer.at, now).split(" ")[1]
    elif left < 90:
        when = f"{max(1, round(left))}秒后"
    elif left < 3600:
        when = f"{round(left / 60)}分钟后（{clock(timer.at, now).split(' ')[1]}）"
    else:
        when = clock(timer.at, now)
    return when + (f"「{timer.what}」" if timer.what else "")


class Book:
    """The timers that are waiting, soonest first; every change is on the disk at once."""

    def __init__(self, path: str):
        self.path = path
        self.timers: List[Timer] = []
        try:
            with open(path, encoding="utf-8") as f:
                for d in json.load(f):
                    self.timers.append(Timer(float(d["at"]), str(d.get("what", ""))[:40], bool(d.get("daily"))))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            print(f"[Timers] cannot read the timers: {e}", flush=True)
        self.timers.sort()

    def _save(self):
        self.timers.sort()
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump([t._asdict() for t in self.timers], f, ensure_ascii=False, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except OSError as e:
            print(f"[Timers] cannot save the timers: {e}", flush=True)

    def add(self, timer: Timer) -> bool:
        if len(self.timers) >= MOST:
            return False
        self.timers.append(timer)
        self._save()
        return True

    def take_due(self, now: float) -> Optional[Timer]:
        """The first one whose time has come; a daily one goes on to its next day."""
        if not self.timers or self.timers[0].at > now:
            return None
        due = self.timers.pop(0)
        if due.daily:
            at = datetime.fromtimestamp(due.at)
            while at.timestamp() <= now:
                at += timedelta(days=1)         # (the same time of day, summer time or not)
            self.timers.append(due._replace(at=at.timestamp()))
        self._save()
        return due

    def cancel(self, which: str, now: float) -> Optional[List[Timer]]:
        """Those that were cancelled; [] when there is none; None: it is not clear which one is meant."""
        if not self.timers:
            return []
        if _ALL.search(which) or (len(self.timers) == 1 and which in ("", "那个", "这个", "刚才", "刚才那个", "我的")):
            gone = list(self.timers)
        elif which in ("", "那个", "这个", "我的"):
            return None
        else:
            gone = [t for t in self.timers if (t.what and (which in t.what or t.what in which)) or which in tell(t, now)]
            if not gone:
                return None
        self.timers = [t for t in self.timers if t not in gone]
        self._save()
        return gone
