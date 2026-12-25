"""Plays her voice of the real-time session while it is still arriving (24 kHz mono, 16 bit)."""

import collections
import threading
import time
from typing import Callable, Deque

RATE = 24000
FIRST = RATE * 2 * 15 // 100        # wait for 0.15 s of sound before the first word, against stutter


class LiveVoice:
    """`feed` from any thread, `flush` when she is interrupted. `level()` is what comes out right now."""

    def __init__(self, volume: Callable[[], float] = lambda: 1.0):
        self._volume = volume
        self._parts: Deque[bytes] = collections.deque()
        self._size = 0
        self._lock = threading.Lock()
        self._stream = None
        self._running = False       # past the first buffering of this answer
        self._complete = False      # no more sound will come for this answer
        self._level, self._level_at = 0.0, 0.0
        self._ends_at = 0.0
        self.error = ""

    def start(self) -> bool:
        if self._stream is not None:
            return True
        try:
            import sounddevice as sd
            self._stream = sd.RawOutputStream(samplerate=RATE, blocksize=RATE // 50, channels=1, dtype="int16", callback=self._callback)
            self._stream.start()
            return True
        except Exception as e:
            print(f"[LiveVoice] no sound output: {type(e).__name__}: {e}", flush=True)
            self.error = "没有可用的播放设备，听不到她说话，只能看气泡"
            self.stop()
            return False

    def alive(self) -> bool:
        """False when the sound device has gone away (without any device there is nothing to lose)."""
        return self._stream is None or bool(self._stream.active)

    def stop(self) -> None:
        self.flush()
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.abort()
                stream.close()
            except Exception:
                pass

    def feed(self, pcm: bytes) -> None:
        with self._lock:
            if self._stream is not None and pcm:
                self._parts.append(pcm)
                self._size += len(pcm)
                self._complete = False

    def finish(self) -> None:
        """All of the answer is here: play it even if it is shorter than the first buffer."""
        self._complete = True

    def flush(self) -> None:
        with self._lock:
            self._parts.clear()
            self._size, self._running = 0, False
        self._level = 0.0

    @property
    def playing(self) -> bool:
        return self._size > 0 or time.monotonic() < self._ends_at

    def remaining(self) -> float:
        """Seconds of sound that are still to be played."""
        return self._size / 2 / RATE

    def level(self) -> float:
        return self._level if time.monotonic() - self._level_at < 0.2 else 0.0

    def take(self, size: int) -> bytes:
        """The next `size` bytes to play, filled up with silence."""
        with self._lock:
            if not self._running and (self._size >= FIRST or self._complete and self._size):
                self._running = True
            if not self._running:
                return b"\0" * size
            out = bytearray()
            while self._parts and len(out) < size:
                part = self._parts.popleft()
                need = size - len(out)
                out += part[:need]
                if len(part) > need:
                    self._parts.appendleft(part[need:])
            self._size -= len(out)
            if not self._size:
                self._running = False
        return bytes(out) + b"\0" * (size - len(out))

    def _callback(self, out, _frames, _time, _status) -> None:
        pcm = self.take(len(out))
        if any(pcm):
            import numpy as np
            x = np.frombuffer(pcm, dtype="<i2").astype(np.float32) * max(0.0, min(2.0, self._volume()))
            pcm = np.clip(x, -32768, 32767).astype("<i2").tobytes()
            self._level, self._level_at = float(np.sqrt(np.mean(x * x))), time.monotonic()
            self._ends_at = self._level_at + 0.15
        else:
            self._level = 0.0
        out[:] = pcm
