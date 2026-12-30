import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import numpy as np
    from perception import music_beat as mb
except ImportError:
    np = None
RATE = 16000


def song(bpm, seconds, noise=300.0, seed=1):
    """Kick on every beat, hi-hat between, a chord that changes with the bar."""
    rng, n = np.random.default_rng(seed), int(seconds * RATE)
    t, out, step = np.arange(n) / RATE, np.zeros(n), 60.0 / bpm
    for i in range(int(seconds / step)):
        for at, wave, loud in ((i * step, lambda u: np.sin(2 * np.pi * 60 * u) * np.exp(-u * 18), 9000),
                               ((i + .5) * step, lambda u: rng.normal(size=len(u)) * np.exp(-u * 60), 1500)):
            a = int(at * RATE)
            u = np.arange(min(n - a, RATE // 4)) / RATE
            out[a:a + len(u)] += loud * wave(u)
    for k, f in enumerate((220, 262, 330)):
        out += 900 * np.sin(2 * np.pi * f * (1 + 0.12 * (np.floor(t / step / 4) % 2)) * t)
    return out + rng.normal(size=n) * noise


def talk(seconds, seed):
    """Syllables of uneven length and strength, with pauses."""
    rng, n = np.random.default_rng(seed), int(seconds * RATE)
    out, a = np.zeros(n), 0
    while a < n:
        size = int(rng.uniform(0.08, 0.35) * RATE)
        u = np.arange(min(size, n - a)) / RATE
        f = rng.uniform(110, 240)
        out[a:a + len(u)] = rng.uniform(1500, 7000) * np.sin(np.pi * u / (size / RATE)) * sum(np.sin(2 * np.pi * f * k * u) / k for k in range(1, 8))
        a += size + int((rng.uniform(0.4, 1.4) if rng.random() < 0.15 else rng.uniform(0.0, 0.12)) * RATE)
    return out + rng.normal(size=n) * 60


def play(b, x, start=0.0):
    """Feeds it as SystemAudio does; [(time, beat)] after each 40 ms."""
    pcm, out = np.clip(x, -32000, 32000).astype(np.int16).tobytes(), []
    for i in range(0, len(pcm) - 1279, 1280):
        now = start + (i + 1280) / 2 / RATE
        b.feed(pcm[i:i + 1280], now)
        out.append((now, b.beat))
    return out


@unittest.skipIf(np is None, "needs numpy")
class Finding(unittest.TestCase):
    def test_the_beat_of_songs(self):
        for bpm in (76, 90, 104, 120, 128, 140, 160):
            seen = play(mb.Beats(), song(bpm, 16))
            first = next((t for t, b in seen if b), 99)
            self.assertLess(first, 9, bpm)
            step = 60.0 / bpm
            for t, b in [s for s in seen if s[0] > 11][::25]:
                self.assertIsNotNone(b, bpm)
                times = b.period / step
                self.assertLess(min(abs(times - k) for k in (0.5, 1, 2)), 0.04, (bpm, b))
                if abs(times - 1) < 0.04:
                    off = ((b.at / step) + 0.5) % 1.0 - 0.5
                    self.assertLess(min(abs(off), 0.5 - abs(off)) * step, 0.07, (bpm, t))      # on the kick (or the hi-hat)

    def test_talk_noise_and_silence_have_none(self):
        rng = np.random.default_rng(3)
        for name, x in [(f"talk {s}", talk(40, s)) for s in range(6)] + [("noise", rng.normal(size=RATE * 20) * 3000), ("silence", np.zeros(RATE * 20))]:
            seen = play(mb.Beats(), x)
            self.assertLess(sum(b is not None for _, b in seen) / len(seen), 0.08, name)

    def test_it_ends_with_the_music(self):
        b = mb.Beats()
        self.assertTrue(play(b, song(120, 12))[-1][1])
        self.assertIsNone(play(b, np.zeros(RATE * 8), 12.0)[-1][1])

    def test_left_and_right_take_turns(self):
        seen = [(t, b) for t, b in play(mb.Beats(), song(120, 25)) if b and t > 9]
        counts = [b.count(t) for t, b in seen]
        self.assertLessEqual(max(b - a for a, b in zip(counts, counts[1:])), 1)
        self.assertGreaterEqual(min(b - a for a, b in zip(counts, counts[1:])), -1)       # (just before a beat it may waver)
        self.assertAlmostEqual(counts[-1] - counts[0], (seen[-1][0] - seen[0][0]) / 0.5, delta=1.5)

    def test_busier_drums_are_no_other_tempo(self):
        """The same song with more and fewer drums: she must not go twice or half as fast all of a sudden."""
        for bpm in (72, 96, 110, 124, 160):
            step, parts = 60.0 / bpm, []
            for i, k in enumerate((1, 2, 1, 0.5, 1)):            # drums on each beat, twice, each, each other, each
                secs = 12 * step
                t = np.arange(int(secs * RATE)) / RATE
                x = np.random.default_rng(i).normal(size=len(t)) * 300 + 900 * np.sin(2 * np.pi * 220 * t)
                for n in range(int(12 * k)):
                    a = int(n * step / k * RATE)
                    u = np.arange(min(len(t) - a, RATE // 4)) / RATE
                    x[a:a + len(u)] += (9000 if n % max(1, int(k)) == 0 else 6500) * np.sin(2 * np.pi * 60 * u) * np.exp(-u * 18)
                parts.append(x)
            seen = [b.period for _, b in play(mb.Beats(), np.concatenate(parts)) if b]
            self.assertGreater(len(seen), 400, bpm)
            self.assertLess(max(seen) / min(seen), 1.15, bpm)

    def test_another_song_is_followed(self):
        for a, b in ((90, 120), (120, 100), (128, 96)):
            seen = play(mb.Beats(), np.concatenate((song(a, 12), song(b, 14, seed=2))))
            for t, beat in seen[-75:]:
                self.assertLess(min(abs(beat.period * b / 60 - k) for k in (0.5, 1, 2)), 0.05, (a, b))

    def test_phase(self):
        b = mb.Beat(10.0, 0.5)
        self.assertAlmostEqual(b.phase(10.25), 0.5)
        self.assertAlmostEqual(b.phase(9.875), 0.75)
        self.assertEqual((b.count(10.1), b.count(11.1)), (0, 2))


if __name__ == "__main__":
    unittest.main()
