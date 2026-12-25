"""Her face driven by the user's: a phone app tracks the face and sends numbers (never a picture) over the home network.

Works with VTube Studio on iPhone ("3rd Party PC Clients") and MeowFace on Android, which speak the same protocol:
we ask on UDP port 21412 every second, the phone answers with head angles and blend shapes up to 60 times a second.
No Qt in here; the drawing side is HagemiRig.face."""
from __future__ import annotations

import ipaddress
import json
import math
import re
import socket
import threading
import time
from dataclasses import dataclass, field

PORT = 21412
ASK_EVERY = 1.0
LOST_AFTER = 0.6            # s without a face until she goes back to her own
CALIBRATE = 24              # frames


@dataclass
class Face:
    """What she shows, as seen on the screen (left = left on the screen)."""
    yaw: float = 0.0        # -1..1, + = to the right
    pitch: float = 0.0      # -1..1, + = up
    roll: float = 0.0       # degrees, + = clockwise
    gaze: tuple = (0.0, 0.0)
    eyes: tuple = (1.0, 1.0)            # openness, left and right
    mouth: float = 0.0
    viseme: str = "a"                   # shape of the open mouth
    wide: float = 0.0                   # -1 (lips pushed forward) .. 1 (drawn wide)
    aside: float = 0.0                  # -1..1, the mouth pulled to the right of the screen
    brows: tuple = (("up", 0.0), ("up", 0.0))   # left and right on the screen: "up", "worry" or "angry", and how much
    look: dict = field(default_factory=dict)    # like an entry of EXPRESSIONS: closed mouth, iris, eye,
                                                # cheeks: False or (left, right) on the screen
    mood: str | None = None             # for the ears: None, "happy", "angry", "worry"


def mobile_data(text: str) -> bool:
    """192.0.0.x: what an iPhone shows for itself on mobile data (RFC 7335). Nothing reaches it from the Wi-Fi."""
    return text.strip().startswith("192.0.0.")


def valid_address(text: str) -> str:
    """The phone's address if it is one inside the home network, else ''."""
    try:
        a = ipaddress.IPv4Address(text.strip())
    except ValueError:
        return ""
    if mobile_data(str(a)):
        return ""
    return str(a) if (a.is_private and not a.is_unspecified and not a.is_multicast and int(a) != 0xFFFFFFFF) else ""


def _key(name: str) -> str:
    """EyeBlinkLeft, eyeBlinkLeft and eyeBlink_L are the same, and become the user's own right side: VTube Studio
    names the sides as they are in its mirrored picture (seen with an iPhone: closing the right eye raises
    EyeBlinkLeft). The turns of the head are not mirrored."""
    name = re.sub(r"_l$", "left", re.sub(r"_r$", "right", name.lower()))
    return name[:-4] + "right" if name.endswith("left") else name[:-5] + "left" if name.endswith("right") else name


def parse(data: bytes):
    """(face found, (x, y, z) of the head, {shape: 0..1}), or None for anything else."""
    try:
        d = json.loads(data.decode("utf-8"))
        rot = d.get("Rotation") or {}
        head = tuple(float(rot.get(k, 0.0)) for k in "xyz")
        shapes = {_key(str(e["k"])): float(e["v"]) for e in d.get("BlendShapes") or []}
        if not all(map(math.isfinite, (*head, *shapes.values()))):
            return None
        return bool(d.get("FaceFound", False)), head, {k: max(0.0, min(1.0, v)) for k, v in shapes.items()}
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


def _clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def _ramp(v, lo, hi):
    return _clamp((v - lo) / (hi - lo))


class _Steady:
    """A choice that changes only once the new one has lasted a moment (no flicker between two drawings)."""

    def __init__(self, value, hold):
        self.value, self.hold, self._new, self._since = value, hold, value, 0.0

    def __call__(self, value, now):
        if value != self._new:
            self._new, self._since = value, now
        if value != self.value and now - self._since >= self.hold:
            self.value = value
        return self.value


# At rest these are not 0 for everybody; how much of it is taken off at most
_REST = {"eyeblinkleft": 0.35, "eyeblinkright": 0.35, "mouthsmileleft": 0.3, "mouthsmileright": 0.3, "mouthfrownleft": 0.3,
         "mouthfrownright": 0.3, "browinnerup": 0.3, "browouterupleft": 0.3, "browouterupright": 0.3, "browdownleft": 0.35,
         "browdownright": 0.35, "jawopen": 0.15, "mouthpucker": 0.4, "mouthfunnel": 0.2, "cheekpuff": 0.25,
         "mouthstretchleft": 0.3, "mouthstretchright": 0.3, "mouthlowerdownleft": 0.3, "mouthlowerdownright": 0.3,
         "mouthupperupleft": 0.3, "mouthupperupright": 0.3}


