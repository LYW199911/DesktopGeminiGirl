"""Local log of what is in the foreground and for how long: the base of the "我的标签" page.

Fed with the foreground window the desktop timer already reads every 2.5 s. Consecutive polls of
the same thing become one session; sessions under MIN_SESSION are dropped. Only the program, the
cleaned window title, where it is from (site / app) and the times are kept, in a SQLite file next
to memory.json. No screenshots, no keystrokes; private windows (incognito, password managers,
banking, sign-in pages) and anything on the user's block list are never written.

Off by default (config "activity_log_enabled"), and also off whenever long-term memory is.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Tuple
from lang import tr

POLL = 2.5                 # seconds between feeds (main.py monitor timer)
GAP = 60.0                 # a gap up to this long (pet's own window, a blip) does not split a session
MIN_SESSION = 30.0         # shorter visits are not kept
MERGE_GAP = 60.0           # a session restarting this soon after the same one ended continues it
IDLE_LIMIT = 300.0         # no input for this long: away (except while watching a video)
IDLE_LIMIT_VIDEO = 3 * 3600.0
FLUSH_EVERY = 60.0         # write a running session this often, so a crash loses little
PURGE_EVERY = 6 * 3600.0
SCENES = ("video", "game", "work", "general")
SCENE_TITLES = {"video": "爱看", "game": "在玩", "work": "在做", "general": "其他"}

_BROWSER = r"(?:Google Chrome|Chromium|Microsoft\W?\s?Edge|Mozilla Firefox|Firefox|Brave|Opera|Vivaldi|Arc|Safari|360安全浏览器|360极速浏览器|QQ浏览器|搜狗高速浏览器)"
_SEP = r"\s*[-—–|·_]\s*"
# (pattern at the end of a title, source name)
_SITES = [
    (r"_?哔哩哔哩_bilibili", "哔哩哔哩"), (r"哔哩哔哩直播.*", "哔哩哔哩直播"), (r"哔哩哔哩(?:\s*\(゜-゜\)つロ\s*干杯~)?", "哔哩哔哩"),
    (r"bilibili", "哔哩哔哩"), (r"YouTube", "YouTube"), (r"腾讯视频", "腾讯视频"), (r"爱奇艺(?:-[^-]*)?", "爱奇艺"),
    (r"优酷(?:视频)?", "优酷"), (r"抖音(?:-记录美好生活)?", "抖音"), (r"Twitch", "Twitch"), (r"AcFun.*", "AcFun"),
    (r"知乎", "知乎"), (r"小红书.*", "小红书"), (r"微博", "微博"), (r"GitHub", "GitHub"), (r"Stack Overflow", "Stack Overflow"),
    (r"百度搜索", "百度"), (r"Google\s?(?:搜索|Search)", "Google"), (r"Bing", "Bing"), (r"Reddit", "Reddit"),
    (r"Netflix", "Netflix"), (r"Steam\s?社区", "Steam 社区"), (r"CSDN博客", "CSDN"), (r"掘金", "掘金"),
]
_EDITORS = {"code": "VS Code", "cursor": "Cursor", "antigravity": "Antigravity", "windsurf": "Windsurf",
            "sublime_text": "Sublime Text", "zed": "Zed"}
_EDITOR_SUFFIX = r"(?:Visual Studio Code(?: - Insiders)?|Cursor|Antigravity|Windsurf|Sublime Text|Zed)(?:\s*\[.*\])?"
_JETBRAINS = {"pycharm64": "PyCharm", "idea64": "IntelliJ IDEA", "clion64": "CLion", "webstorm64": "WebStorm",
              "goland64": "GoLand", "rider64": "Rider", "studio64": "Android Studio"}
_PLAYERS = {"potplayermini64": "PotPlayer", "potplayer64": "PotPlayer", "potplayer": "PotPlayer", "vlc": "VLC",
            "mpv": "mpv", "bilibili": "哔哩哔哩", "iina": "IINA"}
_APP_NAMES = {"chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox", "brave": "Brave", "opera": "Opera",
              "explorer": "文件资源管理器", "wechat": "微信", "weixin": "微信", "qq": "QQ", "dingtalk": "钉钉",
              "feishu": "飞书", "lark": "飞书", "windowsterminal": "终端", "powershell": "PowerShell", "cmd": "命令提示符",
              "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "notion": "Notion", "obsidian": "Obsidian",
              "steamwebhelper": "Steam", "steam": "Steam", "discord": "Discord", "telegram": "Telegram",
              "cloudmusic": "网易云音乐", "qqmusic": "QQ音乐", "spotify": "Spotify", "claude": "Claude",
              "chatgpt": "ChatGPT", "notepad": "记事本", "taskmgr": "任务管理器", "mumunxdevice": "MuMu模拟器",
              "mumuplayer": "MuMu模拟器", "yuanshen": "原神", "genshinimpact": "原神", "starrail": "崩坏：星穹铁道",
              "zenlesszonezero": "绝区零", "r5apex": "Apex Legends", "hyp": "米哈游启动器", "eadesktop": "EA",
              "epicgameslauncher": "Epic", "wegame": "WeGame",
              # macOS reports the app's display name (NSRunningApplication.localizedName), not an .exe
              "google chrome": "Chrome", "microsoft edge": "Edge", "safari": "Safari", "arc": "Arc",
              "finder": "访达", "访达": "访达", "terminal": "终端", "终端": "终端", "iterm2": "iTerm2",
              "微信": "微信", "企业微信": "企业微信", "钉钉": "钉钉", "飞书": "飞书", "网易云音乐": "网易云音乐",
              "microsoft word": "Word", "microsoft excel": "Excel", "microsoft powerpoint": "PowerPoint",
              "pages": "Pages", "numbers": "Numbers", "keynote": "Keynote", "preview": "预览", "预览": "预览",
              "visual studio code": "VS Code", "quicktime player": "QuickTime", "music": "音乐", "音乐": "音乐",
              **_EDITORS, **_JETBRAINS, **_PLAYERS}

PRIVATE_PROCESSES = {"keepass", "keepassxc", "1password", "1password 7", "bitwarden", "lastpass", "dashlane",
                     "logonui", "credentialuibroker", "consent", "lockapp",
                     # mail programs (Windows / macOS display names)
                     "outlook", "microsoft outlook", "olk", "hxoutlook", "thunderbird", "foxmail", "mail", "邮件", "spark", "airmail",
                     # macOS: keychain, password and sign-in screens
                     "keychain access", "钥匙串访问", "passwords", "密码", "loginwindow", "securityagent",
                     "screensaverengine", "coreautha", "authorizationhost"}
# Plain substrings (CJK has no word boundaries)
PRIVATE_TITLE_WORDS = ("无痕", "隐身窗口", "隐私浏览", "隐私窗口", "登录", "登陆", "验证码", "两步验证", "网上银行", "网银",
                       "支付宝", "银行", "信用卡", "カード会員", "签证", "在留", "护照", "收件箱", "邮件", "报销", "交通費",
                       "業務報告", "麻豆", "成人视频", "18禁", "av在线")
# Latin words, matched as whole words so "design inspiration" is not "sign in" and "catalog index" not "log in"
PRIVATE_TITLE_RE = re.compile(
    r"(?<![a-z0-9])(?:inprivate|incognito|private browsing|passwords?|sign[ -]?in|log[ -]?in|verification|online banking|alipay|"
    r"paypal|credit card|visa application|passport|gmail|inbox|missav|pornhub|xvideos|xhamster|onlyfans)(?![a-z0-9])"   # not \b: Chinese letters count as word characters there
    r"|密码(?!学)"
    r"|(?:^|[-—–|·]\s*)outlook(?:\s*(?:[-—–|·]|$))", re.I)   # Outlook as a part of the title, not "weather outlook"

# A title that is the address of a sign-in page (while it loads): it may even carry the token
SIGN_IN_ADDRESS = re.compile(r"^(?:https?://)?[\w-]+(?:\.[\w-]+)+(?::\d+)?/\S*?(?<![a-z])(?:auth|oauth2?|authorize|log-?in|sign-?in|sso|"
                             r"passport|callback|(?:access_|id_|refresh_)?token|reset-?password)(?![a-z])", re.I)


def process_stem(process: str) -> str:
    p = (process or "").strip().lower()
    return p[:-4] if p.endswith(".exe") else p


def app_name(process: str) -> str:
    stem = process_stem(process)
    return _APP_NAMES.get(stem, stem or "未知")


_KEY_FILE = re.compile(r"(?<![\w.-])config(?:\.broken)?\.json(?![\w.-])", re.I)
_KEY_FILE_BARE = re.compile(r"\W*config(?:\.broken)?(?:\.json)?\s*[-—–]", re.I)      # Explorer hides ".json" for some


def shows_keys(process: str, title: str) -> bool:
    """config.json is open: the API keys stand in it, so no picture of it may leave the computer."""
    return bool(_KEY_FILE.search(title or "")
                or process_stem(process) in ("notepad", "textedit") and _KEY_FILE_BARE.match((title or "") + " -"))


def is_private(process: str, title: str, blocklist: Optional[List[str]] = None) -> bool:
    """Windows that must never be written down, nor looked at by herself."""
    stem = process_stem(process)
    if stem in PRIVATE_PROCESSES or shows_keys(process, title):
        return True
    low = (title or "").lower()
    if any(w in low for w in PRIVATE_TITLE_WORDS) or PRIVATE_TITLE_RE.search(low) or SIGN_IN_ADDRESS.search(low):
        return True
    for w in blocklist or ():
        w = str(w).strip().lower()
        if w and (w in low or w in stem):
            return True
    return False


def clean_title(process: str, title: str, scene: str = "general") -> Tuple[str, str]:
    """(source, content): where it is from and what it is, without browser / site decorations."""
    stem = process_stem(process)
    t = re.sub(r"\s+", " ", (title or "").replace("\u200b", "")).strip()
    t = re.sub(r"^\(\d+\+?\)\s*", "", t)                     # "(3) " unread counters
    t = re.sub(r"^[●•*]\s*", "", t)                          # unsaved-file markers
    if stem in _EDITORS:                                     # "file.py - project - Visual Studio Code"
        parts = [x.strip() for x in re.split(r"\s[-—–]\s", t) if x.strip()]
        if len(parts) >= 2 and re.fullmatch(_EDITOR_SUFFIX, parts[-1], flags=re.I):
            parts = parts[:-1]                               # Windows / Linux add the editor's name
        # macOS has no suffix: "file.py — project"; either way the project is the last part left
        return _EDITORS[stem], parts[-1] if parts else t
    if stem in _JETBRAINS:                                   # "project – file.py"
        return _JETBRAINS[stem], re.split(r"\s[–—-]\s", t)[0].strip()
    if stem in _PLAYERS:
        t = re.sub(_SEP + r"(?:PotPlayer|VLC media player|VLC|mpv|IINA)$", "", t, flags=re.I).strip()
        return _PLAYERS[stem], t
    source = ""
    # Browser name, the Edge profile before it, and "and 3 more pages"
    t2 = re.sub(r"(?:\s[-—–]\s[^-—–|_]{1,24})?\s[-—–]\sMicrosoft\W?\s?Edge$", "", t, flags=re.I)   # with its profile
    if t2 == t:
        t2 = re.sub(r"\s[-—–]\s" + _BROWSER + r"$", "", t, flags=re.I)
    if t2 != t:
        source = app_name(process)
        t = t2.strip()
    t = re.sub(r"\s*(?:和另外\s*\d+\s*个页面|and \d+ more pages?)\s*$", "", t, flags=re.I).strip()
    for _ in range(2):                                       # site suffixes, up to two ("视频_哔哩哔哩_bilibili")
        for pat, name in _SITES:
            m = re.search(_SEP + r"(?:" + pat + r")\s*$", t, flags=re.I)
            if m and m.start() > 0:
                t, source = t[:m.start()].strip(" -—–|·_"), name
                break
        else:
            break
    if not source:
        source = app_name(process)
    return source, t[:120]


def last_input_idle_seconds() -> Optional[float]:
    """Seconds since the last keyboard or mouse input (Windows, macOS), else None."""
    if sys.platform == "darwin":
        return _mac_idle_seconds()
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        li = LASTINPUTINFO()
        li.cbSize = ctypes.sizeof(li)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


_cg_idle = None


def _mac_idle_seconds() -> Optional[float]:
    """CGEventSourceSecondsSinceLastEventType(HID system state, any input): needs no permission."""
    global _cg_idle
    try:
        if _cg_idle is None:
            try:
                import Quartz          # pyobjc, already used by perception/window_tracker.py
                _cg_idle = lambda: Quartz.CGEventSourceSecondsSinceLastEventType(  # noqa: E731
                    Quartz.kCGEventSourceStateHIDSystemState, Quartz.kCGAnyInputEventType)
            except Exception:
                import ctypes
                cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
                fn = cg.CGEventSourceSecondsSinceLastEventType
                fn.restype, fn.argtypes = ctypes.c_double, [ctypes.c_int32, ctypes.c_uint32]
                _cg_idle = lambda: fn(1, 0xFFFFFFFF)  # noqa: E731  (kCGEventSourceStateHIDSystemState, kCGAnyInputEventType)
        v = float(_cg_idle())
        return v if v >= 0 else None
    except Exception:
        _cg_idle = lambda: None  # noqa: E731  (not available: stop trying, behave like other systems)
        return None

def period_start(period: str, now: Optional[float] = None) -> float:
    """Start (epoch) of "today", "week" (from Monday), "month" or "all"."""
    now = time.time() if now is None else now
    lt = time.localtime(now)
    day = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    if period == "today":
        return day
    if period == "week":
        return day - lt.tm_wday * 86400
    if period == "month":
        return time.mktime((lt.tm_year, lt.tm_mon, 1, 0, 0, 0, 0, 0, -1))
    return 0.0


def format_duration(secs: float) -> str:
    m = int(secs // 60)
    if m < 1:
        return tr("不到 1 分钟")
    h, m = divmod(m, 60)
    return tr("{h} 小时 {m} 分", h=h, m=m) if h else tr("{m} 分钟", m=m)


class ActivityLog:
    _instance = None

    @classmethod
    def instance(cls) -> "ActivityLog":
        if cls._instance is None:
            from app_paths import ACTIVITY_DB
            from config_manager import ConfigManager
            cfg = ConfigManager()
            cls._instance = cls(ACTIVITY_DB, cfg.get)
        return cls._instance

    def __init__(self, path: str, get: Callable = None, idle: Callable[[], Optional[float]] = last_input_idle_seconds):
        self.path = path
        self._get = get or (lambda k, d=None: d)
        self._idle = idle
        self._db: Optional[sqlite3.Connection] = None
        self._cur: Optional[dict] = None          # running session
        self._last_purge = 0.0

    # ------------------------------------------------------------------ storage
    def _conn(self) -> sqlite3.Connection:
        if self._db is None:
            real_path = os.path.realpath(self.path)
            os.makedirs(os.path.dirname(os.path.abspath(real_path)), exist_ok=True)
            self._db = sqlite3.connect(real_path, timeout=5)
            self._db.executescript("""
                CREATE TABLE IF NOT EXISTS sessions (id INTEGER PRIMARY KEY, scene TEXT, process TEXT, source TEXT,
                    content TEXT, start REAL, end REAL);
                CREATE INDEX IF NOT EXISTS sessions_end ON sessions(end);
                CREATE TABLE IF NOT EXISTS totals (month TEXT, scene TEXT, process TEXT, source TEXT, content TEXT,
                    secs REAL, n INTEGER, PRIMARY KEY (month, scene, process, source, content));
            """)
        return self._db

    def close(self):
        self._end()
        if self._db is not None:
            self._db.close()
            self._db = None

    def enabled(self) -> bool:
        return bool(self._get("activity_log_enabled", False)) and bool(self._get("enable_persistent_memory", True))

    def blocklist(self) -> List[str]:
        v = self._get("activity_blocklist", []) or []
        return [str(x) for x in v] if isinstance(v, list) else [x for x in re.split(r"[,，]", str(v)) if x.strip()]

    # ------------------------------------------------------------------ feeding
    def feed(self, info: Dict, now: Optional[float] = None):
        """One foreground poll (get_foreground_window_info()); call about every POLL seconds."""
        now = time.time() if now is None else now
        if not self.enabled():
            self._end()
            return
        if now - self._last_purge > PURGE_EVERY:
            self._last_purge = now
            try:
                self.purge(now)
            except Exception as e:
                print(f"[ActivityLog] purge failed: {e}", flush=True)
        if info.get("is_self"):
            return                                   # her own windows: neither a new thing nor away
        title, process = (info.get("title") or "").strip(), info.get("process") or ""
        scene = info.get("scene") if info.get("scene") in SCENES else "general"
        idle = self._idle() if self._idle else None
        if (not title or is_private(process, title, self.blocklist())
                or (idle is not None and idle >= (IDLE_LIMIT_VIDEO if scene == "video" else IDLE_LIMIT))):
            self._end()
            return
        source, content = clean_title(process, title, scene)
        if not content:
            self._end()
            return
        key = (scene, process_stem(process), source, content)
        cur = self._cur
        if cur and cur["key"] == key and now - cur["last"] <= GAP:
            cur["last"] = now
            if now - cur["flushed"] >= FLUSH_EVERY:
                self._write(cur)
        else:
            self._end()
            self._cur = {"key": key, "start": now, "last": now, "id": None, "flushed": now}

    def flush(self):
        """Write the running session if it is long enough (before reading the statistics)."""
        if self._cur:
            self._write(self._cur)

    def _end(self):
        cur, self._cur = self._cur, None
        if cur:
            self._write(cur)

    def _write(self, cur: dict):
        cur["flushed"] = cur["last"]
        end = cur["last"] + POLL
        if cur["id"] is None and end - cur["start"] < MIN_SESSION:
            return
        try:
            db = self._conn()
            if cur["id"] is None:
                row = db.execute("SELECT id, start FROM sessions WHERE scene=? AND process=? AND source=? AND content=?"
                                 " AND end >= ? ORDER BY end DESC LIMIT 1", (*cur["key"], cur["start"] - MERGE_GAP)).fetchone()
                if row:
                    cur["id"], cur["start"] = row[0], min(row[1], cur["start"])
                else:
                    cur["id"] = db.execute("INSERT INTO sessions (scene, process, source, content, start, end)"
                                           " VALUES (?,?,?,?,?,?)", (*cur["key"], cur["start"], end)).lastrowid
            db.execute("UPDATE sessions SET end=? WHERE id=?", (end, cur["id"]))
            db.commit()
        except Exception as e:
            print(f"[ActivityLog] write failed: {e}", flush=True)

    # ------------------------------------------------------------------ upkeep
    def purge(self, now: Optional[float] = None) -> int:
        """Fold sessions older than the retention period into monthly totals; returns how many."""
        days = int(self._get("activity_retention_days", 90) or 0)
        if days <= 0:
            return 0
        now = time.time() if now is None else now
        cutoff = now - days * 86400
        db = self._conn()
        rows = db.execute("SELECT id, scene, process, source, content, start, end FROM sessions WHERE end < ?",
                          (cutoff,)).fetchall()
        for _id, scene, process, source, content, start, end in rows:
            month = time.strftime("%Y-%m", time.localtime(start))
            db.execute("INSERT INTO totals VALUES (?,?,?,?,?,?,1) ON CONFLICT(month, scene, process, source, content)"
                       " DO UPDATE SET secs = secs + excluded.secs, n = n + 1",
                       (month, scene, process, source, content, max(0.0, end - start)))
        db.execute("DELETE FROM sessions WHERE end < ?", (cutoff,))
        db.commit()
        return len(rows)

    def delete_item(self, scene: str, source: str, content: str):
        self._end()
        db = self._conn()
        for table in ("sessions", "totals"):
            db.execute(f"DELETE FROM {table} WHERE scene=? AND source=? AND content=?", (scene, source, content))
        db.commit()

    def clear(self):
        self._cur = None
        db = self._conn()
        db.execute("DELETE FROM sessions")
        db.execute("DELETE FROM totals")
        db.commit()
        db.execute("VACUUM")

    # ------------------------------------------------------------------ reading
    def _sessions(self, since: float) -> List[tuple]:
        self.flush()
        if not os.path.exists(self.path) and self._db is None:
            return []
        return self._conn().execute("SELECT scene, process, source, content, start, end FROM sessions WHERE end > ?",
                                    (since,)).fetchall()

    def stats(self, period: str = "week", now: Optional[float] = None, top: int = 30) -> dict:
        """Totals for the period: overall, per scene, the top items of each scene and the top programs."""
        since = period_start(period, now)
        items: Dict[tuple, list] = defaultdict(lambda: [0.0, 0])
        apps: Dict[str, float] = defaultdict(float)
        for scene, process, source, content, start, end in self._sessions(since):
            secs = max(0.0, end - max(start, since))
            it = items[(scene, source, content)]
            it[0] += secs
            it[1] += 1
            apps[process] += secs
        if period == "all" and (self._db is not None or os.path.exists(self.path)):
            for scene, process, source, content, secs, n in self._conn().execute(
                    "SELECT scene, process, source, content, secs, n FROM totals").fetchall():
                it = items[(scene, source, content)]
                it[0] += secs
                it[1] += n
                apps[process] += secs
        by_scene = {s: 0.0 for s in SCENES}
        tops: Dict[str, list] = {s: [] for s in SCENES}
        for (scene, source, content), (secs, n) in items.items():
            by_scene[scene] = by_scene.get(scene, 0.0) + secs
            tops.setdefault(scene, []).append({"scene": scene, "source": source, "content": content, "secs": secs, "n": n})
        for s in tops:
            tops[s].sort(key=lambda d: -d["secs"])
            tops[s] = tops[s][:top]
        app_list = sorted(({"process": p, "name": app_name(p), "secs": v} for p, v in apps.items()), key=lambda d: -d["secs"])
        sources: Dict[str, float] = defaultdict(float)
        for d in tops["video"]:
            sources[d["source"]] += d["secs"]
        return {"period": period, "total": sum(by_scene.values()), "by_scene": by_scene, "top": tops,
                "apps": app_list[:15], "video_sources": sorted(sources.items(), key=lambda kv: -kv[1])}

    def hourly(self, period: str = "week", now: Optional[float] = None) -> List[float]:
        """Seconds of activity in each hour of the day (0-23) over the period."""
        since = period_start(period, now)
        out = [0.0] * 24
        for *_, start, end in self._sessions(since):
            t = max(start, since)
            while t < end:
                lt = time.localtime(t)
                nxt = min(end, time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, 0, 0, 0, 0, -1)) + 3600)
                if nxt <= t:                          # clock change: step past it
                    nxt = min(end, t + 60)
                out[lt.tm_hour] += nxt - t
                t = nxt
        return out

    def local_tags(self, period: str = "week", now: Optional[float] = None) -> List[Tuple[str, str]]:
        """Tags worked out from the numbers alone (label, why). Empty until there is an hour of data."""
        st = self.stats(period, now)
        total = st["total"]
        if total < 3600:
            return []
        tags = []
        hours = self.hourly(period, now)
        night = sum(hours[h] for h in (23, 0, 1, 2, 3, 4)) / max(1.0, sum(hours))
        early = sum(hours[h] for h in (5, 6, 7, 8)) / max(1.0, sum(hours))
        if night >= 0.25:
            tags.append((tr("夜猫子"), tr("{share}% 的时间在 23 点到 5 点", share=round(night * 100))))
        if early >= 0.2:
            tags.append((tr("早起型"), tr("{share}% 的时间在 5 点到 9 点", share=round(early * 100))))
        share = {s: v / total for s, v in st["by_scene"].items()}
        if share.get("video", 0) >= 0.3:
            tags.append((tr("爱看视频"), tr("看视频占 {share}%", share=round(share['video'] * 100))))
        if share.get("game", 0) >= 0.25:
            tags.append((tr("游戏玩家"), tr("打游戏占 {share}%", share=round(share['game'] * 100))))
        if share.get("work", 0) >= 0.35:
            tags.append((tr("认真干活"), tr("写代码和工作占 {share}%", share=round(share['work'] * 100))))
        if st["video_sources"] and st["video_sources"][0][1] >= 1800:
            src, secs = st["video_sources"][0]
            tags.append((tr("常逛{src}", src=src), format_duration(secs)))
        for scene, fmt in (("game", tr("最近在玩「{}」")), ("work", tr("在做「{}」"))):
            if st["top"][scene] and st["top"][scene][0]["secs"] >= 1800:
                d = st["top"][scene][0]
                name = d["content"] if len(d["content"]) <= 20 else d["content"][:19] + "…"
                tags.append((fmt.format(name), format_duration(d["secs"])))
        return tags

    def export(self, path: str, period: str = "all"):
        """Write the statistics and the sessions to a .json or .md file."""
        st = self.stats(period, top=200)
        rows = self._sessions(period_start(period))
        if path.lower().endswith(".json"):
            data = {"exported": time.strftime("%Y-%m-%d %H:%M:%S"), "stats": st, "tags": self.local_tags(period),
                    "sessions": [{"scene": s, "process": p, "source": src, "content": c,
                                  "start": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(a)), "seconds": round(b - a)}
                                 for s, p, src, c, a, b in rows]}
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return
        lines = [tr("# 我的标签"), "", tr("导出时间：{when}，总时长：{time}", when=time.strftime('%Y-%m-%d %H:%M'), time=format_duration(st['total'])), ""]
        tags = self.local_tags(period)
        if tags:
            lines += [tr("## 标签"), ""] + [f"- {a}（{b}）" for a, b in tags] + [""]
        for s in SCENES:
            if st["top"][s]:
                lines += [f"## {tr(SCENE_TITLES[s])}", ""]
                lines += [f"- {d['content']}（{d['source']}，{format_duration(d['secs'])}）" for d in st["top"][s]]
                lines.append("")
        if st["apps"]:
            lines += [tr("## 常用软件"), ""] + [f"- {d['name']}：{format_duration(d['secs'])}" for d in st["apps"]]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
