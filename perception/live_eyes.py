"""What she may see (and hear) while watching along: the front window, unless something private is in view.

The rules for "private" are those of the activity log (`is_private`, `shows_keys`, the user's own block list).
They are asked before a picture is taken, right after it, and once more before it leaves: a browser may paint
the next page a moment before its title says so. The sound of the computer waits in the same way.
"""

import collections
import io
import sys
import threading
import time
from typing import Any, Callable, Deque, Dict, List, NamedTuple, Optional, Tuple

from brain.activity_log import is_private, shows_keys
from perception import window_tracker

HOLD_SECONDS = 0.5              # a picture waits this long for the last look at the window
SOUND_HOLD_SECONDS = 1.0        # and so does the sound
CHECK_SECONDS = 0.2
MAX_EDGE = 1024                 # pixels; the model sees no more detail than this anyway
SAME_PICTURE = 2.5              # mean difference of a tiny grey copy below which nothing has changed
RESEND_SECONDS = 25             # an unchanged picture is sent again after this time

CLEAR, PRIVATE, OWN, NOTHING, UNKNOWN = "clear", "private", "own", "nothing", "unknown"


class View(NamedTuple):
    state: str      # CLEAR: may be shown; PRIVATE; OWN: a window of hers is open; NOTHING to see; UNKNOWN: an error
    hwnd: int = 0
    title: str = ""
    rect: Optional[Dict[str, int]] = None


def _bad(info: Dict[str, Any], blocklist: List[str]) -> bool:
    process, title = info.get("process", ""), info.get("title", "")
    return shows_keys(process, title) or is_private(process, title, blocklist)


def _overlap(a: Dict[str, int], b: Dict[str, int]) -> bool:
    return (a["left"] < b["left"] + b["width"] and b["left"] < a["left"] + a["width"]
            and a["top"] < b["top"] + b["height"] and b["top"] < a["top"] + a["height"])


def windows_above(hwnd: int, rect: Dict[str, int]) -> List[Dict[str, Any]]:
    """The visible windows that cover a part of this one, i.e. that a picture of it would show, too."""
    if window_tracker.IS_WIN:
        import ctypes
        from ctypes import wintypes
        user32 = window_tracker.user32
        user32.GetTopWindow.restype = user32.GetWindow.restype = wintypes.HWND
        found, h = [], user32.GetTopWindow(None)
        for _ in range(400):
            if not h or (h ^ hwnd) & 0xFFFFFFFF == 0:       # one side may come back as a signed number
                return found
            if user32.IsWindowVisible(wintypes.HWND(h)) and not user32.IsIconic(wintypes.HWND(h)):
                r = wintypes.RECT()
                user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r))
                box = {"left": r.left, "top": r.top, "width": r.right - r.left, "height": r.bottom - r.top}
                if box["width"] > 1 and box["height"] > 1 and _overlap(box, rect):
                    cloaked = wintypes.DWORD()      # on another virtual desktop
                    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), 14, ctypes.byref(cloaked), 4)
                    if not cloaked.value:
                        found.append(window_tracker.window_info(h))
            h = user32.GetWindow(wintypes.HWND(h), 2)
        return found
    if window_tracker.IS_MAC:
        import Quartz
        found = []
        for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly
                                                   | Quartz.kCGWindowListExcludeDesktopElements, Quartz.kCGNullWindowID) or ():
            layer, pid = int(w.get("kCGWindowLayer", 0)), int(w.get("kCGWindowOwnerPID", -1))
            if layer == 0 and pid == hwnd:          # here the "handle" of a window is its process
                break
            b = w.get("kCGWindowBounds") or {}
            box = {"left": int(b.get("X", 0)), "top": int(b.get("Y", 0)), "width": int(b.get("Width", 0)), "height": int(b.get("Height", 0))}
            if _overlap(box, rect):
                found.append({"process": str(w.get("kCGWindowOwnerName", "") or ""), "title": str(w.get("kCGWindowName", "") or "")})
        return found
    return []


def _inner_rect(hwnd: int, rect: Dict[str, int]) -> Dict[str, int]:
    """Without the invisible border that Windows counts as part of a window: other windows shine through it."""
    if not window_tracker.IS_WIN:
        return rect
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        return rect
    if r.right - r.left < 50 or r.bottom - r.top < 50:
        return rect
    return {"left": r.left, "top": r.top, "width": r.right - r.left, "height": r.bottom - r.top}


class Guard:
    """Looks at the windows and says whether a picture may be taken now. Any doubt counts as no."""

    def __init__(self, blocklist: Callable[[], List[str]], own_window_open: Callable[[], bool] = lambda: False):
        self._blocklist, self._own_window_open = blocklist, own_window_open

    def look(self) -> View:
        try:
            blocked = list(self._blocklist() or ())
            front = window_tracker.get_foreground_window_info()
            if _bad(front, blocked):
                return View(PRIVATE)
            if self._own_window_open():             # the settings show the keys, the chat window shows words
                return View(OWN)
            info = window_tracker.front_window_info() if front.get("is_self") else front
            if _bad(info, blocked):
                return View(PRIVATE)
            hwnd, rect = int(info.get("hwnd") or 0), info.get("rect")
            if info.get("is_self") or not hwnd or not rect or rect["width"] < 200 or rect["height"] < 150:
                return View(NOTHING)
            rect = _inner_rect(hwnd, rect)
            if any(_bad(w, blocked) for w in windows_above(hwnd, rect)):
                return View(PRIVATE)
            return View(CLEAR, hwnd, str(info.get("title") or ""), rect)
        except Exception as e:
            print(f"[LiveEyes] cannot tell what is in front: {type(e).__name__}: {e}", flush=True)
            return View(UNKNOWN)


