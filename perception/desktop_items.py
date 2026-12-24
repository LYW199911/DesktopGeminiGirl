"""What lies on the user's desktop, and opening one of those things for them.

Items are opened by name from this list only, never by a path or command the model writes. Names that
look private are left out before anything is sent to the model.
"""
import os
import re
import sys
import threading
import time
from typing import Dict, List, NamedTuple, Optional, Tuple

from brain.activity_log import is_private
from .desktop_actor import LEVELS, is_risky

IS_WIN = sys.platform == "win32"
MAX_ITEMS = 100

FOLDER, PROGRAM, GAME, LINK, PICTURE, VIDEO, MUSIC, DOCUMENT, SCRIPT, OTHER = (
    "文件夹", "程序", "游戏", "网页", "图片", "视频", "音乐", "文档", "会直接运行的文件", "其他文件")
_KINDS = {
    PICTURE: "png jpg jpeg gif webp bmp heic tif tiff",
    VIDEO: "mp4 mkv mov avi webm wmv flv",
    MUSIC: "mp3 flac wav m4a ogg aac",
    DOCUMENT: "txt md pdf doc docx xls xlsx csv ppt pptx",         # (not docm, xlsm: they hold macros)
    SCRIPT: "exe com bat cmd ps1 vbs vbe js jse wsf wsh hta msi msix appx reg scr pif cpl msc jar py pyw sh command app",
}
_BY_EXT = {"." + e: kind for kind, exts in _KINDS.items() for e in exts.split()}
_RUNNERS = {"cmd", "powershell", "pwsh", "wscript", "cscript", "mshta", "rundll32", "regsvr32", "msiexec", "regedit", "bash",
            "wsl", "python", "pythonw", "py", "node", "java", "javaw", "control", "schtasks", "wmic", "conhost"}
_GAME_URL = re.compile(r"^(?:steam|com\.epicgames\.launcher|uplay|origin2?|battlenet|hoyoplay)://", re.I)
_GAME_DIR = re.compile(r"[\\/](?:steamapps|epic games|riot games|hoyoplay|genshin impact|star rail)[\\/]", re.I)


class Item(NamedTuple):
    name: str                      # as the desktop shows it
    path: str
    kind: str
    days: int                      # since it was last changed
    exists: bool = True            # False: a shortcut to something that is gone


def desktop_dirs() -> List[str]:
    """The user's desktop (it may be in OneDrive) and the one shared by all users."""
    if not IS_WIN:
        return [os.path.join(os.path.expanduser("~"), "Desktop")]
    import ctypes
    from .ui_element import _GUID
    out = []
    for guid in ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "{C4AA340D-F20F-4863-AFEF-F87EF2E6BA25}"):
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(_GUID(guid)), 0, None, ctypes.byref(p)) == 0:
            out.append(p.value)
        ctypes.windll.ole32.CoTaskMemFree(p)
    return out


def _shortcut(path: str) -> str:
    """Where a .lnk leads, "" if it does not say (store apps, the recycle bin)."""
    import ctypes
    from .ui_element import _GUID, _method, _release
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_GUID("{00021401-0000-0000-C000-000000000046}")), None, 1,
                                             ctypes.byref(_GUID("{000214F9-0000-0000-C000-000000000046}")), ctypes.byref(link))
        _method(link, 0, ctypes.c_void_p, ctypes.c_void_p)(link, ctypes.byref(_GUID("{0000010B-0000-0000-C000-000000000046}")),
                                                           ctypes.byref(file))
        _method(file, 5, ctypes.c_wchar_p, ctypes.c_uint32)(file, path, 0)                                 # IPersistFile::Load
        buf = ctypes.create_unicode_buffer(1024)
        _method(link, 3, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)(link, buf, 1024, None, 0)     # GetPath
        return os.path.expandvars(buf.value)
    except OSError:
        return ""
    finally:
        _release(file)
        _release(link)


