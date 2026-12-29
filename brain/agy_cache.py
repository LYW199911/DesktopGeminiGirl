"""What the Antigravity command line (agy) keeps of every line she says: the talk, and the screenshot with it.

agy writes that under the user's home, whatever disk the pet is on, and never clears it: about 0.8 MB each time.
She never reads it again. Here it is counted and cleared. Only her own talks: the user may work with agy as well,
and those talks are never touched.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from typing import List, NamedTuple, Tuple

from brain import agy_session
from brain.agy_session import NO_WINDOW

IDLE_SECONDS = 600.0            # a talk that has changed since then may still be going on
AT_ONCE = 200                   # talks in one call of agy
FIRST_WORDS = "【系统人设与角色准则】"       # how every question of hers begins
busy = threading.Lock()         # one at a time


class Talk(NamedTuple):
    id: str
    when: float
    files: Tuple[str, ...]      # all of them, pictures too
    size: int


class Size(NamedTuple):
    talks: int = 0
    pictures: int = 0
    bytes: int = 0


def words(size: float) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB" if size >= 1e6 else f"{size / 1e3:.0f} KB"


def _brain() -> str:
    return agy_session.TALKS


def _talks_dir() -> str:
    return os.path.join(os.path.dirname(_brain()), "conversations")


def _is_picture(path: str) -> bool:
    return path.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))


# ---- which talks are hers ----
def _hers(db: str, folder: str) -> bool:
    try:
        c = sqlite3.connect("file:" + db.replace("\\", "/").replace("?", "%3f").replace("#", "%23") + "?mode=ro&immutable=1", uri=True)
        try:
            about = b"".join(bytes(r[0] or b"") for r in c.execute("select data from trajectory_metadata_blob"))
        finally:
            c.close()
        if b"hagemi_agy" in about or b"hagemi_edit_" in about:      # the folders only she works in
            return True
    except (sqlite3.Error, TypeError):
        pass
    asked = []                  # she used to work in the program's own folder: then it is the one question that tells
    try:
        with open(os.path.join(folder, ".system_generated", "logs", "transcript.jsonl"), encoding="utf-8") as f:
            for line in f:
                step = json.loads(line)
                if step.get("type") == "USER_INPUT":
                    asked.append(str(step.get("content") or ""))
    except (OSError, ValueError, AttributeError):
        return False
    return len(asked) == 1 and re.sub(r"^\s*<USER_REQUEST>\s*", "", asked[0]).startswith(FIRST_WORDS)


def talks(idle: float = IDLE_SECONDS) -> List[Talk]:
    """Her finished talks, the oldest first."""
    found, now = [], time.time()
    try:
        names = os.listdir(_talks_dir())
    except OSError:
        return []
    for name in names:
        talk = name[:-3]
        if not name.endswith(".db") or not agy_session._TALK_ID.fullmatch(talk):
            continue
        db, folder = os.path.join(_talks_dir(), name), os.path.join(_brain(), talk)
        files = [p for p in (db, db + "-wal", db + "-shm") if os.path.isfile(p)]
        for at, dirs, inside in os.walk(folder):
            files += [os.path.join(at, n) for n in inside]
        try:
            stats = [os.stat(p) for p in files]
        except OSError:                             # it is being written
            continue
        when = max((s.st_mtime for s in stats), default=now)
        if now - when >= idle and _hers(db, folder):
            found.append(Talk(talk, when, tuple(files), sum(s.st_size for s in stats)))
    return sorted(found, key=lambda t: t.when)


def measure() -> Size:
    hers = talks(0)
    return Size(len(hers), sum(_is_picture(p) for t in hers for p in t.files), sum(t.size for t in hers))


def _drop(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


def _forget(agy: str, gone: List[Talk]) -> int:
    """Deletes these talks where agy keeps them. How many bytes that gave back."""
    for i in range(0, len(gone), AT_ONCE):          # agy clears its own list and the talk, but leaves the folder
        try:
            subprocess.run([agy, "conversations", "clean", "--yes", *(t.id for t in gone[i:i + AT_ONCE])], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, creationflags=NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
    back = 0
    for t in gone:
        shutil.rmtree(os.path.join(_brain(), t.id), ignore_errors=True)
        for p in t.files:                           # (an agy without that command)
            _drop(p)
        back += t.size - sum(os.path.getsize(p) for p in t.files if os.path.exists(p))
    return back


def clear(agy: str) -> int:
    """Deletes all of it, for good. The bytes freed by it."""
    return _forget(agy, talks())


def clear_quietly(agy: str, logger=None):
    """Now and then, by itself, if the user wants that: her finished talks go."""
    def run():
        if not busy.acquire(blocking=False):
            return
        try:
            freed = clear(agy)
            if freed and logger:
                logger.info(f"自动清理了 Antigravity 留下的旧对话和截图，腾出 {words(freed)}。")
        except OSError as e:
            if logger:
                logger.warning(f"缓存这次没清成，过一会儿再试: {e}")
        finally:
            busy.release()
    if agy:
        threading.Thread(target=run, daemon=True).start()
