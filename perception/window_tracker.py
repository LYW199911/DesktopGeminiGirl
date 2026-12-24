import os
import re
import sys
import subprocess
from typing import Tuple, Dict, Any, Optional

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
else:
    ctypes = None
    wintypes = None
    user32 = None
    kernel32 = None
    PROCESS_QUERY_LIMITED_INFORMATION = 0

# Self-ignore list: never critique our own pet, terminal, or launcher!
SELF_PROCESS_NAMES = [
    "python.exe", "pythonw.exe", "python", "python3", "ha-gemi", "hagemi"
]

SELF_TITLE_KEYWORDS = [
    "gemini desktop pet", "ha-gemi", "哈gemi", "辉星喵喵子"
]

GAME_PROCESS_KEYWORDS = [
    "steam", "genshin", "starrail", "honkai", "epicgames", "league", "riot",
    "valorant", "dota2", "cs2", "csgo", "minecraft", "javaw", "blackmyth", "wukong",
    "eldenring", "monsterhunter", "overwatch", "apex", "pubg", "tslgame",
    "wutheringwaves", "zenlesszonezero", "zzz", "endfield", "palworld",
    "cyberpunk2077", "baldursgate3", "bg3", "sekiro", "darktide", "helldivers",
    "residentevil", "hades"
]

VIDEO_PROCESS_NAMES = [
    "potplayer64.exe", "potplayer.exe", "vlc.exe", "mpv.exe", "bilibili.exe",
    "iina", "vlc", "quicktime player", "bilibili"
]

VIDEO_TITLE_KEYWORDS = [
    "哔哩哔哩", "bilibili", "youtube", "腾讯视频", "爱奇艺", "优酷",
    "douyin", "抖音", "tiktok", "twitch", "acfun", "niconico",
    "直播", "电影", "动漫", "剧场版",
    "番剧", "录播", "up主", "up:"
]
# Whole words only: "Notepad" is no episode, "Live2D" no live stream
VIDEO_TITLE_RE = re.compile(r"(?<![a-z0-9])(?:live|season|ep\.?\s?\d+|s\d+e\d+)(?![a-z0-9])|第\s*[0-9一二三四五六七八九十百]+\s*(?:[集话話期]|季(?!度))|全\s*\d+\s*集")

DEV_PROCESS_KEYWORDS = [
    "code.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "clion64.exe", "cursor.exe", "sublime_text.exe",
    "code", "cursor", "xcode", "pycharm", "intellij", "clion", "terminal", "iterm2", "warp", "sublime text"
]

CURRENT_PID = os.getpid()

def get_foreground_window_info() -> Dict[str, Any]:
    """Extract foreground window handle/id, title, process name, window rect and categorized scene."""
    if IS_WIN:
        return _get_win_window_info()
    elif IS_MAC:
        return _get_mac_window_info()
    else:
        return _get_linux_window_info()

def window_info(hwnd: int) -> Dict[str, Any]:
    """The same as get_foreground_window_info, for any window (Windows only)."""
    return _get_win_window_info(hwnd) if IS_WIN else {}


def window_at(x: int, y: int) -> Dict[str, Any]:
    """The top-level window a click at this physical screen point would reach (Windows only)."""
    if not IS_WIN:
        return {}
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    user32.GetAncestor.restype = wintypes.HWND
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    return window_info(user32.GetAncestor(wintypes.HWND(hwnd), 2) or hwnd) if hwnd else {}


def front_window_info() -> Dict[str, Any]:
    """The foreground window or, while that is one of the pet's own, the user's window behind it."""
    info = get_foreground_window_info()
    if not IS_WIN or not info.get("is_self"):
        return info
    user32.GetTopWindow.restype = user32.GetWindow.restype = wintypes.HWND
    hwnd = user32.GetTopWindow(None)
    for _ in range(400):
        if not hwnd:
            break
        if user32.IsWindowVisible(wintypes.HWND(hwnd)) and not user32.IsIconic(wintypes.HWND(hwnd)):
            cloaked = wintypes.DWORD()              # windows of other virtual desktops, suspended store apps
            ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            if not cloaked.value:
                other = window_info(hwnd)
                rect = other.get("rect") or {}
                if other.get("title") and not other.get("is_self") and rect.get("width", 0) > 200 and rect.get("height", 0) > 150:
                    return other
        hwnd = user32.GetWindow(wintypes.HWND(hwnd), 2)
    return info


