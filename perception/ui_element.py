"""The control under a point of the screen, from Windows UI Automation (plain ctypes)."""
import sys
import threading
from typing import Tuple

_NOTHING = {"name": "", "secret": False, "value": None}

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16), ("d", ctypes.c_ubyte * 8)]

        def __init__(self, text: str):
            super().__init__()
            ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(self))

    def _method(obj, index: int, *types):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])

    def _release(obj):
        if obj:
            table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(obj)

    _EDIT = 50004                                   # UIA_EditControlTypeId
    _VALUE_PATTERN = 10002

    def _value(element):
        """What is written in a text box, None if it does not say."""
        kind, pattern, text = ctypes.c_int(), ctypes.c_void_p(), ctypes.c_void_p()
        _method(element, 21, ctypes.POINTER(ctypes.c_int))(element, ctypes.byref(kind))           # get_CurrentControlType
        if kind.value != _EDIT:
            return None
        iid = _GUID("{A94CD8B1-0844-4CD6-9D2D-640537AB39E9}")
        try:
            _method(element, 14, ctypes.c_int, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))(    # GetCurrentPatternAs
                element, _VALUE_PATTERN, ctypes.byref(iid), ctypes.byref(pattern))
            if not pattern:
                return None
            _method(pattern, 4, ctypes.POINTER(ctypes.c_void_p))(pattern, ctypes.byref(text))     # get_CurrentValue
            return ctypes.wstring_at(text) if text else ""
        finally:
            if text:
                ctypes.windll.oleaut32.SysFreeString(text)
            _release(pattern)

    def _read(x: int, y: int) -> dict:
        ole32 = ctypes.windll.ole32
        started = ole32.CoInitializeEx(None, 0) >= 0
        uia, element, name = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        try:
            clsid, iid = _GUID("{FF48DBA4-60EF-4201-AA87-54103EEF594E}"), _GUID("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(uia))
            _method(uia, 7, wintypes.POINT, ctypes.POINTER(ctypes.c_void_p))(uia, wintypes.POINT(x, y), ctypes.byref(element))
            if not element:
                return dict(_NOTHING)
            _method(element, 23, ctypes.POINTER(ctypes.c_void_p))(element, ctypes.byref(name))    # get_CurrentName
            text = ctypes.wstring_at(name) if name else ""
            secret = wintypes.BOOL()
            _method(element, 35, ctypes.POINTER(wintypes.BOOL))(element, ctypes.byref(secret))    # get_CurrentIsPassword
            return {"name": text, "secret": bool(secret), "value": None if secret else _value(element)}
        finally:
            if name:
                ctypes.windll.oleaut32.SysFreeString(name)
            _release(element)
            _release(uia)
            if started:
                ole32.CoUninitialize()


def control_at(x: int, y: int, timeout: float = 1.0) -> dict:
    """{"name", "secret": a password box, "value": the text in a text box or None} at a physical screen point.
    A browser may only begin to tell after it was asked for the first time."""
    if sys.platform != "win32":
        return dict(_NOTHING)
    got = []

    def run():
        try:
            got.append(_read(int(x), int(y)))
        except Exception:
            pass                                    # a program that does not answer has no name

    t = threading.Thread(target=run, daemon=True)   # a hung program must not hang the pet
    t.start()
    t.join(timeout)
    return got[0] if got else dict(_NOTHING)


def element_at(x: int, y: int, timeout: float = 1.0) -> Tuple[str, bool]:
    """(name, is a password box); ("", False) if that cannot be told."""
    c = control_at(x, y, timeout)
    return c["name"], c["secret"]
