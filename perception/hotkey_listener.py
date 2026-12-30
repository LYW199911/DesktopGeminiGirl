import sys
from typing import Callable, Optional, Dict, Tuple, List

from perception.system_hotkey import SystemHotkey

if sys.platform != "darwin":
    from pynput import keyboard
else:
    keyboard = None


_SPECIAL_KEYS = {
    "ctrl", "control", "alt", "shift", "cmd", "meta", "win", "super",
    "f1", "f2", "f3", "f4", "f5", "f6", "f7", "f8", "f9", "f10", "f11", "f12",
    "space", "enter", "return", "tab", "esc", "escape", "backspace", "delete",
    "insert", "home", "end", "pageup", "pagedown", "up", "down", "left", "right",
}

# macOS Carbon/HIToolbox virtual key codes (avoids calling TSMGetInputSourceProperty off main thread)
_MACOS_KEYCODES: Dict[str, int] = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25,
    "7": 26, "-": 27, "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33,
    "i": 34, "p": 35, "return": 36, "enter": 36, "l": 37, "j": 38, "'": 39,
    "k": 40, ";": 41, "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47,
    "tab": 48, "space": 49, "`": 50, "backspace": 51, "delete": 51, "esc": 53, "escape": 53,
    "f5": 96, "f6": 97, "f7": 98, "f3": 99, "f8": 100, "f9": 101, "f11": 103,
    "f10": 109, "f12": 111, "home": 115, "pageup": 116, "f4": 118, "end": 119,
    "f2": 120, "pagedown": 121, "f1": 122, "left": 123, "right": 124, "down": 125, "up": 126,
}


def normalize_hotkey_to_pynput(hotkey_str: str, fallback: str = "<ctrl>+<f1>") -> str:
    """Converts human-readable shortcuts like 'Ctrl+F1' or 'Alt+V' to pynput format."""
    raw = (hotkey_str or "").strip()
    if not raw:
        return fallback
    if "<" in raw and ">" in raw:
        return raw.lower()
    parts = [p.strip().lower() for p in raw.split("+") if p.strip()]
    if not parts:
        return fallback
    mapped = []
    for p in parts:
        if p in ("control", "ctrl"):
            mapped.append("<ctrl>")
        elif p in ("meta", "win", "super"):
            mapped.append("<cmd>")
        elif p in _SPECIAL_KEYS:
            mapped.append(f"<{p}>")
        else:
            mapped.append(p)
    return "+".join(mapped)


def _parse_hotkey_for_macos(hotkey_str: str) -> Optional[Tuple[int, int]]:
    """Parses normalized hotkey like '<cmd>+<f9>' into (modifier_mask, keycode) for AppKit.NSEvent."""
    import AppKit

    mod_map = {
        "ctrl": AppKit.NSEventModifierFlagControl,
        "control": AppKit.NSEventModifierFlagControl,
        "cmd": AppKit.NSEventModifierFlagCommand,
        "meta": AppKit.NSEventModifierFlagCommand,
        "win": AppKit.NSEventModifierFlagCommand,
        "super": AppKit.NSEventModifierFlagCommand,
        "alt": AppKit.NSEventModifierFlagOption,
        "option": AppKit.NSEventModifierFlagOption,
        "shift": AppKit.NSEventModifierFlagShift,
    }
    mod_mask = 0
    keycode = None
    for part in hotkey_str.lower().split("+"):
        token = part.strip().strip("<>")
        if not token:
            continue
        if token in mod_map:
            mod_mask |= mod_map[token]
        elif token in _MACOS_KEYCODES:
            keycode = _MACOS_KEYCODES[token]
    if keycode is None:
        return None
    return (mod_mask, keycode)