def grab(rect: Dict[str, int]):
    """This part of the desktop as a PIL image, or None."""
    import mss
    from PIL import Image
    from perception import private_view
    with mss.mss() as sct:
        all_screens = sct.monitors[0]
        left, top = max(all_screens["left"], rect["left"]), max(all_screens["top"], rect["top"])
        right = min(all_screens["left"] + all_screens["width"], rect["left"] + rect["width"])
        bottom = min(all_screens["top"] + all_screens["height"], rect["top"] + rect["height"])
        if right - left < 80 or bottom - top < 80:
            return None
        box = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        before = private_view.own_windows()
        shot = sct.grab(box)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        for windows in (before, private_view.own_windows()):
            private_view.hide(image, box, windows)
        return image


def to_jpeg(image, quality: int = 72) -> bytes:
    from PIL import Image
    scale = MAX_EDGE / max(image.size)
    if scale < 1:
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.BILINEAR)
    out = io.BytesIO()
    image.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def _tiny(image) -> bytes:
    from PIL import Image
    return image.convert("L").resize((32, 18), Image.Resampling.BOX).tobytes()


class Eyes:
    """A thread that watches the front window and hands out pictures and sound that may leave the computer.

    `on_frame(jpeg, title)`, `on_sound(pcm)`, `on_state(state)`; all from this thread.
    """

    def __init__(self, guard: Guard, on_frame: Callable[[bytes, str], None], on_state: Callable[[str], None],
                 on_sound: Callable[[bytes], None] = lambda pcm: None, every: float = 5.0,
                 grab_picture: Callable[[Dict[str, int]], Any] = grab, clock: Callable[[], float] = time.monotonic):
        self._guard, self._on_frame, self._on_state, self._on_sound = guard, on_frame, on_state, on_sound
        self._every, self._grab, self._clock = max(1.0, float(every)), grab_picture, clock
        self._stop, self._now = threading.Event(), threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._sound: Deque[Tuple[float, bytes]] = collections.deque()
        self.state = ""
        self._waiting: Optional[Tuple[float, int, str, bytes, bytes]] = None    # taken at, window, title, jpeg, tiny
        self._next_at = 0.0
        self._last_tiny, self._last_sent, self._last_hwnd = b"", -1e9, 0
        self._unsafe = True             # something private was in view at the last look

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="live-eyes", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._now.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(1.5)

    def look_now(self) -> None:
        """A picture as soon as possible, even when nothing has changed."""
        self._last_sent, self._next_at = -1e9, 0.0
        self._now.set()

    def hear(self, pcm: bytes) -> None:
        """Sound of the computer; it is passed on a second later if nothing private came up until then."""
        with self._lock:
            self._sound.append((self._clock(), pcm))

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.step()
            except Exception as e:              # she must not go blind for good, nor pass on what was not checked
                print(f"[LiveEyes] {type(e).__name__}: {e}", flush=True)
                self._waiting, self._unsafe = None, True
            self._now.wait(CHECK_SECONDS)
            self._now.clear()

    def _look(self) -> View:
        view = self._guard.look()
        unsafe = view.state in (PRIVATE, UNKNOWN)
        if unsafe or self._unsafe:              # also what came in since the last look, just before it went away
            with self._lock:
                self._sound.clear()
        self._unsafe = unsafe
        if view.state in (PRIVATE, OWN, UNKNOWN):
            self._waiting = None                # better no picture than a wrong one
        return view

    def step(self) -> None:
        """One look at the windows, and what follows from it."""
        view = self._look()
        now = self._clock()
        if view.state != self.state:
            self.state = view.state
            self._on_state(view.state)
        self._pass_sound(now)
        self._pass_picture(now)
        if view.state != CLEAR or self._waiting or now < self._next_at:
            return
        try:
            image = self._grab(view.rect)
        except Exception as e:
            print(f"[LiveEyes] no picture: {type(e).__name__}: {e}", flush=True)
            image = None
        self._next_at = now + self._every
        after = self._look()                    # it may have changed while the picture was taken
        if image is None or after.state != CLEAR or after.hwnd != view.hwnd:
            self._next_at = now + min(1.0, self._every)
            return
        tiny = _tiny(image)
        if view.hwnd == self._last_hwnd and now - self._last_sent < RESEND_SECONDS and len(tiny) == len(self._last_tiny):
            if sum(abs(a - b) for a, b in zip(tiny, self._last_tiny)) / len(tiny) < SAME_PICTURE:
                return
        self._waiting = (self._clock(), view.hwnd, view.title, to_jpeg(image), tiny)

    def _pass_picture(self, now: float) -> None:
        if not self._waiting:
            return
        taken, hwnd, title, jpeg, tiny = self._waiting
        if now - taken < HOLD_SECONDS:
            return
        self._waiting = None
        self._last_tiny, self._last_sent, self._last_hwnd = tiny, now, hwnd
        self._on_frame(jpeg, title)

    def _pass_sound(self, now: float) -> None:
        ready = []
        with self._lock:
            while self._sound and now - self._sound[0][0] >= SOUND_HOLD_SECONDS:
                ready.append(self._sound.popleft()[1])
        for pcm in ready:
            self._on_sound(pcm)
