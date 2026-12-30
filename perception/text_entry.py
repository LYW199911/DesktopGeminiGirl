"""Writes the user's words into the text box they are at, in QQ, WeChat or any other window. Never sends them.

Where the caret is, is asked of Windows (UI Automation). Characters go to that one window as messages, so nothing lands
elsewhere if the user switches programs meanwhile, and no Enter is ever among them.
"""
import re
import sys
import threading
import time
from typing import List, NamedTuple, Optional, Tuple

from brain.activity_log import is_private, process_stem, shows_keys
from .desktop_actor import EMULATORS, LEVELS

IS_WIN = sys.platform == "win32"

_SEARCH = re.compile(r"搜索|搜一搜|查找|地址|网址|search|address|omnibox|\burl\b|find in", re.I)
_EDITOR = re.compile(r"ck-content|ck-editor|ql-editor|prosemirror|contenteditable|richedit|scintilla|_wwg|^edit$|textarea|text-?box|"
                     r"chat[-_ ]?input|msg[-_ ]?input|message[-_ ]?input", re.I)
_EDIT, _DOCUMENT = 50004, 50030


class Box(NamedTuple):
    kind: int = 0
    name: str = ""
    cls: str = ""
    secret: bool = False
    read_only: bool = False
    value: Optional[str] = None
    rect: Tuple[int, int, int, int] = (0, 0, 0, 0)

    @property
    def takes_text(self) -> bool:
        if self.kind == _EDIT:
            return not self.read_only
        return bool(_EDITOR.search(self.cls)) or self.kind == _DOCUMENT and self.value is not None and not self.read_only

    @property
    def searches(self) -> bool:
        return bool(_SEARCH.search(f"{self.name[:60]} {self.cls}"))


def judge(window: dict, level: str, blocklist=()) -> str:
    """Why she may not write in this window at all, or ""."""
    if level not in LEVELS or level == "observe_only":
        return "设置里是「只看不点」"
    process, title = window.get("process", ""), window.get("title", "")
    if not window.get("hwnd") or window.get("is_self"):
        return "没找到要输入的窗口"
    if is_private(process, title, blocklist) or shows_keys(process, title):
        return "那里是隐私窗口"
    if process_stem(process) in EMULATORS or window.get("scene") == "game":
        return "游戏里本喵不动手"
    return ""


