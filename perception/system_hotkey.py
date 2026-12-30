"""One global shortcut that Windows itself watches for (RegisterHotKey): no hook, it does not reach the program in
front, it works over windows that run as administrator, whoever has it already is noticed, and afterwards a window
of ours may come to the front."""
from __future__ import annotations

import sys
import threading
from typing import Callable, Optional, Tuple

_MODS = {"alt": 1, "ctrl": 2, "control": 2, "shift": 4, "win": 8, "cmd": 8, "meta": 8, "super": 8}
_KEYS = {"space": 0x20, "enter": 0x0D, "return": 0x0D, "tab": 0x09, "backspace": 0x08, "del": 0x2E, "delete": 0x2E, "ins": 0x2D,
         "insert": 0x2D, "home": 0x24, "end": 0x23, "pgup": 0x21, "pageup": 0x21, "pgdown": 0x22, "pagedown": 0x22, "up": 0x26,
         "down": 0x28, "left": 0x25, "right": 0x27, "print": 0x2C, "pause": 0x13,
         "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, "\\": 0xDC, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF}
_ALONE = {0x2C, 0x13, *range(0x70, 0x88)}           # keys that nobody writes with
_NO_REPEAT, _WM_HOTKEY, _WM_QUIT = 0x4000, 0x0312, 0x0012


def parse(keys: str) -> Optional[Tuple[int, int]]:
    """(modifiers, virtual key), or None for what cannot be a shortcut or would take a key away from writing."""
    parts = [p.strip().lower() for p in (keys or "").split("+") if p.strip()]
    if not parts or any(p not in _MODS for p in parts[:-1]):
        return None
    mods, key = 0, parts[-1]
    for p in parts[:-1]:
        mods |= _MODS[p]
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key[0] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        code = 0x6F + int(key[1:])
    else:
        code = _KEYS.get(key, 0)
    return (mods, code) if code and (mods & ~4 or code in _ALONE) else None


class SystemHotkey:
    """pressed() comes from a thread of its own."""

    def __init__(self, pressed: Callable[[], None]):
        self.pressed = pressed
        self._thread, self._id = None, 0

    def start(self, keys: str) -> bool:
        """False: not a usable shortcut, or another program has it."""
        self.stop()
        found = parse(keys)
        if not found or sys.platform != "win32":
            return False
        ready, ok = threading.Event(), []

        def watch():
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            self._id = ctypes.windll.kernel32.GetCurrentThreadId()
            msg = wintypes.MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)       # gives the thread its queue, for stop()
            if user32.RegisterHotKey(None, 1, found[0] | _NO_REPEAT, found[1]):
                ok.append(True)
            ready.set()
            if not ok:
                return
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_HOTKEY:
                    self.pressed()
            user32.UnregisterHotKey(None, 1)
        self._thread = threading.Thread(target=watch, name="hotkey", daemon=True)
        self._thread.start()
        ready.wait(3)
        if not ok:
            self._thread = None
        return bool(ok)

    def stop(self):
        thread, self._thread = self._thread, None
        if thread and thread.is_alive():
            import ctypes
            ctypes.windll.user32.PostThreadMessageW(self._id, _WM_QUIT, 0, 0)
            thread.join(2)
