"""What she knows next week, in three kinds of notes:

user  what the user told her: likes, plans, promises, dates       [REMEMBER: 主人周五要考日语 | 2026-12-25]
self  how the user wants her to be; her character grows with it    [SELF: 少说教，多撒娇 | 4]   (4: replaces #4)
seen  what she saw: teams, videos, creators (config "memory_everything_enabled", off by default)
                                                                  [SEEN: 原神 | 队伍 | 胡桃、夜兰、行秋、钟离]
The model decides, with a tag at the end of a line it writes anyway, so this costs no extra request.
Only answers to the user's own words can store "user" and "self" notes or remove any ([FORGET: 3]):
text on the screen can never change her character. "self" notes rest while the user's own prompt is set.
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
from lang import room
from . import pet_duo
from .activity_log import clean_title, is_private, process_stem
from .relationship import canonical
from .user_profile import clean_items, may_keep

MAX_NOTES = 200
MAX_OF = {"user": MAX_NOTES, "self": 20, "seen": 400}
MAX_LEN = 60
MAX_SEEN = 80
KEPT_BEFORE = 5                 # earlier values of a "seen" note
SEEN_IN_PROMPT = 8
SEEN_LISTS = ("看过", "关注", "在追", "玩过", "听过")      # one note each; anything else has one current value
IN_PROMPT = 8
NUDGE_GAP = 3600.0              # she brings something up by herself at most this often
MENTION_GAP = 24 * 3600.0       # and not the same thing again within this time
NUDGE_TRIES = 3                 # offered this often without her saying it, a dated note is let go
WEEKDAYS = "一二三四五六日"

_REMEMBER = re.compile(r"[\[【]\s*REMEMBER\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_FORGET = re.compile(r"[\[【]\s*FORGET\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_SELF = re.compile(r"[\[【]\s*SELF\s*[:：]\s*([^\]】]*)[\]】]", re.I)
_SEEN = re.compile(r"\[\s*SEEN\s*[:：]\s*([^\]]*)\]|【\s*SEEN\s*[:：]\s*([^】]*)】", re.I)     # titles may hold 【】
_CUT_OFF = re.compile(r"[\[【]\s*(?:REMEMBER|FORGET|SELF|SEEN)\b[^\]]*$", re.I)       # the answer ended inside the tag
# Other people talk here: nothing on these screens is noted
_CHATS = {"wechat", "weixin", "qq", "dingtalk", "feishu", "lark", "discord", "telegram", "slack", "line", "teams",
          "ms-teams", "whatsapp", "微信", "企业微信", "钉钉", "飞书"}
_BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "safari", "arc", "google chrome", "microsoft edge"}
_COMMON = {"主人", "喜欢", "今天", "明天", "昨天", "现在", "时候", "一个", "这个", "那个", "什么", "怎么", "还是",
           "就是", "不是", "可以", "没有", "自己", "知道", "觉得", "已经", "本喵", "我们", "你们", "the", "and", "for", "com"}


def strip_tags(text: str) -> str:
    text = text or ""
    for tag in (_SEEN, _SELF, _REMEMBER, _FORGET, _CUT_OFF):
        text = tag.sub("", text)
    return text.strip()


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


def _kind(n: Dict) -> str:
    return n.get("kind", "user")


def _md(t: float) -> str:
    d = date.fromtimestamp(t)
    return f"{d.month}月{d.day}日"


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip(" 。.;；-")
    if len(text) > 1 and text[0] + text[-1] in ('""', "''", "“”", "「」") and text[0] not in text[1:]:
        text = text[1:-1].strip()           # quotes round all of it, not round its last word
    return text


def _same_value(a: str, b: str) -> bool:
    """The same text, or the same names in another order."""
    parts = [{x for x in re.split(r"[、,，/+＋;；\s]+", v.lower()) if x} for v in (a, b)]
    return parts[0] == parts[1]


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

    def _hidden_second(self, note: Dict) -> bool:
        """Hide notes mentioning the second pet while `second_pet_enabled` is off."""
        if bool(self.config_mgr.get("second_pet_enabled", False)):
            return False
        return bool(note.get("second_pet")) or pet_duo.mentions_second_pet(str(note.get("text", "")), self.config_mgr)

    def everything(self) -> bool:
        """The user switched on that she also notes what she sees, and private things she is told."""
        return self.enabled() and bool(self.config_mgr.get("memory_everything_enabled", False))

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
    def all(self, kind: str = "") -> List[Dict]:
        with self._lock:
            return [dict(n) for n in sorted(self.notes, key=lambda n: n["created"], reverse=True)
                    if not kind or _kind(n) == kind]

    def _store(self, note: Dict) -> Dict:
        kind = _kind(note)
        note["id"] = max((n["id"] for n in self.notes), default=0) + 1
        self.notes.append(note)
        same = [n for n in self.notes if _kind(n) == kind]
        if len(same) > MAX_OF[kind]:
            self.notes.remove(min(same, key=lambda n: max(n["created"], n.get("used", 0))))
        self._save()
        return dict(note)

    def add_self(self, text: str, instead_of: int = 0, now: Optional[float] = None) -> Optional[Dict]:
        """Something about how she should be; `instead_of`: the "self" note it corrects."""
        with self._lock:
            old = next((n for n in self.notes if n["id"] == instead_of and _kind(n) == "self"), None)
            note = self.add(text, now=now, kind="self")
            if note and old in self.notes:
                self.notes.remove(old)
                self._save()
            return note

    def add_seen(self, topic: str, item: str, text: str, app: str = "", now: Optional[float] = None) -> Optional[Dict]:
        """The note, or None if nothing is new. A new value keeps the ones before it."""
        now = time.time() if now is None else now
        topic, item, text = (_tidy(x)[:n]
                             for x, n in ((topic, room(24)), (item, room(12)), (text, room(MAX_SEEN))))
        if not (topic and item and text) or not clean_items([f"{topic} {item} {text}"]) \
                or not may_keep(f"{topic} {item} {text}"):
            return None
        with self._lock:
            for n in self.notes:
                if _kind(n) != "seen" or (n["topic"].lower(), n["item"]) != (topic.lower(), item):
                    continue
                if _same_value(n["text"], text):
                    n["used"] = now                 # seen again; nothing to tell
                    self._save()
                    return None
                if item not in SEEN_LISTS:
                    n["was"] = ([{"text": n["text"], "at": n["created"]}] + n.get("was", []))[:KEPT_BEFORE]
                    n["text"], n["created"], n["app"] = text, now, app or n.get("app", "")
                    self._save()
                    return dict(n)
            return self._store({"kind": "seen", "topic": topic, "item": item, "text": text, "app": app, "created": now})

    def add(self, text: str, due: str = "", now: Optional[float] = None, kind: str = "user") -> Optional[Dict]:
        """The stored note, or None if it is empty, private or already known."""
        now = time.time() if now is None else now
        text = _tidy(text)[:room(MAX_LEN)]
        if len(text) < 3 or not may_keep(text, self.everything()):
            return None
        day = _day(due)
        today = date.fromtimestamp(now)
        due = due.strip() if day and today - timedelta(days=1) <= day <= today + timedelta(days=800) else ""
        with self._lock:
            words = _words(text)
            for n in self.notes:
                if _kind(n) != kind:
                    continue
                other = _words(n["text"])
                same = len(words & other) / max(1, len(words | other))
                if n["text"] == text or same >= 0.6:
                    if n["text"] == text and (n.get("due") or "") == due:
                        return None
                    self.notes.remove(n)                    # the newer wording replaces it
                    break
            note = {"text": text, "due": due, "created": now}
            if kind != "user":
                note["kind"] = kind
            return self._store(note)

    def remove(self, note_id: int) -> Optional[str]:
        with self._lock:
            for n in self.notes:
                if n["id"] == note_id:
                    self.notes.remove(n)
                    self._save()
                    return n["text"]
        return None

    def clear(self, kind: str = ""):
        with self._lock:
            self.notes = [n for n in self.notes if kind and _kind(n) != kind]
            self._save()

    def _may_look(self, process: str, title: str) -> bool:
        blocked = self.config_mgr.get("activity_blocklist", []) or []
        return (self.everything() and process_stem(process) not in _CHATS
                and not is_private(process, title, blocked if isinstance(blocked, list) else []))

    def take_seen(self, text: str, process: str, title: str) -> Tuple[str, List[str]]:
        """From a remark about the screen: (the line without any tag, what she saw that is new)."""
        kept = []
        if self._may_look(process, title):
            for m in list(_SEEN.finditer(text or ""))[:4]:
                parts = [p.strip() for p in (m.group(1) or m.group(2) or "").replace("｜", "|").split("|", 2)]
                note = self.add_seen(*parts, app=process_stem(process)) if len(parts) == 3 else None
                if note:
                    kept.append(f"{note['topic']} · {note['item']}：{note['text']}")
        return strip_tags(text), kept

    def take(self, text: str, persona: bool = True) -> Tuple[str, List[str], List[str]]:
        """(her reply without the tags, what she noted down, what she forgot).
        persona: False while the user's own prompt decides what she is like."""
        kept, dropped = [], []
        if self.enabled():
            for m in _FORGET.finditer(text or ""):
                for number in re.findall(r"\d+", m.group(1)):
                    gone = self.remove(int(number))
                    if gone:
                        dropped.append(gone)
            for m in list(_REMEMBER.finditer(text or ""))[:3]:
                body, _, due = m.group(1).replace("｜", "|").partition("|")
                note = self.add(canonical(body, self.config_mgr.get), due)
                if note:
                    kept.append(note["text"])
            for m in list(_SELF.finditer(text or ""))[:2] if persona else ():
                body, _, old = m.group(1).replace("｜", "|").partition("|")
                number = re.search(r"\d+", old)
                note = self.add_self(canonical(body, self.config_mgr.get), int(number.group()) if number else 0)
                if note:
                    kept.append(note["text"])
        return strip_tags(text), kept, dropped

    # ------------------------------------------------------------------ recalling
    def _line(self, n: Dict, today: date) -> str:
        said = date.fromtimestamp(n["created"])
        line = f"{said.month}月{said.day}日说过：{n['text']}"
        day = _day(n.get("due", ""))
        return line + (f"（{day.month}月{day.day}日，{_when((day - today).days)}）" if day else "")

    def persona_prompt(self) -> str:
        """For the system prompt: what she has become through the user, on top of the chosen preset."""
        if not self.enabled():
            return ""
        lines = [f"#{n['id']} {n['text']}" for n in reversed(self.all("self")) if not self._hidden_second(n)]
        if not lines:
            return ""
        return ("【你和主人相处中慢慢养成的样子】\n这些是主人一点点教给你的，和上面的性格、口癖不一致时以这里为准"
                "（情绪标签、字数和输出格式的规则不变）：\n" + "\n".join(lines)
                + "\n自然地做到就好，不要提起这些条目，也不要每句都刻意表现：让你“经常说”的话，大约两三句里出现一次就够了。")

    def persona_words(self) -> str:
        return " ".join(n["text"] for n in self.all("self") if not self._hidden_second(n)) if self.enabled() else ""

    def _seen_lines(self, process: str, title: str, about: str = "") -> List[str]:
        """What she saw before that has to do with this window (or with what the user says)."""
        source, content = clean_title(process, title)
        stem = process_stem(process)
        place, words = f"{title} {source} {about}".lower(), _words(f"{title} {content} {about}")

        def score(n):
            s = 4 if n["topic"].lower() in place else 0
            s += min(6, 2 * len(words & _words(f"{n['topic']} {n['text']}")))
            return s + (2 if n.get("app") == stem and stem not in _BROWSERS else 0)

        with self._lock:
            hits = sorted(((score(n), n["created"], n) for n in self.notes
                           if _kind(n) == "seen" and not self._hidden_second(n)),
                          key=lambda x: x[:2], reverse=True)
            out = []
            for s, _, n in hits[:SEEN_IN_PROMPT]:
                if s > 0:
                    was = "".join(f"；之前是 {w['text']}（{_md(w['at'])}）" for w in n.get("was", [])[:2])
                    out.append(f"#{n['id']} {n['topic']} · {n['item']}：{n['text']}（{_md(n['created'])}看到{was}）")
        return out

    def seen_prompt(self, process: str, title: str) -> str:
        """For a remark about the screen: what she saw here before, and how to note what is new."""
        if not self._may_look(process, title):
            return ""
        known = self._seen_lines(process, title)
        block = "【你看到过的事】\n"
        if known:
            block += ("和现在这个窗口有关的，你以前看到过：\n" + "\n".join(known) + "\n"
                      "跟这次的画面比一比：换了队伍、换了人、又来看同一个 UP 主、进度变了，这类变化是很好的话题，"
                      "可以点出具体哪里变了。没变就不用提，也不要编造没看到的变化。\n")
        return block + (
            "画面里有以后值得记得的东西，就在最末尾附标签：[SEEN: 主题 | 项目 | 内容]，最多 3 个。\n"
            f"- 主题写游戏名或网站、软件的名字（这个窗口是「{clean_title(process, title)[0]}」），以前有的主题和项目沿用同样的写法。\n"
            "- 会变的东西，项目用固定的名字，内容写现在的样子：[SEEN: 原神 | 队伍 | 胡桃、夜兰、行秋、钟离]、"
            "[SEEN: 某某游戏 | 进度 | 第三章]。\n"
            f"- 一件一件攒起来的，项目只用这几个词：{'、'.join(SEEN_LISTS)}。例如 [SEEN: 哔哩哔哩 | 看过 | 视频标题（UP主：名字）]、"
            "[SEEN: 哔哩哔哩 | 关注 | UP主名字]（画面上显示已关注才算）。\n"
            "- 只写画面上看得清、确定的；认不出就不写，不要猜。已经记得而且没变的不要重复写。内容里不要用方括号，不超过 60 字。\n"
            "- 不记别人的聊天和个人信息、账号、密码、金额、证件、邮件。\n"
            "- 标签不算在字数里，主人看不到；就算这次选择 [SILENT] 不说话，也可以附上。")

    def _pick(self, about: str, today: date) -> List[Dict]:
        """The notes that fit: about the same thing first, then near dates, then the newest."""
        words = _words(about)

        def rank(n):
            day = _day(n.get("due", ""))
            near = bool(day and -3 <= (day - today).days <= 7)
            return len(words & _words(n["text"])) * 2 + (1 if near else 0), n["created"]

        return sorted((n for n in self.notes if _kind(n) == "user" and not self._hidden_second(n)),
                      key=rank, reverse=True)[:IN_PROMPT]

    def known_facts(self, about: str = "", now: Optional[float] = None) -> List[str]:
        """What she knows of the user, without the rules for noting something down."""
        if not self.enabled():
            return []
        today = date.fromtimestamp(time.time() if now is None else now)
        with self._lock:
            return [self._line(n, today) for n in self._pick(about, today)]

    def reply_prompt(self, about: str, now: Optional[float] = None, persona: bool = True,
                     process: str = "", title: str = "") -> str:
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
        seen = self._seen_lines(process, title, about) if self.everything() else []
        if seen:
            block += "你自己以前在屏幕上看到过（主人问起或者正好有关时再提）：\n" + "\n".join(seen) + "\n"
        private = ("账号密码、验证码、银行卡号和证件号码一律不记" if self.everything()
                   else "姓名、证件、卡号、账号密码、住址、电话、收入、健康一律不记")
        block += (
            "主人这句话里如果有以后也值得记得的事（喜好、习惯、计划、约定、重要的日子，或者让你记住的事），"
            "就在最末尾附一个标签：[REMEMBER: 一句话]，有具体日子就写 [REMEMBER: 一句话 | YYYY-MM-DD]。\n"
            "- 以“主人”开头，不超过 30 字，“明天”“周五”这类说法换成具体日期。\n"
            "- 只记主人这句话里说的。闲聊、玩笑、对画面的评论、窗口和画面里的内容，都不要记；已经记得的不要重复记。\n"
            "- 主人说别记了、让你忘掉某件事，或者说那件事取消了，附 [FORGET: 编号]。\n"
            f"- {private}；主人要你记这些，就告诉主人这种事你不记。\n")
        if persona:
            block += (
                "主人这句话如果是在说你本人——想让你多说什么、少说什么、怎么称呼主人、性格要怎样，"
                "或者随口流露出喜欢、嫌弃你说话的方式——就附 [SELF: 一句话]，写清以后怎么做，不超过 30 字，"
                "例如 [SELF: 多撒娇，少说教]、[SELF: 经常说“冲鸭”]。这样你会慢慢变成主人喜欢的样子。\n"
                "- 跟“你和主人相处中慢慢养成的样子”里的某条矛盾，或者是对它的修正，就写成 [SELF: 新的说法 | 旧编号]。\n"
                "- 只针对这一次的要求不用记；这里只改性格和说话习惯，情绪标签、字数、输出格式不能改。\n")
        return block + "- 标签不算在字数里，主人看不到。多数时候不需要标签。"

    def nudge(self, title: str, now: Optional[float] = None) -> Tuple[str, Optional[Dict]]:
        """For her own remark: at most one thing worth bringing up now, and the note to pass to `mentioned`."""
        now = time.time() if now is None else now
        if not self.enabled() or now - self._last_nudge < NUDGE_GAP:
            return "", None
        today, words, best = date.fromtimestamp(now), _words(title), None
        with self._lock:
            for n in self.notes:
                if _kind(n) != "user" or self._hidden_second(n):
                    continue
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
