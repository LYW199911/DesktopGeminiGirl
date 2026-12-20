"""Start 哈Gemi together with Antigravity (Windows).

A tiny process waits for Antigravity to open, starts the pet and exits. While the pet runs there is
no watcher, so the exe is not locked when an update replaces it; on quitting, the pet hands back to a
new watcher. Started at login from the Run key. No Qt in here, to stay small.
"""

import ctypes
import os
import subprocess
import sys
import time

from app_paths import BASE_DIR

FLAG = "--watch-antigravity"
AFTER_QUIT = "--after-quit"           # she was just closed: leave her closed until Antigravity is opened anew
PROCESS_NAMES = ("antigravity.exe", "antigravity ide.exe")
PET_MUTEX = "HaGemi_SingleInstance_Mutex_9911"
WATCH_MUTEX = "HaGemi_AntigravityWatch_Mutex_9911"
POLL_SECONDS = 2.0

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "GeminiDesktopPet_HaGemi_WithAntigravity"

_IS_WIN = sys.platform == "win32"
_NO_WINDOW = 0x08000000
_DETACHED = 0x00000008

if _IS_WIN:
    import winreg
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _k32.CreateToolhelp32Snapshot.argtypes = (wintypes.DWORD, wintypes.DWORD)
    _k32.OpenMutexW.restype = wintypes.HANDLE
    _k32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    _k32.CreateMutexW.restype = wintypes.HANDLE
    _k32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)

    class _ProcessEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]

    _k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = (wintypes.HANDLE, ctypes.POINTER(_ProcessEntry))


def antigravity_running() -> bool:
    snap = _k32.CreateToolhelp32Snapshot(0x2, 0)            # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        return False
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = _k32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() in PROCESS_NAMES:
                return True
            more = _k32.Process32NextW(snap, ctypes.byref(entry))
        return False
    finally:
        _k32.CloseHandle(snap)


def pet_running() -> bool:
    handle = _k32.OpenMutexW(0x00100000, False, PET_MUTEX)  # SYNCHRONIZE
    if handle:
        _k32.CloseHandle(handle)
    return bool(handle)


def _pet_command() -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")   # no console window
    return [exe if os.path.exists(exe) else sys.executable, os.path.join(BASE_DIR, "main.py")]


def registered_command() -> str:
    """The command in the Run key, empty when the option is off."""
    if not _IS_WIN:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            return str(winreg.QueryValueEx(key, RUN_NAME)[0] or "")
    except OSError:
        return ""


def set_enabled(enable: bool) -> bool:
    if not _IS_WIN:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(_pet_command() + [FLAG]))
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError as e:
        print(f"[AntigravityWatch] Failed to change the Run key: {e}", flush=True)
        return False


def _spawn(command) -> bool:
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")   # a fresh app, not a child of this one
    try:
        subprocess.Popen(command, cwd=BASE_DIR, env=env, close_fds=True, creationflags=_NO_WINDOW | _DETACHED,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as e:
        print(f"[AntigravityWatch] Failed to start {command}: {e}", flush=True)
        return False


def hand_over():
    """The pet is quitting: wait for Antigravity again, if the option is on."""
    command = registered_command()
    if command:
        _spawn(f"{command} {AFTER_QUIT}")


def run() -> int:
    """The watcher process."""
    if not _IS_WIN:
        return 0
    mutex = _k32.CreateMutexW(None, False, WATCH_MUTEX)
    if ctypes.get_last_error() == 183:                       # ERROR_ALREADY_EXISTS
        return 0
    try:
        armed = AFTER_QUIT not in sys.argv
        while registered_command():
            if pet_running():                                # started some other way; she hands back on quitting
                return 0
            if not antigravity_running():
                armed = True
            elif armed:
                _spawn(_pet_command())
                return 0
            time.sleep(POLL_SECONDS)
        return 0
    finally:
        if mutex:
            _k32.CloseHandle(mutex)
