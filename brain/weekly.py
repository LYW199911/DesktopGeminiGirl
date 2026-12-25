"""The week in numbers, worked out here from "我的标签" (brain/activity_log.py).

Nothing but totals leaves this computer, and only when the user asks for a remark of the AI:
facts() has no window title and no program name in it.
"""
from __future__ import annotations

import random
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .activity_log import ActivityLog, app_name, format_duration
from .companion_lines import Picker

KINDS = {"work": "工作", "video": "看视频", "game": "打游戏", "general": "其他"}
DAYS = "一二三四五六日"
# The window tracker calls only programming tools "work"; for the week, writing and drawing are work too
OFFICE = ("winword", "excel", "powerpnt", "onenote", "wps", "et", "wpp", "wpspdf", "obsidian", "notion", "typora", "figma", "photoshop",
          "illustrator", "blender", "acrobat", "zotero", "microsoft word", "microsoft excel", "microsoft powerpoint", "pages",
          "numbers", "keynote")
PAUSE = 300.0                   # a break up to this long does not end a stretch of work
ENOUGH = 3600.0                 # less than this in a week: nothing to talk about
CHANGE = 1800.0                 # a difference worth mentioning
FROM_HOUR = 9                   # Monday, when last week is announced


@dataclass
class Week:
    monday: date
    until: float                                # counted up to here
    kinds: Dict[str, float] = field(default_factory=lambda: {k: 0.0 for k in KINDS})
    days: List[float] = field(default_factory=lambda: [0.0] * 7)
    apps: List[Tuple[str, float]] = field(default_factory=list)
    focus: float = 0.0                          # the longest stretch of work
    focus_at: float = 0.0                       # when it began
    late: float = 0.0                           # between 23:00 and 5:00
    whole: bool = True                          # recorded from its first day on

    @property
    def total(self) -> float:
        return sum(self.kinds.values())

    def title(self) -> str:
        sunday = self.monday + timedelta(days=6)
        return f"{self.monday.month}月{self.monday.day}日 - {sunday.month}月{sunday.day}日"


def monday_of(now: float, weeks_ago: int = 0) -> date:
    d = date.fromtimestamp(now)
    return d - timedelta(days=d.weekday() + 7 * weeks_ago)


def _at(d: date) -> float:
    return datetime(d.year, d.month, d.day).timestamp()


def _kind(scene: str, process: str) -> str:
    if scene == "general" and process in OFFICE:
        return "work"
    return scene if scene in KINDS else "general"


def read(log: ActivityLog, now: Optional[float] = None, weeks_ago: int = 0) -> Tuple[Week, Week]:
    """(the week, the one before it). The running week is compared with the same days of the one before."""
    now = time.time() if now is None else now
    monday = monday_of(now, weeks_ago)
    until = min(now, _at(monday + timedelta(days=7)))
    before = monday - timedelta(days=7)
    same = datetime.fromtimestamp(until) - timedelta(days=7) if until == now else datetime(monday.year, monday.month, monday.day)
    rows = log._sessions(_at(before))
    first = _first(log)
    return _week(rows, monday, until, first), _week(rows, before, same.timestamp(), first)


def _first(log: ActivityLog) -> Optional[float]:
    try:
        return log._conn().execute("SELECT MIN(start) FROM sessions").fetchone()[0] if log._db else None
    except Exception:
        return None


def _week(rows, monday: date, until: float, first: Optional[float]) -> Week:
    w = Week(monday, until)
    since = _at(monday)
    w.whole = first is not None and first < _at(monday + timedelta(days=1))
    apps: Dict[str, float] = defaultdict(float)
    work = []
    for scene, process, _source, _content, start, end in rows:
        start, end = max(start, since), min(end, until)
        if end <= start:
            continue
        kind = _kind(scene, process)
        w.kinds[kind] += end - start
        apps[app_name(process)] += end - start
        if kind == "work":
            work.append((start, end))
        while start < end:                      # by the days, and what of it was at night
            t = datetime.fromtimestamp(start)
            hour = (t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp()
            part = min(end, hour if hour > start else start + 60)
            w.days[(t.date() - monday).days] += part - start
            if t.hour >= 23 or t.hour < 5:
                w.late += part - start
            start = part
    w.apps = sorted(apps.items(), key=lambda a: -a[1])
    began = last = None
    for start, end in sorted(work):
        if last is None or start - last > PAUSE:
            began, last = start, end
        last = max(last, end)
        if last - began > w.focus:
            w.focus, w.focus_at = last - began, began
    return w


def comparable(before: Week) -> bool:
    return before.whole and before.total >= ENOUGH


def difference(now: float, before: float) -> str:
    """多 2 小时 5 分 / 少 40 分钟 / 差不多"""
    d = now - before
    return "差不多" if abs(d) < 300 else f"{'多' if d > 0 else '少'} {format_duration(abs(d))}"


def _spoken(secs: float) -> str:
    return format_duration(secs).replace(" ", "").replace("时0分", "时")


def remark(week: Week, before: Week) -> str:
    """One line of her own, the same whenever the week is opened."""
    pick = Picker(rng=random.Random(week.monday.toordinal())).pick
    if week.total < ENOUGH:
        return pick("week_little")
    if comparable(before):
        diff = {k: week.kinds[k] - before.kinds[k] for k in ("work", "game", "video")}
        k = max(diff, key=lambda k: abs(diff[k]))
        if abs(diff[k]) >= CHANGE:
            return pick(f"week_{'more' if diff[k] > 0 else 'less'}_{k}", span=_spoken(abs(diff[k])))
    if week.late >= max(2 * 3600.0, 0.2 * week.total):
        return pick("week_late", span=_spoken(week.late))
    if week.focus >= 5400:
        return pick("week_focus", span=_spoken(week.focus))
    return pick("week_most_" + max(("work", "video", "game", "general"), key=week.kinds.get))


def facts(week: Week, before: Week, running: bool = False) -> str:
    """For the AI: the totals, and nothing that tells what exactly the user did."""
    def one(w: Week) -> str:
        text = f"总共 {format_duration(w.total)}，其中" + "，".join(f"{KINDS[k]} {format_duration(v)}" for k, v in w.kinds.items() if v >= 60)
        return text + (f"；最长一次连续工作 {format_duration(w.focus)}" if w.focus >= 60 else "") + \
            (f"；23 点到 5 点之间 {format_duration(w.late)}" if w.late >= 1800 else "")
    text = f"{'这周到现在' if running else '这一周'}：{one(week)}。"
    return text + (f"\n{'上周同一时间' if running else '再前一周'}：{one(before)}。" if comparable(before) else "")


PROMPT = """【主人一周用电脑的统计】
{facts}
主人想听你点评这一周。用你的口吻说两三句，60 字以内：挑一两个数字具体地说，夸一句，再调侃或关心一句。
不要说教，不要编造统计里没有的事，也不要附任何方括号标签，只在开头带情绪标签。"""


def notice_due(now: float, announced: str) -> Optional[str]:
    """The Monday to remember as announced, once it is time to speak of last week; else None."""
    monday = monday_of(now)
    key = monday.isoformat()
    return key if announced != key and now >= _at(monday) + FROM_HOUR * 3600 else None
