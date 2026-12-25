"""When the user speaks during watch-along: a small voice detector for the microphone (nothing is stored).

The film comes out of the speakers and into the microphone as well, and so does her own voice. The detector knows
how loud both are at the moment (`reference`), learns how much of it this microphone picks up, and only takes what is
clearly louder and sounds like a voice. Only then does sound of the microphone leave the computer.
"""

import collections
import threading
import time
from typing import Callable, Deque, List, Optional

RATE = 16000
BLOCK = 512                         # 32 ms
BLOCK_SECONDS = BLOCK / RATE
BEFORE = 25                         # blocks kept from before the voice was noticed (0.8 s)
END_SILENCE = 0.9                   # seconds; shorter would cut sentences at a pause for breath
MAX_TALK = 30.0
MAX_KEY_TALK = 60.0


def level(pcm: bytes) -> float:
    """RMS of 16-bit sound (0 - 32767)."""
    import numpy as np
    x = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype="<i2").astype(np.float32)
    return float(np.sqrt(np.mean(x * x))) if x.size else 0.0


class Louder:
    """Brings a soft voice up to a normal level, block by block (never quieter, at most eight times)."""
    WANTED, MOST = 3000.0, 8.0

    def __init__(self) -> None:
        self._peak = 0.0

    def __call__(self, pcm: bytes) -> bytes:
        import numpy as np
        self._peak = max(self._peak * 0.995, level(pcm), 1.0)
        gain = min(self.MOST, self.WANTED / self._peak)
        if gain <= 1.05:
            return pcm
        return np.clip(np.frombuffer(pcm, dtype="<i2").astype(np.float32) * gain, -32768, 32767).astype("<i2").tobytes()


class TalkDetector:
    """`feed` one block at a time: "start", "talk", "end" or "" (nobody speaks)."""

    def __init__(self) -> None:
        self.talking = False
        self._noise = 100.0
        self._ratios: Deque[float] = collections.deque(maxlen=200)      # microphone / speakers, about 6 s of sound
        self._played: Deque[float] = collections.deque([0.0], maxlen=10)
        self._score = 0.0
        self._quiet = self._length = 0.0
        self._last = None
        self._talk_ratios: List[float] = []

    def reset(self) -> None:
        self.talking, self._score, self._last = False, 0.0, None

    def _echo(self) -> float:
        """How much of the speakers this microphone hears; careful until there is something to learn from."""
        if len(self._ratios) < 15:
            return 0.5
        ordered = sorted(self._ratios)
        return ordered[int(len(ordered) * 0.8)]

    def _voiced(self, x) -> bool:
        """Whether there is a pitch between 70 and 400 Hz in it, as in a voice and not in typing or a fan."""
        import numpy as np
        both = x if self._last is None else np.concatenate((self._last, x))
        both = both - both.mean()
        spectrum = np.fft.rfft(both, 2 * both.size)
        auto = np.fft.irfft(spectrum * np.conj(spectrum))[:both.size]
        if auto[0] <= 0:
            return False
        lags = np.arange(40, 229)
        return float(np.max(auto[lags] / auto[0] * both.size / (both.size - lags))) > 0.5

    def feed(self, pcm: bytes, reference: float = 0.0) -> str:
        import numpy as np
        x = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
        x = x - x.mean()
        loud = float(np.sqrt(np.mean(x * x)))
        self._played.append(reference)
        played = max(self._played)                  # sound needs a moment from the speakers to the microphone
        limit = max(self._noise * 3 + 60, 2.2 * self._echo() * played)
        voiced = loud > limit * 0.6 and self._voiced(x)
        self._last = x
        ratio = loud / played if played > 200 else None

        if self.talking:
            self._length += BLOCK_SECONDS
            if ratio is not None:
                self._talk_ratios.append(ratio)
            self._quiet = 0.0 if loud > limit * 0.7 else self._quiet + BLOCK_SECONDS
            if self._length >= MAX_TALK:            # nobody talks that long: the speakers were turned up
                self._ratios.extend(self._talk_ratios)
                self._noise = max(self._noise, min(1500.0, loud))
                self.talking, self._score = False, 0.0
                return "end"
            if self._quiet >= END_SILENCE:
                self.talking, self._score = False, 0.0
                return "end"
            return "talk"

        if loud > limit and voiced:
            self._score += 1.0
        elif loud > limit:                          # a fan, typing, a consonant
            self._score = max(0.0, self._score - 0.1)
            if ratio is None:
                self._noise = min(1500.0, self._noise * 1.01)
        else:
            self._score = max(0.0, self._score - 0.5)
            if ratio is not None:
                self._ratios.append(ratio)
            if loud < self._noise:                  # (also while a film plays, or a soft voice would never count)
                self._noise = max(20.0, self._noise + 0.2 * (loud - self._noise))
            elif ratio is None:
                self._noise = min(1500.0, self._noise * 1.003 + 0.1)
        if self._score >= 6:                        # about 0.2 s of voice
            self.talking, self._quiet, self._length, self._talk_ratios = True, 0.0, 0.0, []
            return "start"
        return ""


