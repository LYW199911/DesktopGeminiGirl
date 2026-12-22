"""What the user told her that is worth knowing next week: likes, plans, promises, dates.

The model decides while it answers the user, with a tag at the end of its reply, so this costs no
extra request:   [REMEMBER: 主人周五要考日语 | 2026-12-25]   [FORGET: 3]
Only answers to the user's own words can store or remove anything. What is on the screen never can.
The notes stay in long_memory.json next to memory.json; only the few that fit the moment are sent along.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from app_paths import MEMORY_FILE
from config_manager import ConfigManager
from .user_profile import clean_items

MAX_NOTES = 200
MAX_LEN = 60
IN_PROMPT = 8
NUDGE_GAP = 3600.0              # she brings something up by herself at most this often
MENTION_GAP = 24 * 3600.0       # and not the same thing again within this time
NUDGE_TRIES = 3                 # offered this often without her saying it, a dated note is let go
WEEKDAYS = "一二三四五六日"

_REMEMBER = re.compile(r"[\[【]\s*REMEMBER\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_FORGET = re.compile(r"[\[【]\s*FORGET\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_CUT_OFF = re.compile(r"[\[【]\s*(?:REMEMBER|FORGET)\b[^\]】]*$", re.I)       # the answer ended inside the tag
_COMMON = {"主人", "喜欢", "今天", "明天", "昨天", "现在", "时候", "一个", "这个", "那个", "什么", "怎么", "还是",
           "就是", "不是", "可以", "没有", "自己", "知道", "觉得", "已经", "本喵", "我们", "你们", "the", "and", "for", "com"}


def strip_tags(text: str) -> str:
    return _CUT_OFF.sub("", _FORGET.sub("", _REMEMBER.sub("", text or ""))).strip()


def _words(text: str) -> set:
    """Latin words and pairs of neighbouring Chinese characters."""
    low = (text or "").lower()
    out = set(re.findall(r"[a-z][a-z0-9+#]{2,}|[a-z]\d+", low))
    for run in re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]+", low):
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out - _COMMON


def _day(text: str) -> Optional[date]:
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def _when(days: int) -> str:
    near = {0: "就是今天", 1: "就是明天", 2: "后天", -1: "昨天"}
    return near.get(days) or (f"还有 {days} 天" if days > 0 else f"{-days} 天前")


class LongMemory:
    _instance = None

    @classmethod
    def instance(cls) -> "LongMemory":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self, path: Optional[str] = None, config_mgr=None):
        self.config_mgr = config_mgr or ConfigManager()
        # beside the real memory.json: it may be a link into a folder that several copies of the app share
        self.path = path or os.path.join(os.path.dirname(os.path.realpath(MEMORY_FILE)), "long_memory.json")
        self._lock = threading.RLock()
        self._last_nudge = 0.0
        self.notes: List[Dict] = []
        self._load()

    def enabled(self) -> bool:
        return bool(self.config_mgr.get("enable_persistent_memory", True))

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.notes = [n for n in data if isinstance(n, dict) and n.get("text") and isinstance(n.get("id"), int)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError) as e:
            print(f"[LongMemory] cannot read {self.path}: {e}", flush=True)
            try:
                os.replace(self.path, self.path + ".bad")       # kept, so that the next save does not erase it
            except OSError:
                pass

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.notes, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"[LongMemory] cannot write {self.path}: {e}", flush=True)

    # ------------------------------------------------------------------ keeping and dropping
    def all(self) -> List[Dict]:
        with self._lock:
            return [dict(n) for n in reversed(self.notes)]

    def add(self, text: str, due: str = "", now: Optional[float] = None) -> Optional[Dict]:
        """The stored note, or None if it is empty, private or already known."""
        now = time.time() if now is None else now
        text = re.sub(r"\s+", " ", text or "").strip(" \"'“”「」。.;；-")[:MAX_LEN]
        if len(text) < 3 or not clean_items([text]):
            return None
        day = _day(due)
        today = date.fromtimestamp(now)
        due = due.strip() if day and today - timedelta(days=1) <= day <= today + timedelta(days=800) else ""
        with self._lock:
            words = _words(text)
            for n in self.notes:
                other = _words(n["text"])
                same = len(words & other) / max(1, len(words | other))
                if n["text"] == text or same >= 0.6:
                    if n["text"] == text and (n.get("due") or "") == due:
                        return None
                    self.notes.remove(n)                    # the newer wording replaces it
                    break
            note = {"id": max((n["id"] for n in self.notes), default=0) + 1, "text": text, "due": due, "created": now}
            self.notes.append(note)
            if len(self.notes) > MAX_NOTES:
                self.notes.remove(min(self.notes, key=lambda n: max(n["created"], n.get("used", 0))))
            self._save()
            return dict(note)

    def remove(self, note_id: int) -> Optional[str]:
        with self._lock:
            for n in self.notes:
                if n["id"] == note_id:
                    self.notes.remove(n)
                    self._save()
                    return n["text"]
        return None

    def clear(self):
        with self._lock:
            self.notes = []
            self._save()

    def take(self, text: str) -> Tuple[str, List[str], List[str]]:
        """(her reply without the tags, what she noted down, what she forgot)."""
        kept, dropped = [], []
        if self.enabled():
            for m in _FORGET.finditer(text or ""):
                for number in re.findall(r"\d+", m.group(1)):
                    gone = self.remove(int(number))
                    if gone:
                        dropped.append(gone)
            for m in list(_REMEMBER.finditer(text or ""))[:3]:
                body, _, due = m.group(1).replace("｜", "|").partition("|")
                note = self.add(body, due)
                if note:
                    kept.append(note["text"])
        return strip_tags(text), kept, dropped

    # ------------------------------------------------------------------ recalling
    def _line(self, n: Dict, today: date) -> str:
        said = date.fromtimestamp(n["created"])
        line = f"{said.month}月{said.day}日说过：{n['text']}"
        day = _day(n.get("due", ""))
        return line + (f"（{day.month}月{day.day}日，{_when((day - today).days)}）" if day else "")

    def _pick(self, about: str, today: date) -> List[Dict]:
        """The notes that fit: about the same thing first, then near dates, then the newest."""
        words = _words(about)

        def rank(n):
            day = _day(n.get("due", ""))
            near = bool(day and -3 <= (day - today).days <= 7)
            return len(words & _words(n["text"])) * 2 + (1 if near else 0), n["created"]

        return sorted(self.notes, key=rank, reverse=True)[:IN_PROMPT]

    def reply_prompt(self, about: str, now: Optional[float] = None) -> str:
        """For an answer to the user: what she knows, and how to note something down."""
        if not self.enabled():
            return ""
        today = date.fromtimestamp(time.time() if now is None else now)
        with self._lock:
            known = [f"#{n['id']} {self._line(n, today)}" for n in self._pick(about, today)]
        days = [today + timedelta(days=i) for i in range(8)]
        calendar = "，".join(f"周{WEEKDAYS[d.weekday()]} {d.isoformat()}" for d in days[1:])
        block = f"【长期记忆】\n今天是 {today.isoformat()} 周{WEEKDAYS[today.weekday()]}。接下来：{calendar}。\n"
        if known:
            block += ("你记得主人说过这些事，跟主人这句话有关时自然地接上，无关就别提，不要念清单，也不要编造没有的事：\n"
                      + "\n".join(known) + "\n")
        return block + (
            "主人这句话里如果有以后也值得记得的事（喜好、习惯、计划、约定、重要的日子，或者让你记住的事），"
            "就在最末尾附一个标签：[REMEMBER: 一句话]，有具体日子就写 [REMEMBER: 一句话 | YYYY-MM-DD]。\n"
            "- 以“主人”开头，不超过 30 字，“明天”“周五”这类说法换成具体日期。\n"
            "- 只记主人这句话里说的。闲聊、玩笑、对画面的评论、窗口和画面里的内容，都不要记；已经记得的不要重复记。\n"
            "- 主人说别记了、让你忘掉某件事，或者说那件事取消了，附 [FORGET: 编号]。\n"
            "- 姓名、证件、卡号、账号密码、住址、电话、收入、健康一律不记；主人要你记这些，就告诉主人这种事你不记。\n"
            "- 标签不算在字数里，主人看不到。多数时候不需要标签。")

    def nudge(self, title: str, now: Optional[float] = None) -> Tuple[str, Optional[Dict]]:
        """For her own remark: at most one thing worth bringing up now, and the note to pass to `mentioned`."""
        now = time.time() if now is None else now
        if not self.enabled() or now - self._last_nudge < NUDGE_GAP:
            return "", None
        today, words, best = date.fromtimestamp(now), _words(title), None
        with self._lock:
            for n in self.notes:
                day = _day(n.get("due", ""))
                left = (day - today).days if day else None
                said_today = date.fromtimestamp(n["created"]) == today
                score = 0
                if left in (0, 1) and not n.get("before") and not said_today:
                    score = 3
                elif left is not None and -3 <= left < 0 and not n.get("after"):
                    score = 2
                elif (len(words & _words(n["text"])) >= 2 and (left is None or left >= 0)
                      and now - max(n["created"], n.get("used", 0)) > MENTION_GAP):
                    score = 1
                if score and (best is None or score > best[0]):
                    best = (score, dict(n), self._line(n, today))
        if not best:
            return "", None
        how = {3: "日子快到了，这句就说这件事：提醒、打气或者调侃都行，不用评论画面。",
               2: "日子已经过了，这句就说这件事：问问主人结果怎么样，不用评论画面。",
               1: "跟主人现在看的东西有关的话，可以顺口提一句；画面里有更值得说的就说画面，不要生硬地凑在一起。"}[best[0]]
        return f"【你想起一件事】\n主人{best[2]}。\n{how}不要编造细节。", best[1]

    def mentioned(self, note: Optional[Dict], said: str, now: Optional[float] = None):
        """After a line that was offered `note`: once she has really said it, it is not offered again."""
        if not note:
            return
        now = time.time() if now is None else now
        self._last_nudge = now
        with self._lock:
            for n in self.notes:
                if n["id"] != note["id"]:
                    continue
                day = _day(n.get("due", ""))
                n["tries"] = n.get("tries", 0) + 1
                if not day or _words(said) & _words(n["text"]) or n["tries"] >= NUDGE_TRIES:
                    n["used"], n["tries"] = now, 0
                    if day:
                        n["after" if day < date.fromtimestamp(now) else "before"] = True
                self._save()
