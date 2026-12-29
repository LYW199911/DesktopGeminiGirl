"""What the Antigravity command line (agy) keeps of every line she says: the talk, and the screenshot with it.

agy writes that under the user's home, whatever disk the pet is on, and never clears it: about 0.8 MB each time.
Here it is counted, moved to a folder the user picks, exported and cleared. Only her own talks: the user may work
with agy as well, and those talks are never touched. In the user's folder:

    哈Gemi缓存/截图/2026-12-28/213840_c57d8c91.jpg      pictures, to look at
    哈Gemi缓存/对话/2026-12-28.zip                       everything else, about a seventh of its size

Nothing is deleted before what was written in its place has been read back.
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import zipfile
from collections import defaultdict
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from brain import agy_session
from brain.agy_session import NO_WINDOW
from lang import later, tr

FOLDER, PICTURES, TALKS = "哈Gemi缓存", "截图", "对话"
IDLE_SECONDS = 600.0            # a talk that has changed since then may still be going on
AT_ONCE = 200                   # talks in one call of agy
FIRST_WORDS = "【系统人设与角色准则】"       # how every question of hers begins
_ZIP = re.compile(r"\d{4}-\d\d-\d\d(_\d+)?\.zip")
_DAY = re.compile(r"\d{4}-\d\d-\d\d")
_PICTURE = re.compile(r"\d{6}_[0-9a-f]{8}(_\d+)?\.(jpg|jpeg|png|webp)")
busy = threading.Lock()         # one at a time


class Trouble(RuntimeError):
    """Something the user can be told as it is."""


class Talk(NamedTuple):
    id: str
    when: float
    files: Tuple[str, ...]      # all of them, pictures too
    size: int

    @property
    def day(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(self.when))


class Size(NamedTuple):
    talks: int = 0
    pictures: int = 0
    here: int = 0               # bytes where agy keeps them
    moved: int = 0              # bytes in the user's folder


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


def talks(idle: float = IDLE_SECONDS, stop: Callable[[], bool] = lambda: False) -> List[Talk]:
    """Her finished talks, the oldest first."""
    found, now = [], time.time()
    try:
        names = os.listdir(_talks_dir())
    except OSError:
        return []
    for name in names:
        if stop():
            break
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


# ---- the user's folder ----
def _kept(root: str) -> List[str]:
    """The files this module has put there. Nothing else in that folder is ours."""
    found = []
    try:
        d = os.path.join(root, TALKS)
        found += [os.path.join(d, n) for n in os.listdir(d) if _ZIP.fullmatch(n)]
    except OSError:
        pass
    try:
        d = os.path.join(root, PICTURES)
        for day in filter(_DAY.fullmatch, os.listdir(d)):
            found += [os.path.join(d, day, n) for n in os.listdir(os.path.join(d, day)) if _PICTURE.fullmatch(n)]
    except OSError:
        pass
    return sorted(found)


def _tidy(root: str):
    """Takes away the folders that are empty now."""
    if not root:
        return
    try:
        days = [os.path.join(root, PICTURES, n) for n in os.listdir(os.path.join(root, PICTURES)) if _DAY.fullmatch(n)]
    except OSError:
        days = []
    for d in days + [os.path.join(root, PICTURES), os.path.join(root, TALKS), root]:
        try:
            os.rmdir(d)
        except OSError:
            pass


def measure(root: str = "") -> Size:
    hers, kept = talks(0), _kept(root) if root else []
    pictures = sum(_is_picture(p) for t in hers for p in t.files) + sum(_is_picture(p) for p in kept)
    count = len(hers)
    for p in kept:
        if p.endswith(".zip"):
            try:
                with zipfile.ZipFile(p) as z:
                    count += len({n.split("/")[0] for n in z.namelist()})
            except (OSError, zipfile.BadZipFile):
                pass
    return Size(count, pictures, sum(t.size for t in hers), sum(os.path.getsize(p) for p in kept))


def place(folder: str) -> str:
    """Her folder inside the one the user picked. Trouble if it is no good."""
    folder = os.path.abspath(folder)
    home = os.path.dirname(os.path.dirname(_brain()))
    if os.path.normcase(folder + os.sep).startswith(os.path.normcase(home + os.sep)):
        raise Trouble(later("这就是 Antigravity 自己的文件夹，换一个别的。"))
    root = folder if os.path.basename(folder) == FOLDER else os.path.join(folder, FOLDER)
    try:
        os.makedirs(root, exist_ok=True)
        fd, probe = tempfile.mkstemp(dir=root)
        os.close(fd)
        os.remove(probe)
    except OSError:
        raise Trouble(later("这个文件夹写不进去，换一个。")) from None
    return root


def there(root: str) -> bool:
    """Whether that disk is there today. The folder itself may be gone, cleared away with the last file in it: it is made again."""
    return bool(root) and os.path.isdir(os.path.dirname(root))


def _room(folder: str, needed: float):
    if shutil.disk_usage(folder).free < needed + 200e6:
        raise Trouble(tr("那边空间不够，大约要 {size}。", size=words(needed + 200e6)))


def _name(folder: str, name: str, ending: str) -> str:
    path, n = os.path.join(folder, name + ending), 2
    while os.path.exists(path):
        path, n = os.path.join(folder, f"{name}_{n}{ending}"), n + 1
    return path


def _copy(source: str, target: str):
    shutil.copy2(source, target + ".part")
    with open(source, "rb") as a, open(target + ".part", "rb") as b:
        while True:
            x = a.read(1 << 20)
            if x != b.read(1 << 20):
                raise OSError("the copy is not the same")
            if not x:
                break
    os.replace(target + ".part", target)


def _drop(path: str):
    try:
        os.remove(path)
    except OSError:
        pass


def _put(z: zipfile.ZipFile, talk: Talk, pictures: bool):
    for p in talk.files:
        if pictures or not _is_picture(p):
            inside = os.path.relpath(p, _brain()) if p.startswith(_brain() + os.sep) else os.path.join(talk.id, os.path.basename(p))
            z.write(p, inside.replace(os.sep, "/"), zipfile.ZIP_STORED if _is_picture(p) else zipfile.ZIP_DEFLATED)


def _check(path: str):
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise OSError("the archive cannot be read back")


# ---- what the user can do ----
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


def move(agy: str, root: str, before: Optional[float] = None, progress: Callable[[int, int], None] = lambda i, n: None,
         stop: Callable[[], bool] = lambda: False, old: str = "", settled: Callable[[], None] = lambda: None) -> int:
    """Takes her talks (those older than `before`), and what is in the `old` folder, to `root`. The bytes freed by it.
    settled: called once `root` holds all that `old` held; from then on it is the place.
    It can be stopped, or the program can end, at any point: the next time it goes on."""
    _room(root, 0)
    if old and os.path.normcase(os.path.abspath(old)) != os.path.normcase(os.path.abspath(root)):
        kept = _kept(old)
        _room(root, sum(map(os.path.getsize, kept)))
        copies = []
        try:
            for p in kept:
                sub = os.path.dirname(os.path.relpath(p, old))
                os.makedirs(os.path.join(root, sub), exist_ok=True)
                target = _name(os.path.join(root, sub), *os.path.splitext(os.path.basename(p)))
                copies += [target, target + ".part"]
                _copy(p, target)
        except BaseException:
            for p in copies:
                _drop(p)
            _tidy(root)
            raise
        settled()
        for p in kept:
            _drop(p)
        _tidy(old)
    else:
        settled()
    days: Dict[str, List[Talk]] = defaultdict(list)
    for t in talks(stop=stop):
        if before is None or t.when < before:
            days[t.day].append(t)
    total, done, freed = sum(map(len, days.values())), 0, 0
    _room(root, sum(t.size for d in days.values() for t in d) * 0.4)
    for day, those in sorted(days.items()):
        if stop():
            break
        os.makedirs(os.path.join(root, TALKS), exist_ok=True)
        part = os.path.join(root, TALKS, day + ".part")
        made = []
        try:
            with zipfile.ZipFile(part, "w") as z:
                for t in those:
                    if stop():
                        raise InterruptedError
                    _put(z, t, pictures=False)
                    for p in filter(_is_picture, t.files):
                        folder = os.path.join(root, PICTURES, day)
                        os.makedirs(folder, exist_ok=True)
                        target = _name(folder, time.strftime("%H%M%S_", time.localtime(os.path.getmtime(p))) + t.id[:8], os.path.splitext(p)[1].lower())
                        made += [target, target + ".part"]
                        _copy(p, target)
                    done += 1
                    progress(done, total)
            _check(part)
            os.replace(part, _name(os.path.join(root, TALKS), day, ".zip"))
        except BaseException as e:                  # this day stays where it was
            for p in made + [part]:
                _drop(p)
            _tidy(root)
            if isinstance(e, InterruptedError):
                break
            raise
        freed += _forget(agy, those)
    return freed


def export(target: str, root: str = "", progress: Callable[[int, int], None] = lambda i, n: None,
           stop: Callable[[], bool] = lambda: False) -> int:
    """All of it as one zip file; nothing is taken away. The size of the file."""
    hers, kept = talks(0), _kept(root) if root else []
    if not hers and not kept:
        raise Trouble(later("现在没有缓存。"))
    _room(os.path.dirname(target), sum(t.size for t in hers) * 0.4 + sum(map(os.path.getsize, kept)))
    part = target + ".part"
    try:
        with zipfile.ZipFile(part, "w") as z:
            for i, t in enumerate(hers):
                if stop():
                    raise InterruptedError
                _put(z, t, pictures=True)
                progress(i + 1, len(hers) + len(kept))
            for i, p in enumerate(kept):
                if stop():
                    raise InterruptedError
                z.write(p, "已搬走的/" + os.path.relpath(p, root).replace(os.sep, "/"), zipfile.ZIP_STORED)
                progress(len(hers) + i + 1, len(hers) + len(kept))
        _check(part)
        os.replace(part, target)
    finally:
        _drop(part)
    return os.path.getsize(target)


def clear(agy: str, root: str = "") -> int:
    """Deletes all of it, for good. The bytes freed by it."""
    freed = _forget(agy, talks())
    for p in _kept(root) if root else []:
        size = os.path.getsize(p)
        os.remove(p)
        freed += size
    _tidy(root)
    return freed


def move_older(agy: str, root: str, logger=None, stop: Callable[[], bool] = lambda: False):
    """Now and then, by itself: the talks of the days before today, so that a day makes one archive."""
    def run():
        if not busy.acquire(blocking=False):
            return
        try:
            os.makedirs(root, exist_ok=True)
            today = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
            freed = move(agy, root, today, stop=stop)
            if freed and logger:
                logger.info(f"缓存搬到了 {root}，C 盘腾出 {words(freed)}。" if os.name == "nt" else f"缓存搬到了 {root}，腾出 {words(freed)}。")
        except (OSError, Trouble, zipfile.BadZipFile) as e:
            if logger:
                logger.warning(f"缓存这次没搬成，还在原处: {e}")
        finally:
            busy.release()
    if agy and there(root):
        threading.Thread(target=run, daemon=True).start()
