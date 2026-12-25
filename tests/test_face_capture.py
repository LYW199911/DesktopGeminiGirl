"""Her face driven by a phone (perception/face_track.py, ui/face_capture.py, HagemiRig.face)."""
import json
import os
import socket
import sys
import threading
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import face_track as ft  # noqa: E402


def packet(head=(0.0, 0.0, 0.0), found=True, **shapes):
    return json.dumps({"Timestamp": 1, "Hotkey": -1, "FaceFound": found, "Rotation": dict(zip("xyz", head)), "NewField": [1],
                       "BlendShapes": [{"k": k, "v": v} for k, v in shapes.items()]}).encode()


def face(head=(0.0, 0.0, 0.0), rest=None, mirror=True, **shapes):
    m = ft.Mapper(mirror)
    rest = rest or ((0.0, 0.0, 0.0), {})
    for i in range(ft.CALIBRATE):
        m(*rest, i * 0.02)
    for i in range(20):
        f = m(head, {k.lower(): v for k, v in shapes.items()}, 1.0 + i * 0.02)
    return f


class Packets(unittest.TestCase):
    def test_both_apps(self):
        for name in ("EyeBlinkLeft", "eyeBlinkLeft", "eyeBlink_L"):
            self.assertEqual(ft.parse(packet(**{name: 0.5})), (True, (0.0, 0.0, 0.0), {"eyeblinkright": 0.5}))      # (it names the sides as in a mirror)
        self.assertEqual(ft.parse(packet(JawOpen=7.0))[2], {"jawopen": 1.0})

    def test_the_right_eye_shuts_on_the_right_of_the_screen(self):
        m = ft.Mapper()
        for i in range(40):                                     # what an iPhone sends when the user winks with the right eye
            _found, head, shapes = ft.parse(packet(EyeBlinkLeft=0.9 if i > 25 else 0.05, EyeLookOutRight=0.8 if i > 25 else 0.0,
                                                   EyeLookInLeft=0.8 if i > 25 else 0.0))
            f = m(head, shapes, i * 0.02)
        self.assertLess(f.eyes[1], 0.05)                        # (left, right on the screen)
        self.assertGreater(f.eyes[0], 0.85)
        self.assertLess(f.gaze[0], -0.5)

    def test_rubbish(self):
        for data in (b"", b"\xff\xfe", b"[]", b"1", b'{"BlendShapes":[{"k":"a"}]}', b'{"Rotation":{"x":NaN}}', b'{"Rotation":[1]}'):
            got = ft.parse(data)
            self.assertTrue(got is None or got[2] == {}, data)

    def test_address(self):
        self.assertEqual(ft.valid_address(" 192.168.1.23 "), "192.168.1.23")
        for bad in ("192.0.0.2", "", "phone", "8.8.8.8", "192.168.1", "255.255.255.255", "0.0.0.0", "224.0.0.1"):
            self.assertEqual(ft.valid_address(bad), "", bad)