class Mapper:
    """Numbers of the phone -> Face, relative to the user's face at rest."""

    def __init__(self, mirror: bool = True):
        self.mirror = mirror
        self.recenter()
        self._mouth, self._viseme = _Steady(None, 0.12), _Steady("a", 0.07)
        self._brow, self._happy = _Steady(None, 0.12), _Steady(False, 0.1)
        self._push, self._cheeks = 0, _Steady((True, True), 0.1)

    def recenter(self):
        """The way the user looks now is straight ahead and at rest."""
        self._samples = []
        self._head, self._rest = (0.0, 0.0, 0.0), {}

    @property
    def calibrated(self) -> bool:
        return len(self._samples) >= CALIBRATE

    def __call__(self, head, shapes, now) -> Face:
        if not self.calibrated:
            self._samples.append((head, shapes))
            mid = len(self._samples) // 2       # median: one blink does not count
            self._head = tuple(sorted(s[0][i] for s in self._samples)[mid] for i in range(3))
            self._rest = {k: min(cap, sorted(s[1].get(k, 0.0) for s in self._samples)[mid]) for k, cap in _REST.items()}

        def v(name):
            rest = self._rest.get(name, 0.0)
            return _clamp((shapes.get(name, 0.0) - rest) / (1.0 - rest))

        def both(name):
            return (v(name + "left") + v(name + "right")) / 2.0
        f = Face()
        # Turning to one's right raises x, looking up lowers y, leaning to the left shoulder raises z
        x, y, z = (a - b for a, b in zip(head, self._head))
        x, z = ((a + 180.0) % 360.0 - 180.0 for a in (x, z))
        side = 1.0 if self.mirror else -1.0
        f.yaw, f.pitch, f.roll = _clamp(side * x / 28.0, -1, 1), _clamp(-y / 20.0, -1, 1), _clamp(-side * 0.8 * z, -16, 16)

        right = (v("eyelookoutright") + v("eyelookinleft") - v("eyelookoutleft") - v("eyelookinright")) / 2.0
        up = both("eyelookup") - both("eyelookdown")
        f.gaze = (_clamp(side * right * 1.7 + 0.35 * f.yaw, -1, 1), _clamp(up * 1.5 + 0.25 * f.pitch, -1, 1))

        # Looking down lowers the lids a little by itself; winking pulls the other eye along
        down = 0.3 * both("eyelookdown")
        shut = [v("eyeblinkleft") - down, v("eyeblinkright") - down]
        if abs(shut[0] - shut[1]) > 0.25:
            shut[shut.index(min(shut))] -= 0.3
        eyes = tuple(1.0 - _ramp(s, 0.15, 0.7) for s in shut)
        f.eyes = eyes if self.mirror else eyes[::-1]

        smile, frown, pucker, funnel = both("mouthsmile"), both("mouthfrown"), v("mouthpucker"), v("mouthfunnel")
        jaw = v("jawopen")
        wide = max(smile, both("mouthstretch") - 0.75 * jaw)    # the jaw going down stretches the lips by itself: no smile
        # A mouth far open is round unless it laughs; the lips are then hardly pushed forward any more
        rounded = funnel + 0.3 * jaw - 0.6 * smile
        lips = 0.2 * (both("mouthlowerdown") + both("mouthupperup"))       # the teeth show with the jaw hardly down
        f.mouth = _ramp(jaw + lips - 0.8 * v("mouthclose"), 0.04, 0.95) ** 0.7       # talking is 0.2 to 0.45, wide open 1
        f.wide = _ramp(wide, 0.08, 0.7) - max(_ramp(max(pucker, funnel), 0.1, 0.6), 0.4 * _ramp(rounded, 0.2, 0.32))
        f.aside = _clamp(side * (v("mouthright") - v("mouthleft")) * 1.5, -1, 1)
        if pucker > 0.55 or funnel > 0.5:
            f.mouth = max(f.mouth, 0.3)
        f.viseme = self._viseme("o" if rounded > 0.28 or (pucker > 0.35 and f.mouth > 0.45) else "u" if pucker > 0.35
                                else "smile_open" if smile > 0.4 and f.mouth > 0.3 else "i" if wide > 0.3 and f.mouth <= 0.4
                                else "e" if wide > 0.3 else "a", now)
        puffed = v("cheekpuff") > 0.4
        closed = self._mouth("puffed" if puffed else "pout" if frown > 0.3 else "smirk" if smile > 0.4 else None, now)
        if closed == "puffed":
            f.mouth = 0.0
        # The phone has one number for both cheeks, but one full cheek pushes the mouth to the other side
        push = v("mouthright") - v("mouthleft") if puffed else 0.0
        if abs(push) < 0.04 or push * self._push < 0:
            self._push = 0
        if abs(push) > 0.09:
            self._push = 1 if push > 0 else -1
        full = (self._push >= 0, self._push <= 0)       # the user's left and right
        if closed != "puffed":
            self._cheeks.value = full
        self._cheeks.hold = 0.35 if all(full) else 0.1  # letting go, the mouth is back before the cheek is empty
        full = self._cheeks(full, now)
        inner, outer, low = v("browinnerup"), both("browouterup"), both("browdown")
        brow = self._brow("worry" if inner > 0.3 and (frown > 0.2 or outer < 0.15) else "up" if max(inner, outer) > 0.4
                          else "angry" if low > 0.4 else None, now)
        # Each brow by itself; only the inner ends are raised together, as when worried
        if brow == "worry":
            f.brows = (("worry", _ramp(inner, 0.15, 0.6)),) * 2
        else:
            by = [_ramp(v("browouterup" + s) + 0.3 * inner, 0.12, 0.65) - _ramp(v("browdown" + s), 0.12, 0.6) for s in ("left", "right")]
            f.brows = tuple(("up" if b >= 0 else "angry", abs(b)) for b in (by if self.mirror else by[::-1]))
        happy = self._happy(smile > 0.4 and max(eyes) < 0.35, now)
        f.mood = "happy" if happy else brow if brow in ("worry", "angry") else None
        f.look = {"eye": "happy" if happy else None, "mouth": closed, "brow": None, "cheeks": closed == "puffed" and (full if self.mirror else full[::-1])}
        if both("eyewide") > 0.45 and f.mouth > 0.4:
            f.look["iris"] = "small"
        return f