def choose(focus: Optional[Box], others: List[Box], window: Tuple[int, int, int, int], chat: bool, search_box: bool) -> Tuple[str, Optional[int]]:
    """("here" | "move" | "blind" | why not, which of `others` to move to). blind: the program tells nothing at all."""
    if focus and focus.secret:
        return "那是密码框", None
    if focus and focus.takes_text and (search_box or not focus.searches):
        return "here", None
    height = window[3] - window[1]
    fit = [(i, b) for i, b in enumerate(others) if b.takes_text and not b.secret and b.rect[2] > b.rect[0]
           and (b.searches if search_box else not b.searches and b.rect[3] > window[1] + 0.5 * height)]
    if fit and (chat or search_box):                # the message box is the large one at the bottom
        return "move", max(fit, key=lambda x: (x[1].rect[2] - x[1].rect[0]) * (x[1].rect[3] - x[1].rect[1]))[0]
    if focus and focus.takes_text:
        return "光标在搜索框里", None
    if chat and not others and (focus is None or not focus.kind or focus.kind in (50032, 50033)):
        return "blind", None                        # a bare window or pane is all it shows
    return "没看到光标在输入框里", None


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    from .ui_element import _GUID, _method, _release
    _user32 = ctypes.windll.user32
    _P, _V = ctypes.POINTER, ctypes.c_void_p

    class _VARIANT(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("r", ctypes.c_ushort * 3), ("v", ctypes.c_longlong), ("p", ctypes.c_longlong)]

    def _text(element, index: int) -> str:
        s = _V()
        try:
            _method(element, index, _P(_V))(element, ctypes.byref(s))
            return ctypes.wstring_at(s) if s else ""
        except OSError:
            return ""
        finally:
            if s:
                ctypes.windll.oleaut32.SysFreeString(s)

    def _number(element, index: int, kind=ctypes.c_int) -> int:
        n = kind()
        try:
            _method(element, index, _P(kind))(element, ctypes.byref(n))
        except OSError:
            return 0
        return n.value

    def _written(element) -> Optional[str]:
        """What stands in a rich text box, such as that of QQ, which has no plain value."""
        pattern, whole, s, iid = _V(), _V(), _V(), _GUID("{32EBA289-3583-42C9-9C59-3B6D9A1E9B6A}")
        try:
            _method(element, 14, ctypes.c_int, _P(_GUID), _P(_V))(element, 10014, ctypes.byref(iid), ctypes.byref(pattern))
            if not pattern:
                return None
            _method(pattern, 7, _P(_V))(pattern, ctypes.byref(whole))
            if not whole:
                return None
            _method(whole, 12, ctypes.c_int, _P(_V))(whole, 20000, ctypes.byref(s))
            return ctypes.wstring_at(s) if s else ""
        except OSError:
            return None
        finally:
            if s:
                ctypes.windll.oleaut32.SysFreeString(s)
            _release(whole)
            _release(pattern)

    def _box(element) -> Box:
        r, value, read_only = wintypes.RECT(), None, False
        try:
            _method(element, 43, _P(wintypes.RECT))(element, ctypes.byref(r))
        except OSError:
            pass
        secret = bool(_number(element, 35, wintypes.BOOL))
        if not secret:
            pattern, iid = _V(), _GUID("{A94CD8B1-0844-4CD6-9D2D-640537AB39E9}")
            try:
                _method(element, 14, ctypes.c_int, _P(_GUID), _P(_V))(element, 10002, ctypes.byref(iid), ctypes.byref(pattern))
                if pattern:
                    value, read_only = _text(pattern, 4), bool(_number(pattern, 5, wintypes.BOOL))
            except OSError:
                pass
            finally:
                _release(pattern)
        kind, cls = _number(element, 21), _text(element, 30)
        if value is None and not secret and (kind == _EDIT or _EDITOR.search(cls)):
            value = _written(element)
        return Box(kind, _text(element, 23), cls, secret, read_only, value, (r.left, r.top, r.right, r.bottom))

    class _Window:
        """The text boxes of one window, for the thread that made this."""

        def __init__(self, hwnd: int):
            self.hwnd, self.boxes, self._held = hwnd, [], []
            self._started = ctypes.windll.ole32.CoInitializeEx(None, 0) >= 0
            self.uia, self.root = _V(), _V()
            clsid, iid = _GUID("{FF48DBA4-60EF-4201-AA87-54103EEF594E}"), _GUID("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(self.uia))
            _method(self.uia, 6, wintypes.HWND, _P(_V))(self.uia, wintypes.HWND(hwnd), ctypes.byref(self.root))

        def close(self):
            for e in self._held + [self.root, self.uia]:
                _release(e)
            if self._started:
                ctypes.windll.ole32.CoUninitialize()

        def _find(self, prop: int, vt: int, value: int) -> list:
            cond, found, out = _V(), _V(), []
            _method(self.uia, 23, ctypes.c_int, _VARIANT, _P(_V))(self.uia, prop, _VARIANT(vt, v=value), ctypes.byref(cond))
            try:
                _method(self.root, 6, ctypes.c_int, _V, _P(_V))(self.root, 7, cond, ctypes.byref(found))
                for i in range(min(_number(found, 3), 60) if found else 0):
                    e = _V()
                    _method(found, 4, ctypes.c_int, _P(_V))(found, i, ctypes.byref(e))
                    if e:
                        out.append(e)
            finally:
                _release(found)
                _release(cond)
            self._held += out
            return out

        def focus(self) -> Optional[Box]:
            held = self._find(30008, 11, -1)        # HasKeyboardFocus: the innermost comes last
            boxes = [_box(e) for e in held]
            return next((b for b in reversed(boxes) if b.secret or b.takes_text), boxes[-1] if boxes else None)

        def edits(self) -> List[Box]:
            self.boxes = self._find(30003, 3, _EDIT)
            return [_box(e) for e in self.boxes]

        def move_to(self, i: int):
            _method(self.boxes[i], 3)(self.boxes[i])

    class _GUITHREADINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD)] + \
                   [(n, wintypes.HWND) for n in ("active", "focus", "capture", "menu", "move", "caret")] + [("rect", wintypes.RECT)]

    def _takes_keys(hwnd: int) -> int:
        """The window within `hwnd` that gets the keys."""
        info = _GUITHREADINFO()
        info.cbSize = ctypes.sizeof(info)
        thread = _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), None)
        if _user32.GetGUIThreadInfo(thread, ctypes.byref(info)) and info.focus and _user32.IsChild(wintypes.HWND(hwnd), wintypes.HWND(info.focus)):
            return info.focus
        return hwnd


