"""Whether Claude Code, Codex or Antigravity is at work on this computer, has finished, or asks the user something.

All write records to the user's folder. Of the first two this reads the end of the records that are being written
just now, of Antigravity the columns with the state of its conversations. It keeps nothing but the state and the
times: no words, no code, no file names. Nothing is installed into the assistants and nothing is sent anywhere.
That Claude Code or Codex waits for a permission is not in their records, so it cannot be told from a command that
takes long.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple
from urllib.parse import quote

WORK, DONE, ASK, STOP = "work", "done", "ask", "stop"
CLAUDE, CODEX, ANTIGRAVITY = "Claude Code", "Codex", "Antigravity"
FRESH = 15 * 60.0               # a record not written for so long is not looked at (again)
DAY = 86400.0
SILENT = 30 * 60.0              # at work without a word for so long: it was closed
TAIL = 512 * 1024               # of a record seen for the first time
CODEX_DAYS = 14                 # records lie in a folder for the day they were begun on
_QUESTIONS = ("AskUserQuestion", "ExitPlanMode")


class News(NamedTuple):
    kind: str                   # DONE or ASK
    who: str
    seconds: float              # how long it had worked
    at: float


def _time(d: dict) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(d["timestamp"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError):
        return None


def claude_state(d: dict) -> Optional[str]:
    kind, m = d.get("type"), d.get("message")
    if kind not in ("user", "assistant") or not isinstance(m, dict) or d.get("isSidechain") or d.get("isMeta"):
        return None
    parts = m.get("content")
    if isinstance(parts, str):
        parts = [{"type": "text", "text": parts}]
    parts = [p for p in parts or [] if isinstance(p, dict)]
    if kind == "user":
        words = next((str(p.get("text", "")) for p in parts if p.get("type") == "text"), "")
        if words.startswith("[Request interrupted"):
            return STOP
        return None if words.startswith("<") else WORK          # (a command of the program itself: no answer may follow)
    if d.get("isApiErrorMessage") or m.get("model") == "<synthetic>":
        return STOP
    if any(p.get("type") == "tool_use" and p.get("name") in _QUESTIONS for p in parts):
        return ASK
    return DONE if m.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens", "refusal") else WORK


def codex_state(d: dict) -> Optional[str]:
    p = d.get("payload")
    if d.get("type") != "event_msg" or not isinstance(p, dict):
        return None
    return {"task_started": WORK, "turn_started": WORK, "task_complete": DONE, "turn_complete": DONE,
            "turn_aborted": STOP}.get(p.get("type"))


class _Session:
    silent = SILENT

    def __init__(self, who: str):
        self.who = who
        self.state, self.since, self.last = STOP, 0.0, 0.0

    def set(self, state: str, at: float) -> Optional[News]:
        before, self.state, self.last = self.state, state, at
        if state == WORK and before != WORK and before != ASK:
            self.since = at
        if state in (DONE, ASK) and before == WORK:
            return News(state, self.who, max(0.0, at - self.since), at)
        return None

    def working(self, now: float) -> bool:
        return self.state == WORK and now - self.last < self.silent


class _Record(_Session):
    """One of Claude Code or Codex."""

    def __init__(self, path: str, who: str):
        super().__init__(who)
        self.path = path
        self.pos: Optional[int] = None
        self._rest = b""

    def read(self, now: float) -> List[News]:
        with open(self.path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            first = self.pos is None
            if first or size < self.pos:
                self.pos, self._rest = max(0, size - TAIL), b""
                cut = self.pos > 0
            else:
                cut = False
            if size == self.pos:
                return []
            f.seek(self.pos)
            data = f.read(size - self.pos)
        self.pos = size
        lines = (self._rest + data).split(b"\n")
        self._rest = lines.pop()                # not written to its end yet
        news = []
        for line in lines[1:] if cut else lines:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                n = self._take(d, now)
                if n and not first:             # (what was over before she looked is no news)
                    news.append(n)
        return news

    def _take(self, d: dict, now: float) -> Optional[News]:
        state = (claude_state if self.who == CLAUDE else codex_state)(d)
        return self.set(state, min(now, _time(d) or now)) if state else None


class _Antigravity:
    """Its lists of conversations: one of the program, one of the command line (agy). The program's list has those
    of the command line as well, but never at work. The pet has agy write her lines: that is not told about."""
    LISTS = (("antigravity", "and source not like '%_CLI'"), ("antigravity-cli", ""))
    ASKED = ("select conversation_id, status, not_fully_idle, has_waiting_steps, killed, last_modified_time, last_user_input_time "
             "from conversation_summaries where last_modified_time > ? and agent_name <> 'hagemi' and nesting_depth = 0 ")

    def __init__(self):
        self._seen: Dict[str, _Session] = {}

    @staticmethod
    def _time(text) -> float:
        text = str(text)                        # 2026-12-26 14:08:10.0680731+00:00
        t = datetime.fromisoformat(text[:19])
        zone = text[-6:] if text[-6:-5] in "+-" and text[-3:-2] == ":" else "+00:00"
        return t.replace(tzinfo=datetime.fromisoformat("2000-01-01T00:00:00" + zone).tzinfo).timestamp()

    def look(self, now: float) -> List[News]:
        news = []
        since = f"{datetime.fromtimestamp(now - SILENT, timezone.utc) - timedelta(days=1):%Y-%m-%d %H:%M:%S}"      # (a day: whatever zone it is in)
        for folder, more in self.LISTS:
            path = os.path.join(_gemini_home(), folder, "conversation_summaries.db")
            if not os.path.isfile(path):
                continue
            try:
                with closing(sqlite3.connect(f"file:{quote(path)}?mode=ro", uri=True, timeout=0.3)) as db:
                    rows = db.execute(self.ASKED + more, (since,)).fetchall()
            except sqlite3.Error:               # being written, or of another version
                continue
            for row in rows:
                n = self._take(row, now)
                if n:
                    news.append(n)
        for key in [k for k, s in self._seen.items() if now - s.last > 2 * DAY]:
            del self._seen[key]
        return news

    def _take(self, row, now: float) -> Optional[News]:
        key, status, busy, waits, killed, changed, asked = row
        at = min(now, self._time(changed))
        state = STOP if killed else ASK if waits else WORK if busy or str(status).endswith("_RUNNING") else DONE
        s = self._seen.get(key)
        if s is None:
            s = self._seen[key] = _Session(ANTIGRAVITY)
            s.silent = 10 * 60.0                # (it writes every few seconds, and stays "running" for ever when it is killed)
        elif s.state == state:
            s.last = at
            return None
        n = s.set(state, at)
        if state == WORK:
            s.since = min(at, self._time(asked))
        return n

    def working(self, now: float) -> bool:
        return any(s.working(now) for s in self._seen.values())


def _claude_home() -> str:
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def _codex_home() -> str:
    return os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")


def _gemini_home() -> str:
    return os.path.expanduser("~/.gemini")


def _files(folder: str, now: float) -> Iterator[str]:
    try:
        with os.scandir(folder) as found:
            for e in found:
                if e.name.endswith(".jsonl") and e.is_file() and now - e.stat().st_mtime < FRESH:
                    yield e.path
    except OSError:
        return


def _is_helper(path: str) -> bool:
    """A Codex session that another one has started: the user is told about that one."""
    try:
        with open(path, "rb") as f:
            source = (json.loads(f.readline(4 * 1024 * 1024)).get("payload") or {}).get("source")
        return isinstance(source, dict) and "subagent" in source
    except (OSError, ValueError, AttributeError):
        return False


def records(now: float) -> Iterator[Tuple[str, str]]:
    """(file, whose) of all sessions written lately."""
    try:
        with os.scandir(os.path.join(_claude_home(), "projects")) as found:
            projects = [e.path for e in found if e.is_dir()]
    except OSError:
        projects = []
    for p in projects:
        for f in _files(p, now):
            yield f, CLAUDE
    today = datetime.fromtimestamp(now)
    for n in range(-1, CODEX_DAYS):
        day = today - timedelta(days=n)
        for f in _files(os.path.join(_codex_home(), "sessions", f"{day:%Y}", f"{day:%m}", f"{day:%d}"), now):
            yield f, CODEX


class AgentWatch:
    """look() does the work; start() lets a thread of its own do it every few seconds."""
    EVERY, SEARCH = 3.0, 12.0

    def __init__(self):
        self._records: Dict[str, Optional[_Record]] = {}
        self._antigravity = _Antigravity()
        self._news: List[News] = []
        self._lock = threading.Lock()
        self._busy: Tuple[str, ...] = ()
        self._searched = float("-inf")
        self._stop: Optional[threading.Event] = None

    @property
    def running(self) -> bool:
        return self._stop is not None

    def start(self):
        if self._stop is None:
            self._records, self._news, self._searched, self._antigravity = {}, [], float("-inf"), _Antigravity()
            self._stop = stop = threading.Event()
            threading.Thread(target=self._run, args=(stop,), name="agent-watch", daemon=True).start()

    def stop(self):
        if self._stop is not None:
            self._stop.set()
            self._stop = None
        self._busy = ()

    def _run(self, stop: threading.Event):
        while not stop.is_set():
            try:
                self.look(time.time())
            except Exception as e:              # a record in a form that is not known yet
                print(f"[AgentWatch] {type(e).__name__}: {e}", flush=True)
            stop.wait(self.EVERY)

    def look(self, now: float):
        if now - self._searched >= self.SEARCH or now < self._searched:
            self._searched = now
            found = dict(records(now))
            for path, who in found.items():
                if path not in self._records:
                    self._records[path] = None if who == CODEX and _is_helper(path) else _Record(path, who)
            for path in [p for p, r in self._records.items() if p not in found and not (r and r.working(now))]:
                del self._records[path]
        news = self._antigravity.look(now)
        for r in self._records.values():
            if r is not None:
                try:
                    news += r.read(now)
                except OSError:
                    pass
        with self._lock:
            self._news += news
            busy = {r.who for r in self._records.values() if r is not None and r.working(now)}
            self._busy = tuple(sorted(busy | ({ANTIGRAVITY} if self._antigravity.working(now) else set())))

    def working(self) -> Tuple[str, ...]:
        """Who is at work just now."""
        return self._busy

    def news(self) -> List[News]:
        with self._lock:
            news, self._news = self._news, []
        return news