class FaceTracker:
    """Asks the phone for its numbers and keeps the newest face. `status`: waiting (no answer), no_face, face."""

    def __init__(self, address: str, mirror: bool = True, port: int = PORT):
        self.address, self.port = address, port
        self.map = Mapper(mirror)
        self._now = time.monotonic
        self._face, self._face_at, self._heard_at = None, -1e9, -1e9
        self._started = self._now()
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind(("", 0))
        self._sock.settimeout(0.25)
        self._thread = threading.Thread(target=self._run, name="face-track", daemon=True)
        self._thread.start()

    def _run(self):
        ask = json.dumps({"messageType": "iOSTrackingDataRequest", "time": 3.0, "sentBy": "Ha-Gemi",
                          "ports": [self._sock.getsockname()[1]]}).encode("utf-8")
        asked = -1e9
        try:
            while not self._stop.is_set():
                now = self._now()
                if now - asked >= ASK_EVERY:
                    asked = now
                    try:
                        self._sock.sendto(ask, (self.address, self.port))
                    except OSError:
                        pass                    # no network just now
                try:
                    data, sender = self._sock.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:                 # Windows: the phone's port is closed
                    self._stop.wait(0.2)
                    continue
                if sender[0] != self.address:
                    continue
                self._take(data)
        finally:
            self._sock.close()

    def _take(self, data: bytes):
        got = parse(data)
        if got is None:
            return
        now = self._heard_at = self._now()
        found, head, shapes = got
        if found and shapes:
            self._face, self._face_at = self.map(head, shapes, now), now

    def current(self) -> Face | None:
        return self._face if self._now() - self._face_at < LOST_AFTER else None

    @property
    def status(self) -> str:
        now = self._now()
        return "waiting" if now - self._heard_at > 2.5 else "face" if now - self._face_at < LOST_AFTER else "no_face"

    def silent_for(self) -> float:
        return self._now() - max(self._started, self._heard_at)

    def stop(self):
        self._stop.set()
        self._thread.join(1.0)