class Mapping(unittest.TestCase):
    def test_head_like_a_mirror(self):
        self.assertGreater(face((20, 0, 0)).yaw, 0.5)               # to one's right = right on the screen
        self.assertLess(face((20, 0, 0), mirror=False).yaw, -0.5)
        self.assertGreater(face((0, -15, 0)).pitch, 0.5)
        self.assertLess(face((0, 0, 15)).roll, -8)                  # to the left shoulder
        self.assertAlmostEqual(face((-179, 0, 0), rest=((179, 0, 0), {})).yaw, 2 / 28, places=3)

    def test_wink(self):
        left, right = face(EyeBlinkLeft=0.9, EyeBlinkRight=0.4).eyes
        self.assertLess(left, 0.05)
        self.assertGreater(right, 0.85)
        self.assertGreater(face(EyeBlinkLeft=0.9, mirror=False).eyes[0], 0.85)

    def test_a_face_at_rest_is_at_rest(self):
        rest = {"eyeblinkleft": 0.3, "eyeblinkright": 0.3, "mouthsmileleft": 0.2, "mouthsmileright": 0.2, "browdownleft": 0.3, "browdownright": 0.3}
        f = face((5, 5, 5), rest=((5, 5, 5), rest), **rest)
        self.assertEqual((f.yaw, f.pitch, abs(f.roll), f.eyes, f.mouth, f.mood), (0, 0, 0, (1, 1), 0, None))
        self.assertFalse(any(f.look.values()))

    def test_size_of_the_mouth(self):
        opened = [face(JawOpen=j).mouth for j in (0.1, 0.2, 0.3, 0.4, 0.5)]
        self.assertTrue(all(b - a > 0.07 for a, b in zip(opened, opened[1:])), opened)       # every bit shows
        self.assertLess(opened[-1], 0.8)
        self.assertGreater(face(JawOpen=0.98).mouth, 0.95)
        self.assertGreater(face(JawOpen=0.3, MouthSmileLeft=0.7, MouthSmileRight=0.7).wide, 0.8)
        self.assertLess(face(JawOpen=0.3, MouthPucker=0.6).wide, -0.8)
        rest = {"mouthstretchleft": 0.24, "mouthstretchright": 0.24}
        self.assertEqual(face(rest=((0.0, 0.0, 0.0), rest), JawOpen=0.3, **rest).wide, 0.0)
        self.assertGreater(face(MouthRight=0.5).aside, 0.5)
        self.assertLess(face(MouthRight=0.5, mirror=False).aside, -0.5)

    def test_each_brow_by_itself(self):
        rest = face().brows
        self.assertEqual([k for _shape, k in rest], [0.0, 0.0])
        (a, high), (_b, low) = face(BrowOuterUpLeft=0.6, BrowInnerUp=0.2).brows
        self.assertEqual(a, "up")
        self.assertGreater(high, 0.9)
        self.assertLess(low, 0.1)
        self.assertGreater(face(BrowOuterUpLeft=0.6, mirror=False).brows[1][1], 0.8)
        little, more = (face(BrowOuterUpLeft=x, BrowOuterUpRight=x).brows[0][1] for x in (0.25, 0.45))
        self.assertTrue(0.1 < little < more < 0.9, (little, more))
        self.assertEqual(face(BrowOuterUpRight=0.7, BrowDownLeft=0.5).brows[0][0], "angry")
        self.assertEqual(face(BrowInnerUp=0.7).brows[0][0], "worry")

    def test_one_cheek(self):
        self.assertEqual(face(CheekPuff=0.8).look["cheeks"], (True, True))
        self.assertEqual(face(CheekPuff=0.7, MouthRight=0.3).look["cheeks"], (True, False))     # the left one is full
        self.assertEqual(face(CheekPuff=0.8, MouthLeft=0.15).look["cheeks"], (False, True))
        self.assertEqual(face(CheekPuff=0.7, MouthRight=0.3, mirror=False).look["cheeks"], (False, True))
        self.assertFalse(face(MouthRight=0.5).look["cheeks"])

    def test_a_big_o_is_no_smile(self):
        lips = {"MouthStretchLeft": 0.8, "MouthStretchRight": 0.8, "MouthLowerDownLeft": 0.75, "MouthLowerDownRight": 0.75}
        f = face(JawOpen=0.98, MouthFunnel=0.13, **lips)            # as an iPhone sends it
        self.assertEqual(f.viseme, "o")
        self.assertLess(f.wide, 0.0)
        f = face(JawOpen=0.6, MouthSmileLeft=0.7, MouthSmileRight=0.7)
        self.assertEqual(f.viseme, "smile_open")
        self.assertGreater(f.wide, 0.8)
        self.assertEqual(face(JawOpen=0.43, MouthFunnel=0.06).viseme, "a")

    def test_mouth_and_looks(self):
        both = lambda name, v: {name + "Left": v, name + "Right": v}
        self.assertEqual(face(JawOpen=0.6).viseme, "a")
        self.assertEqual(face(MouthPucker=0.7).viseme, "u")
        self.assertEqual(face(JawOpen=0.4, MouthFunnel=0.6).viseme, "o")
        self.assertEqual(face(JawOpen=0.5, **both("MouthSmile", 0.8)).viseme, "smile_open")
        self.assertEqual(face(JawOpen=0.5, MouthClose=0.6).mouth, 0)
        self.assertEqual(face(CheekPuff=0.8).look["mouth"], "puffed")
        self.assertEqual(face(**both("BrowDown", 0.8)).mood, "angry")
        self.assertEqual(face(**both("MouthSmile", 0.8), **both("EyeBlink", 0.8)).mood, "happy")

    def test_no_flicker(self):
        s = ft._Steady("a", 0.1)
        self.assertEqual([s(v, t) for v, t in (("e", 0.0), ("a", 0.05), ("e", 0.1), ("e", 0.15), ("e", 0.21))], ["a", "a", "a", "a", "e"])


