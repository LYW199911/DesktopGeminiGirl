"""What the computer is playing, as 16 kHz mono sound (WASAPI loopback, Windows only).

Preferred: everything except this program's own sound ("process loopback", Windows 10 2004 and later), so she
never hears herself. Otherwise the whole output of the default device; `excludes_self` tells which one it is.
Nothing is written to disk. Plain ctypes, no further package.
"""

import os
import sys
import threading
import time
from typing import Callable, Optional
from lang import tr

IS_WIN = sys.platform == "win32"
RATE = 16000
CHUNK_MS = 40
CHUNK_BYTES = RATE * CHUNK_MS // 1000 * 2


def supported() -> bool:
    return IS_WIN


if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _HRESULT = ctypes.c_long
    _PTR = ctypes.c_void_p

    class _GUID(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

        def __init__(self, text: str = ""):
            super().__init__()
            if text:
                import uuid
                ctypes.memmove(ctypes.byref(self), uuid.UUID(text).bytes_le, 16)

        def key(self) -> bytes:
            return bytes(self)

    _IUNKNOWN = _GUID("00000000-0000-0000-C000-000000000046")
    _IAGILE = _GUID("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")
    _IHANDLER = _GUID("41D949AB-9862-444A-80F6-C261334DA5EB")
    _IAUDIOCLIENT = _GUID("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2")
    _ICAPTURE = _GUID("C8ADBD64-E71E-48A0-A4DE-185C395CD317")
    _CLSID_ENUMERATOR = _GUID("BCDE0395-E52F-467C-8E3D-C4579291692E")
    _IENUMERATOR = _GUID("A95664D2-9614-4F35-A746-DE8DB63617E6")

    class _WAVEFORMATEX(ctypes.Structure):
        _pack_ = 1
        _layout_ = "ms"
        _fields_ = [("tag", wintypes.WORD), ("channels", wintypes.WORD), ("rate", wintypes.DWORD),
                    ("bytes_per_second", wintypes.DWORD), ("align", wintypes.WORD), ("bits", wintypes.WORD),
                    ("extra", wintypes.WORD)]

    class _ACTIVATION(ctypes.Structure):        # AUDIOCLIENT_ACTIVATION_PARAMS
        _fields_ = [("kind", ctypes.c_int), ("pid", wintypes.DWORD), ("mode", ctypes.c_int)]

    class _BLOB_VARIANT(ctypes.Structure):      # PROPVARIANT that holds a VT_BLOB
        _fields_ = [("vt", wintypes.WORD), ("r1", wintypes.WORD), ("r2", wintypes.WORD), ("r3", wintypes.WORD),
                    ("size", wintypes.ULONG), ("data", _PTR)]

    _FLAGS = 0x00020000 | 0x80000000 | 0x08000000   # loopback, let Windows convert the format, in good quality
    _SILENT = 2                                     # AUDCLNT_BUFFERFLAGS_SILENT

    def _call(this, index: int, types: tuple, *args) -> None:
        """Method number `index` of a COM object; raises OSError on failure."""
        table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(_PTR))).contents
        code = ctypes.WINFUNCTYPE(_HRESULT, _PTR, *types)(table[index])(this, *args)
        if code < 0:
            raise OSError(f"0x{code & 0xFFFFFFFF:08X} (method {index})")

    def _release(this) -> None:
        if this:
            table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(_PTR))).contents
            ctypes.WINFUNCTYPE(wintypes.ULONG, _PTR)(table[2])(this)

    class _Handler:
        """IActivateAudioInterfaceCompletionHandler: Windows calls it when the audio client is there."""

        def __init__(self):
            self.done = threading.Event()
            query = ctypes.WINFUNCTYPE(_HRESULT, _PTR, ctypes.POINTER(_GUID), ctypes.POINTER(_PTR))
            count = ctypes.WINFUNCTYPE(wintypes.ULONG, _PTR)
            finished = ctypes.WINFUNCTYPE(_HRESULT, _PTR, _PTR)
            known = {_IUNKNOWN.key(), _IAGILE.key(), _IHANDLER.key()}

            def query_interface(this, iid, out):
                if iid.contents.key() in known:
                    out[0] = this
                    return 0
                out[0] = None
                return ctypes.c_long(0x80004002).value      # E_NOINTERFACE

            def activate_completed(_this, _operation):
                self.done.set()
                return 0

            # Python owns the object: it lives in _alive, so the reference count does not matter
            self._keep = (query(query_interface), count(lambda _t: 2), count(lambda _t: 1), finished(activate_completed))
            self._table = (_PTR * 4)(*[ctypes.cast(f, _PTR).value for f in self._keep])
            self._object = _PTR(ctypes.addressof(self._table))
            self.pointer = ctypes.addressof(self._object)

    _alive: list = []       # Windows may let go of a handler late

    def _client_without_self():
        """An IAudioClient for all sound except that of this process and its children."""
        activate = ctypes.WinDLL("mmdevapi").ActivateAudioInterfaceAsync
        activate.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(_GUID), _PTR, _PTR, ctypes.POINTER(_PTR)]
        activate.restype = _HRESULT
        params = _ACTIVATION(1, os.getpid(), 1)     # process loopback, exclude the process tree
        variant = _BLOB_VARIANT(vt=65, size=ctypes.sizeof(params), data=ctypes.addressof(params))
        handler, operation = _Handler(), _PTR()
        _alive.append((handler, params, variant))
        del _alive[:-8]
        code = activate("VAD\\Process_Loopback", ctypes.byref(_IAUDIOCLIENT), ctypes.addressof(variant),
                        handler.pointer, ctypes.byref(operation))
        if code < 0:
            raise OSError(f"0x{code & 0xFFFFFFFF:08X} (activate)")
        try:
            if not handler.done.wait(5):
                raise OSError("no answer from the audio service")
            result, client = _HRESULT(), _PTR()
            _call(operation, 3, (ctypes.POINTER(_HRESULT), ctypes.POINTER(_PTR)), ctypes.byref(result), ctypes.byref(client))
            if result.value < 0 or not client:
                raise OSError(f"0x{result.value & 0xFFFFFFFF:08X} (process loopback)")
            return client
        finally:
            _release(operation)

    def _client_of_device():
        """An IAudioClient for the default output device, with everything that it plays."""
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoCreateInstance.argtypes = [ctypes.POINTER(_GUID), _PTR, wintypes.DWORD, ctypes.POINTER(_GUID), ctypes.POINTER(_PTR)]
        ole32.CoCreateInstance.restype = _HRESULT
        enumerator, device, client = _PTR(), _PTR(), _PTR()
        code = ole32.CoCreateInstance(ctypes.byref(_CLSID_ENUMERATOR), None, 23, ctypes.byref(_IENUMERATOR), ctypes.byref(enumerator))
        if code < 0:
            raise OSError(f"0x{code & 0xFFFFFFFF:08X} (enumerator)")
        try:
            _call(enumerator, 4, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(_PTR)), 0, 0, ctypes.byref(device))
            _call(device, 3, (ctypes.POINTER(_GUID), wintypes.DWORD, _PTR, ctypes.POINTER(_PTR)),
                  ctypes.byref(_IAUDIOCLIENT), 23, None, ctypes.byref(client))
            return client
        finally:
            _release(device)
            _release(enumerator)

    def _open(client):
        """Start the client; returns its IAudioCaptureClient."""
        form = _WAVEFORMATEX(1, 1, RATE, RATE * 2, 2, 16, 0)
        _call(client, 3, (ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong, _PTR, _PTR),
              0, _FLAGS, 2_000_000, 0, ctypes.addressof(form), None)        # shared mode, 200 ms
        capture = _PTR()
        _call(client, 14, (ctypes.POINTER(_GUID), ctypes.POINTER(_PTR)), ctypes.byref(_ICAPTURE), ctypes.byref(capture))
        try:
            _call(client, 10, ())
        except OSError:
            _release(capture)
            raise
        return capture

    def _read(capture) -> bytes:
        """Everything that is waiting, b"" when nothing is played."""
        parts = []
        waiting = wintypes.UINT()
        while True:
            _call(capture, 5, (ctypes.POINTER(wintypes.UINT),), ctypes.byref(waiting))
            if not waiting.value:
                return b"".join(parts)
            data, frames, flags = _PTR(), wintypes.UINT(), wintypes.DWORD()
            _call(capture, 3, (ctypes.POINTER(_PTR), ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.DWORD), _PTR, _PTR),
                  ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)
            size = frames.value * 2
            parts.append(b"\0" * size if flags.value & _SILENT or not data else ctypes.string_at(data, size))
            _call(capture, 4, (wintypes.UINT,), frames.value)