def _get_win_window_info(hwnd: int = 0) -> Dict[str, Any]:
    """Windows implementation via Win32 API."""
    hwnd = hwnd or user32.GetForegroundWindow()
    if not hwnd:
        return {"hwnd": 0, "title": "", "process": "", "scene": "desktop", "rect": None, "is_self": False}

    # Window title
    length = user32.GetWindowTextLengthW(hwnd)
    title_buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, title_buf, length + 1)
    title = title_buf.value.strip()

    # Process name & PID
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process_name = ""

    h_process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if h_process:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h_process, 0, buf, ctypes.byref(size)):
            process_name = os.path.basename(buf.value).lower()
        kernel32.CloseHandle(h_process)

    # Check if this window belongs to our desk pet or our own terminal
    is_self = False
    if pid.value == CURRENT_PID:
        is_self = True
    elif process_name in SELF_PROCESS_NAMES:
        is_self = True
    elif any(kw in title.lower() for kw in SELF_TITLE_KEYWORDS):
        is_self = True

    # Window Rect
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    window_rect = {
        "left": rect.left,
        "top": rect.top,
        "width": max(0, rect.right - rect.left),
        "height": max(0, rect.bottom - rect.top)
    }

    scene = classify_scene(process_name, title)

    return {
        "hwnd": hwnd,
        "title": title,
        "process": process_name,
        "scene": scene,
        "rect": window_rect,
        "is_self": is_self
    }

def _get_mac_window_info() -> Dict[str, Any]:
    """macOS implementation via native AppKit/Quartz (zero osascript subprocesses, IME-safe)."""
    try:
        from AppKit import NSWorkspace
        import Quartz

        front_app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if not front_app:
            return {"hwnd": 0, "title": "", "process": "", "scene": "desktop", "rect": None, "is_self": False}

        proc_name = str(front_app.localizedName() or "").strip()
        pid = int(front_app.processIdentifier() or 0)
        title = ""
        rect = None

        try:
            win_list = Quartz.CGWindowListCopyWindowInfo(
                Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                Quartz.kCGNullWindowID,
            )
            for w in win_list or []:
                if int(w.get("kCGWindowOwnerPID", -1)) == pid and int(w.get("kCGWindowLayer", 0)) == 0:
                    w_name = str(w.get("kCGWindowName", "") or "").strip()
                    bounds = w.get("kCGWindowBounds") or {}
                    bw = int(bounds.get("Width", 0))
                    bh = int(bounds.get("Height", 0))
                    if bw >= 100 and bh >= 60:
                        title = w_name or proc_name
                        rect = {
                            "left": int(bounds.get("X", 0)),
                            "top": int(bounds.get("Y", 0)),
                            "width": bw,
                            "height": bh,
                        }
                        break
        except Exception:
            pass

        if not title:
            title = proc_name

        is_self = False
        if pid == CURRENT_PID:
            is_self = True
        elif proc_name.lower() in [s.lower() for s in SELF_PROCESS_NAMES]:
            is_self = True
        elif any(kw in title.lower() for kw in SELF_TITLE_KEYWORDS):
            is_self = True

        scene = classify_scene(proc_name, title)
        return {
            "hwnd": pid,
            "title": title,
            "process": proc_name,
            "scene": scene,
            "rect": rect,
            "is_self": is_self,
        }
    except Exception:
        return {"hwnd": 0, "title": "", "process": "", "scene": "desktop", "rect": None, "is_self": False}

def _get_linux_window_info() -> Dict[str, Any]:
    """Linux fallback implementation."""
    return {"hwnd": 0, "title": "", "process": "", "scene": "desktop", "rect": None, "is_self": False}

def classify_scene(process_name: str, title: str) -> str:
    p_lower = process_name.lower()
    t_lower = title.lower()

    # 1. Video & Live Stream Check (Priority high so web video gets recognized)
    if p_lower in VIDEO_PROCESS_NAMES:
        return "video"
    for kw in VIDEO_TITLE_KEYWORDS:
        if kw in t_lower:
            return "video"
    if VIDEO_TITLE_RE.search(t_lower):
        return "video"

    # 2. Game Check
    for kw in GAME_PROCESS_KEYWORDS:
        if kw in p_lower:
            return "game"
    if any(k in t_lower for k in ["steam", "game", "游戏", "原神", "崩坏", "星穹铁道", "黑神话", "艾尔登法环"]):
        return "game"

    # 3. Dev / Work Check
    for kw in DEV_PROCESS_KEYWORDS:
        if kw in p_lower:
            return "work"
    if any(k in t_lower for k in ["visual studio", "vscode", "pycharm", "intellij", "terminal", "powershell", "cmd.exe", "iterm", "cursor"]):
        return "work"

    # 4. Fallback to General
    return "general"