class Phone:
    """Answers like the app: only when asked, to the port in the request."""

    def __init__(self):
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(("127.0.0.1", 0))
        self.s.settimeout(0.1)
        self.port, self.asked, self.say, self.end = self.s.getsockname()[1], [], packet(JawOpen=0.6), False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        to = None
        while not self.end:
            try:
                d, a = self.s.recvfrom(4096)
                self.asked.append(json.loads(d))
                to = (a[0], self.asked[-1]["ports"][0])
            except OSError:
                pass
            for _ in range(5):
                if to and self.say:
                    self.s.sendto(self.say, to)
                time.sleep(0.01)
        self.s.close()


def wait(ok, sec=4.0):
    end = time.time() + sec
    while time.time() < end and not ok():
        time.sleep(0.02)
    return ok()


class Connection(unittest.TestCase):
    def test_ask_receive_lose_stop(self):
        phone = Phone()
        t = ft.FaceTracker("127.0.0.1", port=phone.port)
        try:
            self.assertEqual(t.status, "waiting")
            self.assertTrue(wait(lambda: t.current() is not None))
            self.assertEqual((phone.asked[0]["messageType"], t.status), ("iOSTrackingDataRequest", "face"))
            phone.say = packet(found=False)
            self.assertTrue(wait(lambda: t.current() is None))
            self.assertEqual(t.status, "no_face")
        finally:
            t.stop()
            phone.end = True
        self.assertFalse(t._thread.is_alive())

    def test_nobody_there(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        t = ft.FaceTracker("127.0.0.1", port=port)
        time.sleep(0.5)
        self.assertTrue(t._thread.is_alive())
        self.assertIsNone(t.current())
        t.stop()


class Rig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from ui.live2d_rig import HagemiRig
        cls.HagemiRig = HagemiRig

    def rig(self, f, left=False, frames=60):
        r = self.HagemiRig()
        r.facing_left, r.face = left, f
        for _ in range(frames):
            r.step(1 / 60)
        return r

    def test_follows(self):
        r = self.rig(ft.Face(yaw=1.0, roll=12.0, eyes=(0.0, 1.0), mouth=0.8, viseme="o", brows=(("up", 1.0), ("angry", 0.5))))
        self.assertGreater(r.hx, 0.8)
        self.assertGreater(r.roll.x, 9)
        self.assertLess(r.eye_open["R"], 0.05)      # her right eye is on the left of the screen
        self.assertGreater(r.eye_open["L"], 0.95)
        self.assertEqual(r.viseme, "o")
        self.assertGreater(r.mouth, 0.7)
        (up, high), (down, low) = r._face_brows["R"], r._face_brows["L"]
        self.assertEqual((up, down), ("up", "angry"))
        self.assertGreater(high, 0.95)
        self.assertAlmostEqual(low, 0.5, 1)
        r.face = None
        r.step(1 / 60)
        self.assertIsNone(r._face_brows)
        self.assertLess(self.rig(ft.Face(eyes=(0.0, 1.0)), left=True).eye_open["L"], 0.05)

    def test_one_cheek_on_the_right_side(self):
        look = {"mouth": "puffed", "cheeks": (True, False)}
        self.assertEqual(self.rig(ft.Face(look=look))._cheeks_k, {"L": 0.0, "R": 1.0})          # her right = left of the screen
        self.assertEqual(self.rig(ft.Face(look=look), left=True)._cheeks_k, {"L": 1.0, "R": 0.0})
        r = self.rig(None)
        r.expression = "puffed"
        for _ in range(20):
            r.step(1 / 60)
        self.assertEqual(r._cheeks_k, {"L": 1.0, "R": 1.0})

    def test_goes_back_and_keeps_her_voice(self):
        r = self.rig(ft.Face(yaw=1.0, eyes=(0.0, 0.0), mouth=1.0))
        r.face = None
        for _ in range(90):
            r.step(1 / 60)
        self.assertGreater(min(r.eye_open.values()), 0.98)
        self.assertLess(abs(r.hx), 0.2)
        r.face, r.talk_level = ft.Face(mouth=0.0), 1.0
        for _ in range(30):
            r.step(1 / 60)
        self.assertGreater(r.mouth, 0.8)


class Menu(unittest.TestCase):
    def setUp(self):
        from ui import face_capture
        self.m = face_capture
        self.cfg, self.said = {}, []
        self.pet = types.SimpleNamespace(show_critique=lambda t, duration_ms=0: self.said.append(t), _rig_active_style=lambda: True,
                                         config_mgr=types.SimpleNamespace(get=lambda k, d=None: self.cfg.get(k, d), save=self.cfg.update))
        self.c = face_capture.FaceCapture(self.pet)

    def test_on_and_off(self):
        with mock.patch.object(self.m, "FaceTracker") as T, mock.patch.object(self.m.QInputDialog, "getText") as ask:
            ask.return_value = ("", False)
            self.c.toggle()
            self.assertFalse(self.c.on)
            ask.side_effect = [("8.8.8.8", True), ("192.168.1.9", True)]
            self.c.toggle()
            self.assertTrue(self.c.on)
            T.assert_called_once_with("192.168.1.9", True)
            tracker = T.return_value
            tracker.current.return_value, tracker.silent_for.return_value = None, 9.0
            for _ in range(3):
                self.assertIsNone(self.c.face())
            self.assertEqual(sum("收不到" in s for s in self.said), 1)
            tracker.current.return_value = ft.Face()
            self.assertIsNotNone(self.c.face())
            self.c.toggle()
            tracker.stop.assert_called_once()
            self.assertIsNone(self.c.face())

    def test_she_gets_up_for_it(self):
        self.c.tracker = mock.Mock(current=lambda: ft.Face())
        self.pet._rig, self.pet._sit_state = types.SimpleNamespace(_view="side"), {"until": 99.0}
        self.c.face()
        self.assertEqual(self.pet._sit_state["until"], 0.0)

    def test_needs_the_live_drawing(self):
        self.pet._rig_active_style = lambda: False
        self.c.toggle()
        self.assertFalse(self.c.on)
        self.assertIn("Live2D", self.said[0])



class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_the_guide_opens_from_the_menu(self):
        from PyQt6.QtWidgets import QLabel, QMenu
        from ui.face_capture import FaceCapture
        pet = mock.Mock()
        pet.config_mgr.get = lambda k, d=None: d
        fc, menu = FaceCapture(pet), QMenu()
        fc.fill(menu)
        next(a for a in menu.actions()[0].menu().actions() if a.text() == "使用教程…").trigger()
        self.addCleanup(fc.guide.close)
        said = " ".join(w.text() for w in fc.guide.findChildren(QLabel))
        for words in ("3rd Party PC Clients", "192.0.0.2", "本地网络", "回正", "镜像"):
            self.assertIn(words, said)

    def test_the_firewall_lets_in_only_the_home_network(self):
        from ui import face_guide
        with mock.patch.object(face_guide.sys, "executable", r"D:\Her pet's\HaGemi.exe"):
            cmd = face_guide.firewall_command()
        self.assertIn(r"D:\Her pet''s\HaGemi.exe", cmd)
        for part in ("protocol=UDP", "remoteip=localsubnet", "dir=in"):
            self.assertIn(part, cmd)


if __name__ == "__main__":
    unittest.main()