class SystemAudio:
    """Calls `on_chunk(pcm)` from its own thread with 40 ms of 16-bit mono sound at a time, silence included."""

    def __init__(self, on_chunk: Callable[[bytes], None], exclude_self: bool = True):
        self._on_chunk, self._exclude = on_chunk, exclude_self
        self._stop = threading.Event()
        self._started = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.excludes_self = False
        self.error = ""

    def start(self, wait: float = 7) -> bool:
        """False (and `error`) when the sound of this computer cannot be heard."""
        if not IS_WIN:
            self.error = tr("只有 Windows 能听到电脑正在播放的声音")
            return False
        self._thread = threading.Thread(target=self._run, name="system-audio", daemon=True)
        self._thread.start()
        self._started.wait(wait)
        if not self._started.is_set():
            self.error = self.error or tr("Windows 的声音服务没有回应")
            self._stop.set()
        return not self.error

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(1.5)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self.error)

    def _run(self) -> None:
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx(None, 0)
        try:
            fails = 0
            while not self._stop.is_set():
                since = time.monotonic()
                try:
                    self._capture()
                except OSError as e:                # the output device was changed or unplugged
                    print(f"[SystemAudio] {e}", flush=True)
                    fails = 1 if time.monotonic() - since > 10 else fails + 1
                    if not self._started.is_set() or fails > 5:
                        self.error = tr("听不到电脑正在播放的声音（Windows 不允许或没有播放设备）")
                        return
                    self._stop.wait(1)
        finally:
            self._started.set()
            ole32.CoUninitialize()

    def _connect(self):
        if self._exclude:
            client = None
            try:
                client = _client_without_self()
                capture = _open(client)
                self.excludes_self = True
                return client, capture
            except OSError as e:
                _release(client)
                print(f"[SystemAudio] process loopback: {e}, using the whole output", flush=True)
        self.excludes_self = False
        client = _client_of_device()
        try:
            return client, _open(client)
        except OSError:
            _release(client)
            raise

    def _capture(self) -> None:
        client, capture = self._connect()
        self._started.set()
        kept, heard = b"", time.monotonic()
        try:
            while not self._stop.wait(0.02):
                got = _read(capture)
                now = time.monotonic()
                if got:
                    kept, heard = kept + got, now
                elif now - heard > 0.12:            # nothing is played: Windows sends nothing at all
                    kept, heard = kept + b"\0" * CHUNK_BYTES, now - 0.12 + CHUNK_MS / 1000
                while len(kept) >= CHUNK_BYTES:
                    self._on_chunk(kept[:CHUNK_BYTES])
                    kept = kept[CHUNK_BYTES:]
        finally:
            try:
                _call(client, 11, ())
            except OSError:
                pass
            _release(capture)
            _release(client)
