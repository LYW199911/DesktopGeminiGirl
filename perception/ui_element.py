"""The name of the control under a point of the screen, from Windows UI Automation (plain ctypes)."""
import sys
import threading
from typing import Tuple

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

    def _read(x: int, y: int) -> Tuple[str, bool]:
        ole32 = ctypes.windll.ole32
        started = ole32.CoInitializeEx(None, 0) >= 0
        uia, element, name = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        try:
            clsid, iid = _GUID("{FF48DBA4-60EF-4201-AA87-54103EEF594E}"), _GUID("{30CBE57D-D9D0-452A-AB13-7AC5AC4825EE}")
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(uia))
            _method(uia, 7, wintypes.POINT, ctypes.POINTER(ctypes.c_void_p))(uia, wintypes.POINT(x, y), ctypes.byref(element))
            if not element:
                return "", False
            _method(element, 23, ctypes.POINTER(ctypes.c_void_p))(element, ctypes.byref(name))    # get_CurrentName
            text = ctypes.wstring_at(name) if name else ""
            secret = wintypes.BOOL()
            _method(element, 35, ctypes.POINTER(wintypes.BOOL))(element, ctypes.byref(secret))    # get_CurrentIsPassword
            return text, bool(secret)
        finally:
            if name:
                ctypes.windll.oleaut32.SysFreeString(name)
            _release(element)
            _release(uia)
            if started:
                ole32.CoUninitialize()


def element_at(x: int, y: int, timeout: float = 1.0) -> Tuple[str, bool]:
    """(name, is a password box) of what is at a physical screen point; ("", False) if that cannot be told."""
    if sys.platform != "win32":
        return "", False
    got = []

    def run():
        try:
            got.append(_read(int(x), int(y)))
        except Exception:
            pass                                    # a program that does not answer has no name

    t = threading.Thread(target=run, daemon=True)   # a hung program must not hang the pet
    t.start()
    t.join(timeout)
    return got[0] if got else ("", False)