class GlobalHotkeyManager:
    def __init__(
        self,
        on_trigger_critique: Callable[[], None],
        on_toggle_mute: Optional[Callable[[], None]] = None,
        on_switch_outfit: Optional[Callable[[], None]] = None,
        on_toggle_voice_input: Optional[Callable[[], None]] = None,
        voice_hotkey: str = "Ctrl+F1",
        on_ask_picture: Optional[Callable[[], None]] = None,
        picture_hotkey: str = "",
        on_refused: Optional[Callable[[str], None]] = None,
    ):
        """picture_hotkey: "" for none. on_refused: it is taken, by another program or a shortcut of ours."""
        self.on_trigger_critique = on_trigger_critique
        self.on_toggle_mute = on_toggle_mute
        self.on_switch_outfit = on_switch_outfit
        self.on_toggle_voice_input = on_toggle_voice_input
        self.voice_hotkey = voice_hotkey or "Ctrl+F1"
        self._listener = None
        self._macos_monitors: List[object] = []
        self.on_ask_picture, self.picture_hotkey = on_ask_picture, picture_hotkey
        self.on_refused = on_refused or (lambda key: None)
        self._picture_key = SystemHotkey(self._handle_picture)

    def _start_macos_native(self, hotkeys: Dict[str, Callable[[], None]]) -> bool:
        """
        Native macOS global hotkey listener using AppKit.NSEvent monitors on the main RunLoop.
        Avoids pynput's background thread calling TSMGetInputSourceProperty, which crashes
        with SIGILL (dispatch_assert_queue_fail) on macOS 15+ and conflicts with IME.
        """
        try:
            import AppKit

            relevant_mods = (
                AppKit.NSEventModifierFlagControl
                | AppKit.NSEventModifierFlagCommand
                | AppKit.NSEventModifierFlagOption
                | AppKit.NSEventModifierFlagShift
            )
            bindings: Dict[Tuple[int, int], Callable[[], None]] = {}
            for hk_str, cb in hotkeys.items():
                parsed = _parse_hotkey_for_macos(hk_str)
                if parsed is not None:
                    bindings[parsed] = cb

            def _handle_event(event):
                try:
                    kc = int(event.keyCode())
                    mods = int(event.modifierFlags()) & relevant_mods
                    cb = bindings.get((mods, kc))
                    if cb:
                        cb()
                except Exception:
                    pass

            def _handle_local_event(event):
                _handle_event(event)
                return event

            global_mon = AppKit.NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                AppKit.NSEventMaskKeyDown, _handle_event
            )
            local_mon = AppKit.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
                AppKit.NSEventMaskKeyDown, _handle_local_event
            )
            if global_mon is not None:
                self._macos_monitors.append(global_mon)
            if local_mon is not None:
                self._macos_monitors.append(local_mon)
            return True
        except Exception as e:
            print(f"[Hotkey] Warning: Could not start native macOS hotkey monitor: {e}")
            return False

    def start(self):
        self.stop()
        hotkeys = {
            '<ctrl>+<f9>': self._handle_critique
        }
        if sys.platform == 'darwin':
            hotkeys['<cmd>+<f9>'] = self._handle_critique

        if self.on_toggle_mute:
            hotkeys['<ctrl>+<f10>'] = self._handle_mute
            if sys.platform == 'darwin':
                hotkeys['<cmd>+<f10>'] = self._handle_mute

        if self.on_switch_outfit:
            hotkeys['<ctrl>+<f11>'] = self._handle_switch_outfit
            if sys.platform == 'darwin':
                hotkeys['<cmd>+<f11>'] = self._handle_switch_outfit

        voice_hk = normalize_hotkey_to_pynput(self.voice_hotkey)
        if self.on_toggle_voice_input:
            hotkeys[voice_hk] = self._handle_voice_input
            if sys.platform == 'darwin' and '<ctrl>' in voice_hk:
                hotkeys[voice_hk.replace('<ctrl>', '<cmd>')] = self._handle_voice_input

        self._start_picture_key(hotkeys)

        if sys.platform == 'darwin':
            if self._start_macos_native(hotkeys):
                print(f"[Hotkey] Registered native macOS NSEvent monitor: {voice_hk} (Voice Input), <ctrl>/<cmd>+<f9> (Critique), <f10> (Mute), <f11> (Switch Outfit)")
            else:
                print("[Hotkey] Note: On macOS, global hotkeys require Accessibility permissions in System Settings -> Privacy & Security -> Accessibility.")
            return

        try:
            self._listener = keyboard.GlobalHotKeys(hotkeys)
            self._listener.daemon = True
            self._listener.start()
            print(f"[Hotkey] Registered {voice_hk} (Voice Input), <ctrl>+<f9> (Critique), <ctrl>+<f10> (Mute), <ctrl>+<f11> (Switch Outfit)")
        except Exception as e:
            print(f"[Hotkey] Warning: Could not start global hotkey listener: {e}")

    def _start_picture_key(self, others: Dict[str, Callable[[], None]]):
        key = self.picture_hotkey
        if not key or not self.on_ask_picture:
            return
        mine = normalize_hotkey_to_pynput(key)
        if set(mine.split("+")) in [set(k.split("+")) for k in others]:
            self.on_refused(key)
        elif sys.platform == "win32":
            if not self._picture_key.start(key):
                self.on_refused(key)
        else:
            others[mine] = self._handle_picture

    def update_picture_hotkey(self, new_hotkey: str):
        if new_hotkey != self.picture_hotkey:
            self.picture_hotkey = new_hotkey
            self.start()

    def update_voice_hotkey(self, new_hotkey: str):
        new_val = (new_hotkey or "Ctrl+F1").strip()
        if normalize_hotkey_to_pynput(new_val) != normalize_hotkey_to_pynput(self.voice_hotkey):
            self.voice_hotkey = new_val
            self.start()
        else:
            self.voice_hotkey = new_val

    def stop(self):
        self._picture_key.stop()
        if self._macos_monitors:
            try:
                import AppKit
                for mon in self._macos_monitors:
                    AppKit.NSEvent.removeMonitor_(mon)
            except Exception:
                pass
            self._macos_monitors = []
        if self._listener:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None

    def _handle_picture(self):
        self.on_ask_picture()

    def _handle_critique(self):
        print("[Hotkey] Critique hotkey pressed -> Instant Critique triggered!")
        if self.on_trigger_critique:
            self.on_trigger_critique()

    def _handle_mute(self):
        print("[Hotkey] Mute hotkey pressed -> Toggle Mute triggered!")
        if self.on_toggle_mute:
            self.on_toggle_mute()

    def _handle_switch_outfit(self):
        print("[Hotkey] Switch outfit hotkey pressed -> Switch Outfit triggered!")
        if self.on_switch_outfit:
            self.on_switch_outfit()

    def _handle_voice_input(self):
        print("[Hotkey] Voice input hotkey pressed -> Toggle Voice Input")
        if self.on_toggle_voice_input:
            self.on_toggle_voice_input()