def _url(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            m = re.search(r"^URL=(.+)$", f.read(8192), re.M | re.I)
        return m.group(1).strip() if m else ""
    except OSError:
        return ""


def _look(path: str) -> Tuple[str, str, bool]:
    """(kind, what it leads to, whether that is there)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".url":
        url = _url(path)
        kind = GAME if _GAME_URL.match(url) else LINK if re.match(r"https?://", url, re.I) else OTHER
        return kind, url, True
    if ext == ".lnk":
        target = _shortcut(path)
        if not target:
            return OTHER, "", True
        there = target.startswith("\\\\") or os.path.exists(target)     # (a network drive may take long to answer)
        stem, text = os.path.splitext(os.path.basename(target))
        if text.lower() == ".exe" and stem.lower() not in _RUNNERS:
            return (GAME if _GAME_DIR.search(target) else PROGRAM), target, there
        if target.startswith("\\\\"):
            return OTHER, target, True
        return (FOLDER if os.path.isdir(target) else _BY_EXT.get(text.lower(), OTHER)), target, there
    if os.path.isdir(path):
        return FOLDER, path, True
    return _BY_EXT.get(ext, OTHER), path, True


def scan(blocklist=(), dirs: Optional[List[str]] = None) -> List[Item]:
    """The things on the desktop, without hidden and private ones. Not for the GUI thread."""
    started = False
    if IS_WIN:
        import ctypes
        started = ctypes.windll.ole32.CoInitializeEx(None, 0) >= 0
    items, now = [], time.time()
    try:
        for folder in desktop_dirs() if dirs is None else dirs:
            try:
                entries = sorted(os.scandir(folder), key=lambda e: e.name.lower())
            except OSError:
                continue
            for e in entries:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if e.name.startswith((".", "~$")) or getattr(st, "st_file_attributes", 0) & 0x6:            # hidden, system
                    continue
                kind, target, there = _look(e.path)
                stem, ext = os.path.splitext(e.name)
                name = stem if ext.lower() in (".lnk", ".url") else e.name
                program = os.path.splitext(os.path.basename(target))[0] if kind in (PROGRAM, GAME, SCRIPT) else ""
                if is_private(program, name, blocklist) or is_private("", target, blocklist):
                    continue
                name = re.sub(r"[\[\]【】\r\n|]", " ", name).strip()                                       # (would break the tag)
                items.append(Item(name, e.path, kind, int(max(0, now - st.st_mtime) // 86400), there))
    finally:
        if started:
            ctypes.windll.ole32.CoUninitialize()
    return items[:MAX_ITEMS]


def _key(name: str) -> str:
    return re.sub(r"[\W_]+", "", name or "").lower()


def _words(text: str) -> set:
    """Latin words of three letters or more, and pairs of Chinese or Japanese characters."""
    t = (text or "").lower()
    out = {w for w in re.findall(r"[a-z0-9]{3,}", t)}
    for run in re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]{2,}", t):
        out |= {run[i:i + 2] for i in range(len(run) - 1)}
    return out - {"打开", "帮我", "启动", "点开", "看看", "那个", "这个", "一下", "文件", "运行", "open", "the"}


def worth_telling(items: List[Item], words: str, everything: bool) -> List[Item]:
    """What the model needs to know for these words of the user: all of it if they speak of the desktop,
    else only programs, and files that they name."""
    if everything:
        return list(items)
    said = _words(words)
    return [i for i in items if i.kind in (PROGRAM, GAME) or said & _words(i.name)]


def find(items: List[Item], name: str) -> Optional[Item]:
    """The item of this name. Not the first of several that it could mean."""
    key = _key(name)
    if not key:
        return None
    for same in (lambda i: i.name == name, lambda i: _key(i.name) == key,
                 lambda i: _key(os.path.splitext(i.name)[0]) == key, lambda i: len(key) >= 2 and key in _key(i.name)):
        hits = [i for i in items if same(i)]
        if hits:
            return hits[0] if len(hits) == 1 or len({_key(i.name) for i in hits}) == 1 else None
    return None


def judge_open(item: Item, level: str = "observe_only", refused: bool = False) -> Tuple[str, str]:
    """("no" | "ask" | "auto", why). refused: the user's words hold a no."""
    if level not in LEVELS or level == "observe_only":
        return "no", "设置里是「只看不点」"
    if not item.exists:
        return "no", "这个快捷方式指向的东西已经不在了"
    if level == "confirm_each":
        return "ask", "设置里是「每次都问我」"
    if refused:
        return "ask", "主人的话像是不同意"
    if item.kind in (SCRIPT, OTHER):
        return "ask", "打开它可能会直接运行"
    if is_risky(item.name):
        return "ask", "它的名字像是不只是打开来看"
    return "auto", ""


def open_item(item: Item) -> str:
    """Opens it as a double click would. Returns why not, or ""."""
    if not IS_WIN:
        return "这个系统还不支持"
    if not os.path.exists(item.path):
        return "它已经不在桌面上了"
    try:
        os.startfile(item.path)
        return ""
    except OSError as e:
        return "Windows 没让打开" if getattr(e, "winerror", 0) != 1223 else "您在系统的提示里点了取消"      # 1223: UAC


def _icons() -> Dict[str, Tuple[int, int]]:
    import ctypes
    from ctypes import wintypes
    from .ui_element import _GUID, _method, _release
    u, ole32, P = ctypes.windll.user32, ctypes.windll.ole32, ctypes.c_void_p
    find_window = ctypes.WINFUNCTYPE(wintypes.HWND, wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)(("FindWindowExW", u))
    view, top = None, find_window(None, None, "Progman", None)
    view = find_window(top, None, "SHELLDLL_DefView", None) if top else None
    top = None
    while not view:                                 # with a moving wallpaper the icons live in another window
        top = find_window(None, top, "WorkerW", None)
        if not top:
            return {}
        view = find_window(top, None, "SHELLDLL_DefView", None)
    lst = find_window(view, None, "SysListView32", None)
    if not lst or not u.IsWindowVisible(wintypes.HWND(lst)):
        return {}
    started = ole32.CoInitializeEx(None, 0) >= 0
    uia, root, cond, found, out = P(), P(), P(), P(), {}
    try:
        ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_GUID("{FF48DBA4-60EF-4201-AA87-54103EEF594E}")), None, 1,
                                             ctypes.byref(_GUID("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")), ctypes.byref(uia))
        _method(uia, 6, wintypes.HWND, ctypes.POINTER(P))(uia, lst, ctypes.byref(root))                    # ElementFromHandle
        _method(uia, 21, ctypes.POINTER(P))(uia, ctypes.byref(cond))                                       # CreateTrueCondition
        _method(root, 6, ctypes.c_int, P, ctypes.POINTER(P))(root, 2, cond, ctypes.byref(found))           # FindAll, children
        n = ctypes.c_int()
        _method(found, 3, ctypes.POINTER(ctypes.c_int))(found, ctypes.byref(n))
        for i in range(min(n.value, 400)):
            el, name, r = P(), P(), wintypes.RECT()
            _method(found, 4, ctypes.c_int, ctypes.POINTER(P))(found, i, ctypes.byref(el))
            try:
                _method(el, 23, ctypes.POINTER(P))(el, ctypes.byref(name))
                _method(el, 43, ctypes.POINTER(wintypes.RECT))(el, ctypes.byref(r))
                if name and r.right > r.left:
                    out[_key(ctypes.wstring_at(name))] = ((r.left + r.right) // 2, (r.top + r.bottom) // 2)
            finally:
                if name:
                    ctypes.windll.oleaut32.SysFreeString(name)
                _release(el)
    finally:
        for obj in (found, cond, root, uia):
            _release(obj)
        if started:
            ole32.CoUninitialize()
    return out


def icon_spots(timeout: float = 2.0) -> Dict[str, Tuple[int, int]]:
    """{key of the name: the middle of its icon, in physical pixels}; {} if the desktop does not tell."""
    if not IS_WIN:
        return {}
    got = []

    def run():
        try:
            got.append(_icons())
        except Exception:
            pass

    t = threading.Thread(target=run, daemon=True)   # Explorer may hang
    t.start()
    t.join(timeout)
    return got[0] if got else {}


def spot_of(item: Item, spots: Dict[str, Tuple[int, int]]) -> Optional[Tuple[int, int]]:
    """Where the icon is, if nothing covers it. Windows may hide the ending of a file name."""
    p = spots.get(_key(item.name)) or spots.get(_key(os.path.splitext(item.name)[0]))
    if not p:
        return None
    from .window_tracker import window_at
    return p if is_desktop(window_at(*p)) else None


def is_desktop(window: dict) -> bool:
    """The desktop itself, not a folder window."""
    if window.get("process") != "explorer.exe" or not window.get("hwnd"):
        return False
    import ctypes
    from ctypes import wintypes
    buf = ctypes.create_unicode_buffer(64)
    ctypes.windll.user32.GetClassNameW(wintypes.HWND(window["hwnd"]), buf, 64)
    return buf.value in ("Progman", "WorkerW")