def find_window(programs) -> dict:
    """The topmost window of one of these programs, minimised ones too; {} if none is open."""
    if not IS_WIN:
        return {}
    from .window_tracker import window_info
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def look(hwnd, _):
        if not _user32.IsWindowVisible(wintypes.HWND(hwnd)) or not _user32.GetWindowTextLengthW(wintypes.HWND(hwnd)):
            return True
        w = window_info(hwnd)
        r = w.get("rect") or {}
        if process_stem(w.get("process", "")) in programs and (
                _user32.IsIconic(wintypes.HWND(hwnd)) or r.get("width", 0) > 250 and r.get("height", 0) > 200):
            found.append({**w, "hwnd": hwnd})
            return False
        return True
    _user32.EnumWindows(look, 0)
    return found[0] if found else {}


def _in_front(hwnd: int) -> bool:
    return (_user32.GetForegroundWindow() or 0) == hwnd


def bring(hwnd: int, wait: float = 0.35) -> bool:
    h = wintypes.HWND(hwnd)
    if _user32.IsIconic(h):
        _user32.ShowWindow(h, 9)
        time.sleep(wait)
    if not _in_front(hwnd):
        _user32.SetForegroundWindow(h)
        time.sleep(wait)
    if not _in_front(hwnd):                         # refused to a program in the background: ask as the one in front
        front = _user32.GetForegroundWindow()
        if front and not _user32.IsHungAppWindow(wintypes.HWND(front)):
            theirs = _user32.GetWindowThreadProcessId(wintypes.HWND(front), None)
            ours = ctypes.windll.kernel32.GetCurrentThreadId()
            if _user32.AttachThreadInput(ours, theirs, True):
                try:
                    _user32.SetForegroundWindow(h)
                finally:
                    _user32.AttachThreadInput(ours, theirs, False)
                time.sleep(wait)
    return _in_front(hwnd)


def _squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def _write(hwnd: int, text: str, chat: bool, search_box: bool, stop, pause: float) -> Tuple[str, str]:
    if not bring(hwnd):
        return "no", "没能把那个窗口拿到前面"
    w = _Window(hwnd)
    try:
        for again in (False, True):                 # a page only begins to tell after it was asked once
            focus, others = w.focus(), w.edits()
            r = wintypes.RECT()
            _user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
            how, which = choose(focus, others, (r.left, r.top, r.right, r.bottom), chat, search_box)
            if how in ("here", "move") or focus and focus.secret or again:
                break
            time.sleep(pause)
        if how == "move":
            w.move_to(which)
            time.sleep(pause)
            focus = w.focus()
            if not focus or focus.secret or not focus.takes_text or focus.searches and not search_box:
                return "no", "没能把光标放进输入框"
        elif how not in ("here", "blind"):
            return "no", how
        before = _squeeze(focus.value) if focus and focus.value is not None else None
        if stop() or not _in_front(hwnd):
            return "no", "您让我停下了"
        from .desktop_actor import DesktopActor
        DesktopActor._type(_takes_keys(hwnd), text)
        time.sleep(pause + len(text) / 2000)
        if how == "blind":
            return "unsure", ""
        now = w.focus()
        after = _squeeze(now.value) if now and now.value is not None else None
        if after is None or before is None:
            return "unsure", ""
        return ("typed", "") if after != before and _squeeze(text) in after else ("unsure", "")
    finally:
        w.close()


def write(hwnd: int, text: str, chat: bool = False, search_box: bool = False, stop=lambda: False, pause: float = 0.4,
          timeout: float = 12.0) -> Tuple[str, str]:
    """("typed" | "unsure" | "no", why not). unsure: it was written, but cannot be read back. Not for the GUI thread."""
    if not IS_WIN:
        return "no", "这个系统还不支持"
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)   # Enter would send it
    got = []

    def run():
        try:
            got.append(_write(hwnd, text, chat, search_box, stop, pause))
        except Exception as e:
            got.append(("no", f"那个窗口没有回应（{type(e).__name__}）"))
    t = threading.Thread(target=run, daemon=True)   # a hung program must not hang the pet
    t.start()
    t.join(timeout)
    return got[0] if got else ("unsure", "")