class Ears:
    """The microphone. `auto`: listens all the time (on this computer) and passes on only what the user says.
    Otherwise it is opened by `key_down` and closed by `key_up`. The callbacks come from the sound thread."""

    def __init__(self, on_start: Callable[[], None], on_audio: Callable[[bytes], None], on_end: Callable[[], None],
                 reference: Callable[[], float] = lambda: 0.0, auto: bool = True):
        self._on_start, self._on_audio, self._on_end = on_start, on_audio, on_end
        self._reference, self.auto = reference, auto
        self._detector = TalkDetector()
        self._before: Deque[bytes] = collections.deque(maxlen=BEFORE)
        self._stream = None
        self._lock = threading.Lock()
        self._key = False
        self._key_since = 0.0
        self.allowed = True             # False while a private window is in front: then only the key counts

    @property
    def talking(self) -> bool:
        return self._key or self._detector.talking

    @property
    def key_held(self) -> bool:
        return self._key

    def alive(self) -> bool:
        """False when the microphone was open and has gone away."""
        return self._stream is None or bool(self._stream.active)

    def start(self) -> bool:
        """False when the microphone does not open."""
        return self._open() if self.auto else True

    def stop(self) -> None:
        self._key = False
        self._close()
        self._detector.reset()

    def key_down(self) -> bool:
        if not self._open():
            return False
        with self._lock:
            already, self._key, self._key_since = self.talking, True, time.monotonic()
        if not already:
            self._on_start()
        return True

    def key_up(self) -> None:
        with self._lock:
            if not self._key:
                return
            self._key = False
            self._detector.reset()
        self._on_end()
        if not self.auto:
            self._close()

    def _open(self) -> bool:
        if self._stream is not None:
            return True
        try:
            import sounddevice as sd
            self._stream = sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16", callback=self._callback)
            self._stream.start()
            return True
        except Exception as e:
            print(f"[LiveEars] the microphone does not open: {type(e).__name__}: {e}", flush=True)
            self._close()
            return False

    def _close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.abort()
                stream.close()
            except Exception:
                pass

    def _callback(self, data, _frames, _time, _status) -> None:
        self.feed(bytes(data))

    def feed(self, pcm: bytes) -> None:
        with self._lock:
            key = self._key
        if key:
            self._on_audio(pcm)
            if time.monotonic() - self._key_since > MAX_KEY_TALK:       # the key was forgotten
                with self._lock:
                    self._key = False
                self._on_end()
            return
        if not self.auto:
            return
        if not self.allowed:
            was = self._detector.talking
            self._detector.reset()
            self._before.clear()
            if was:
                self._on_end()
            return
        what = self._detector.feed(pcm, self._reference())
        if what == "start":
            self._on_start()
            for old in self._before:
                self._on_audio(old)
            self._before.clear()
        if what:
            self._on_audio(pcm)
            if what == "end":
                self._on_end()
        else:
            self._before.append(pcm)
