"""Finds the beat of the music that the computer plays, for her to sway with (Windows: perception/system_audio.py).

Beats finds a steady pulse in how the sound swells: talk has none. The sound itself is thrown away at once.
"""
from __future__ import annotations

import threading
import time
from typing import NamedTuple, Optional

import numpy as np

RATE = 16000
HOP = 320                       # 20 ms
HOPS = RATE // HOP              # a second
WINDOW = 6 * HOPS               # the pulse is looked for in the last 6 s
ENOUGH = 4 * HOPS
FAST, SLOW = int(0.33 * HOPS), int(1.0 * HOPS)      # 180 to 60 beats a minute
SURE, UNSURE = 0.42, 0.28       # how regular it must be to begin, and to go on
KIN = (1 / 3, 1 / 2, 2 / 3, 3 / 4, 4 / 3, 3 / 2, 2.0, 3.0)      # two ways to count the same music
BETTER, LONG = 1.3, 20          # she goes over to the other one if it fits so much better for so many looks (10 s)
GONE, SOON = 0.1, 4             # each look counts for so many if there is hardly anything left of hers: another song
QUIET = 60.0                    # RMS of 16-bit samples: as good as nothing


class Beat(NamedTuple):
    at: float                   # when there was one (or will be), in the clock of Beats.feed
    period: float
    number: int = 0             # of that beat, so that left and right keep taking turns

    def phase(self, now: float) -> float:
        """0 on the beat, towards 1 before the next one."""
        return ((now - self.at) / self.period) % 1.0

    def count(self, now: float) -> int:
        return self.number + int((now - self.at) // self.period)


class Beats:
    def __init__(self):
        self._swell = np.zeros(WINDOW)          # how much louder each hop is than the one before
        self._n = 0
        self._bands = None
        self._left = b""
        self._loud = 0.0
        self._good = 0
        self._other = 0                         # looks in favour of counting twice as fast, half as fast...
        self._window = np.hanning(HOP * 2)
        self._before = np.zeros(HOP)
        f = np.fft.rfftfreq(HOP * 2, 1.0 / RATE)
        edges = (40, 150, 400, 1500, 6000)
        self._masks = [(f >= a) & (f < b) for a, b in zip(edges, edges[1:])]
        self._weights = np.array((1.5, 1.0, 0.6, 0.6))
        self.beat: Optional[Beat] = None

    def feed(self, pcm: bytes, now: float):
        """16-bit mono sound that ends at `now`."""
        data = self._left + pcm
        whole = len(data) // (HOP * 2)
        self._left = data[whole * HOP * 2:]
        for i in range(whole):
            self._hop(np.frombuffer(data, np.int16, HOP, i * HOP * 2).astype(np.float64))
            if self._n % (HOPS // 2) == 0:
                self._find(now - (whole - 1 - i) / HOPS)

    def _hop(self, x: np.ndarray):
        self._n += 1
        self._loud += (float(np.sqrt(np.mean(x * x))) - self._loud) * 0.02
        both, self._before = np.concatenate((self._before, x)), x
        swell = 0.0
        if self._loud > QUIET * 0.2 or x.any():
            power = np.abs(np.fft.rfft(both * self._window)) ** 2
            bands = np.log1p(np.array([power[m].mean() for m in self._masks]) / 1e5)
            if self._bands is not None:
                swell = float((np.maximum(0.0, bands - self._bands) * self._weights).sum())
            self._bands = bands
        else:
            self._bands = None
        self._swell[:-1] = self._swell[1:]
        self._swell[-1] = swell

    def _find(self, now: float):
        if self._n < ENOUGH or self._loud < QUIET:
            self._good, self.beat = 0, None
            return
        x = self._swell[-min(self._n, WINDOW):]
        x = np.convolve(np.minimum(x, x.mean() + 4 * x.std()), (0.25, 0.5, 0.25), "same")
        x = x - x.mean()
        spread = float((x * x).sum())
        if spread < 1e-6:
            self._good, self.beat = 0, None
            return
        n = len(x)
        r = np.correlate(x, x, "full")[n - 1:n + 2 * SLOW + 2] / spread
        r *= n / (n - np.arange(len(r)))
        lags = np.arange(FAST, SLOW + 1)
        # a beat comes again after two of them as well; about 110 a minute is what one nods to
        score = (0.6 * r[lags] + 0.4 * r[np.minimum(2 * lags, len(r) - 1)]) * np.exp(-0.5 * (np.log2(lags / (0.55 * HOPS)) / 0.9) ** 2)
        lag = int(lags[score.argmax()])
        sure = 0.5 * float(r[lag] + r[min(2 * lag, len(r) - 1)])
        if sure < (UNSURE if self.beat else SURE):
            self._good = max(0, self._good - 1) if self.beat else 0
            if not self._good:
                self.beat = None
            return
        lag, times = self._as_before(lag, r)
        self._good = min(6, self._good + 1)
        if self._good < 3:                      # a second and a half of it: no accident
            return
        a, b, c = r[lag - 1], r[lag], r[lag + 1]
        bend = a - 2 * b + c
        period = (lag + (max(-0.5, min(0.5, 0.5 * (a - c) / bend)) if bend < -1e-9 else 0.0)) / times
        # where in the period the swells lie
        back = np.arange(n - 1, -1, -1)
        bins = 32
        place = (back / period) % 1.0 * bins
        low, part, weight = place.astype(int), place % 1.0, x * np.exp(-back / (4.0 * HOPS))
        fold = np.bincount(low, weight * (1 - part), bins) + np.bincount((low + 1) % bins, weight * part, bins)
        fold = fold + 0.6 * (np.roll(fold, 1) + np.roll(fold, -1)) + 0.2 * (np.roll(fold, 2) + np.roll(fold, -2))
        ago = float(fold.argmax()) / bins * period
        at, period = now - (ago + 0.5) / HOPS, period / HOPS
        old, number = self.beat, 0
        if old and abs(old.period - period) < 0.06 * period:       # follow gently, so that she does not jerk
            period = old.period + 0.3 * (period - old.period)
            passed = round((at - old.at) / old.period)
            number, due = old.number + passed, old.at + passed * old.period
            off = (at - due + period / 2) % period - period / 2
            at = due + 0.35 * off
        self.beat = Beat(at, period, number)

    def _as_before(self, lag: int, r: np.ndarray):
        """Drums that get busier or rest make another way to count the same music look best; she keeps to hers.
        (the distance to go by, how many of her beats that is)"""
        was = self.beat.period * HOPS if self.beat else 0.0
        times = next((k for k in KIN if was and abs(lag / was / k - 1.0) < 0.06), None)
        if times is None:
            self._other = 0
            return lag, 1.0
        near = np.arange(max(FAST, round(was) - 1), min(SLOW, round(was) + 1) + 1)
        own = int(near[r[near].argmax()])

        def fits(n):
            return float(0.6 * r[n] + 0.4 * r[min(2 * n, len(r) - 1)])
        gone = fits(own) < GONE and times not in (2.0, 3.0)     # (drums at each second beat only are still hers)
        self._other = max(0, self._other + (SOON if gone else 1 if fits(lag) > BETTER * fits(own) else -1))
        if self._other >= LONG:
            self._other = 0
            return lag, 1.0
        return (own, 1.0) if r[own] > 0.5 * r[lag] else (lag, times)


class MusicEar:
    """Listens while it is switched on. beat: the one of the music just now, in time.perf_counter()."""

    def __init__(self):
        self._sound = None
        self._starting = False
        self._beats = Beats()
        self._failed = False

    @property
    def beat(self) -> Optional[Beat]:
        return self._beats.beat if self._sound is not None else None

    def switch(self, on: bool):
        """Safe to call again and again; starting takes place beside the window program."""
        from .system_audio import SystemAudio, supported
        if not on:
            self._failed = False
            sound, self._sound = self._sound, None
            if sound is not None:
                threading.Thread(target=sound.stop, name="music-stop", daemon=True).start()
            return
        if self._sound is not None and self._sound.error:
            self._sound, self._failed = None, True          # not again until it is switched off and on
        if self._sound is not None or self._failed or not supported():
            return
        beats = self._beats = Beats()
        self._sound = sound = SystemAudio(lambda pcm: beats.feed(pcm, time.perf_counter()))
        threading.Thread(target=sound.start, name="music-start", daemon=True).start()
