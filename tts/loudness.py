"""How loud a voice clip is from moment to moment, for her mouth, and MP3 clips without the silence around the words.

An MP3 is not decoded: the header of each frame says by how much its numbers are multiplied (the global gain, in steps
of 1.5 dB) and how large they may be (the tables they are written with), and together these follow the loudness."""
import math
import wave

QUIET = 26.0            # dB below the usual loudness of her words at which her mouth is closed
FULL = 4.0              # dB above it at which it is wide open
SILENT = 36.0           # dB below it: nothing to hear
NOTHING = -200.0        # dB of a frame without any sound
ROOM = 0.06             # s of silence kept before the first word and after the last

_KBPS = {True: (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
         False: (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}
_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
_LARGEST = (1, 1, 2, 2, 1, 3, 3, 5, 5, 5, 7, 7, 7, 15, 1, 15,             # the largest number in each table
            17, 19, 23, 31, 79, 79, 79, 79, 31, 47, 79, 79, 79, 79, 79, 79)       # (hardly ever used to the full above that)


class Clip:
    """The loudness of a clip in dB, one value for every `step` seconds."""

    def __init__(self, step: float, db: list):
        self.step, self.db = step, db
        loudest = max(db)
        heard = sorted(d for d in db if d > max(loudest - 40.0, NOTHING))
        self.usual = heard[int(0.6 * (len(heard) - 1))] if heard else 0.0
        loud = [i for i, d in enumerate(db) if d > max(self.usual - SILENT, NOTHING)]
        self.first, self.last = (loud[0], loud[-1]) if loud else (0, -1)

    @property
    def end(self) -> float:
        """Seconds until the last word is said."""
        return (self.last + 1) * self.step

    def level(self, seconds: float) -> float:
        """How far the mouth is open at this moment, 0 to 1."""
        i = int(seconds / self.step)
        if seconds < 0 or i >= len(self.db):
            return 0.0
        return max(0.0, min(1.0, (self.db[i] - self.usual + QUIET) / (QUIET + FULL)))


def of(path: str):
    """The loudness of a 16-bit WAV or an MP3 file, None if it cannot be read."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        clip = _wav(path) if data[:4] == b"RIFF" else _mp3(data)[0]
        return clip if clip and clip.last >= 0 else None
    except Exception:                           # her mouth is not worth losing a line for
        return None


def _wav(path: str, step: float = 0.02):
    import numpy as np
    with wave.open(path, "rb") as w:
        rate, channels = w.getframerate(), w.getnchannels()
        if w.getsampwidth() != 2:
            return None
        sound = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    n = int(rate * step) * channels
    if len(sound) < n:
        return None
    power = (sound[:len(sound) // n * n].reshape(-1, n) ** 2).mean(1)
    return Clip(n / channels / rate, [float(d) if d > 0 else NOTHING for d in 10 * np.log10(power + 1e-9)])


def _mp3(data: bytes):
    """(Clip, where each frame begins and ends), or (None, []) unless it is one layer III frame after the other."""
    at, spans, db, step = 0, [], [], 0.0
    if data[:3] == b"ID3":
        at = 10 + (data[6] << 21 | data[7] << 14 | data[8] << 7 | data[9])
    while at + 4 <= len(data) and data[at:at + 3] != b"TAG":
        version, layer = data[at + 1] >> 3 & 3, data[at + 1] >> 1 & 3
        kbps, rate = data[at + 2] >> 4, data[at + 2] >> 2 & 3
        if data[at] != 255 or data[at + 1] < 224 or version == 1 or layer != 1 or not 0 < kbps < 15 or rate == 3:
            return None, []
        new, rate = version == 3, _RATES[version][rate]                 # MPEG 1 has two parts in a frame, MPEG 2 one
        channels = 1 if data[at + 3] >> 6 == 3 else 2
        size = (144 if new else 72) * 1000 * _KBPS[new][kbps] // rate + (data[at + 2] >> 1 & 1)
        if at + size > len(data):
            break                                                       # cut off in the middle
        step = (1152 if new else 576) / rate
        side = at + (4 if data[at + 1] & 1 else 6)
        bits = int.from_bytes(data[side:side + 32], "big")

        def read(first, n):
            return bits >> 256 - first - n & (1 << n) - 1

        pos = (9 + (5 if channels == 1 else 3) + 4 * channels) if new else 8 + channels
        parts = []
        for _ in range(channels * (2 if new else 1)):
            if read(pos, 12):                                           # no data: silence, whatever the gain says
                tables = pos + (34 if new else 39)                      # after a bit that says what kind of block it is
                tables = [tables + 3, tables + 8] if read(tables - 1, 1) else [tables, tables + 5, tables + 10]
                largest = max(_LARGEST[read(t, 5)] for t in tables)
                parts.append(1.505 * read(pos + 21, 8) + 20.0 * math.log10(largest))
            pos += 59 if new else 63
        spans.append((at, at + size))
        db.append(max(parts) if parts else NOTHING)
        at += size
    return (Clip(step, db), spans) if db else (None, [])


def trim(path: str) -> None:
    """Takes the silence before the first word and after the last out of an MP3 file, in whole frames: the rest is
    the same sound. A file that cannot be read stays as it is."""
    try:
        with open(path, "rb") as f:
            data = f.read()
        if data[:4] == b"RIFF":
            return
        clip, spans = _mp3(data)
        if not clip or clip.last < 0:
            return
        room = round(ROOM / clip.step) + 1
        first, last = max(0, clip.first - room), min(len(spans) - 1, clip.last + room)
        if first or last < len(spans) - 1:
            with open(path, "wb") as f:
                f.write(data[spans[first][0]:spans[last][1]])
    except (OSError, IndexError):
        return
