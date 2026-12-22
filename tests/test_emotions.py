"""The emotion tag of a line (brain/emotions.py) and how she shows it while she speaks."""
import os
import random
import re
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_gravity
from brain.emotions import EMOTIONS, TAGS, known, split_emotion
from brain.prompts import build_interactive_prompt, build_scene_prompt, get_system_prompt

HAS_QT = test_gravity.HAS_QT


class Tags(unittest.TestCase):
    def test_split(self):
        for text, want in (("[shy] 才没有呢", ("shy", "才没有呢")), ("[HAPPY]醒啦", ("happy", "醒啦")),
                           ("[relieved] 喵呜！", ("helpless", "喵呜！")), ("【开心】好耶", ("happy", "好耶")),
                           ("[whatever] 嗯", ("confident", "嗯")), ("没有标签", ("confident", "没有标签")),
                           ("【公告】明天休息", ("confident", "【公告】明天休息")), ("", ("confident", ""))):
            self.assertEqual(split_emotion(text), want)
        self.assertEqual({known(e) for e in EMOTIONS}, set(EMOTIONS))

    def test_prompts_offer_all_of_them(self):
        for e in EMOTIONS:
            self.assertIn(f"- [{e}]：", get_system_prompt())
        for scene in ("video", "game", "work", "general"):
            self.assertIn(TAGS, build_scene_prompt(scene, "t", "p"))
        self.assertIn(TAGS, build_interactive_prompt("general", "t", "p", "你好"))
        self.assertIsNone(re.search(r"\{[a-zA-Z_]+\}", get_system_prompt() + build_scene_prompt("game", "t", "p")))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Shown(test_gravity.Gravity):
    """(borrows the helpers; its own tests are switched off below)"""

    def test_face_stays_for_the_line(self):
        from ui.live2d_rig import EXPRESSIONS
        p = self.pet()
        for e in EMOTIONS:
            with mock.patch.object(random, "random", return_value=0.99):
                p.set_emotion(e, 6000)
            self.steps(p, 60 * 5)
            mood = p._rig.mood
            self.assertIn(mood, EXPRESSIONS)
            p.set_speaking(4000)                        # the voice came late: the face goes on with it
            self.steps(p, 60 * 4)
            self.assertEqual(p._rig.mood, mood)
            self.steps(p, 60)
            self.assertIsNone(p._rig.mood)

    def test_bodies(self):
        p = self.pet()
        for r, want in ((0.0, {"happy": "heart", "confident": "hips", "curious": "thinking", "shocked": "shocked",
                               "helpless": "idle", "shy": "shy", "angry": "hips", "sad": "cry",
                               "love": "heart", "idea": "hips", "sleepy": "rub_eye", "excited": "flag", "touched": "heart",
                               "smirk": "poke", "disgusted": "hips", "guilty": "hide", "hungry": "popcorn", "dizzy": "idle"}),
                        (0.99, {"happy": "happy", "confident": "happy", "helpless": "idle", "shy": "idle",
                                "angry": "idle", "sad": "idle", "love": "happy", "idea": "idle", "sleepy": "idle", "excited": "happy", "touched": "idle",
                                "smirk": "idle", "disgusted": "idle", "guilty": "idle", "hungry": "idle", "dizzy": "idle"})):
            for e, action in want.items():
                p.set_action("idle")
                with mock.patch.object(random, "random", return_value=r):
                    p.set_emotion(e)
                self.assertEqual(p.current_action_key, action, e)

    def test_ends_for_the_next_line_and_for_sleep(self):
        p = self.pet()
        p.set_emotion("angry", 60000)
        self.steps(p, 3)
        self.assertEqual(p._rig.mood, "puffed")
        p.set_thinking(True)
        self.steps(p, 3)
        self.assertIsNone(p._rig.mood)
        p.set_thinking(False)
        p.set_emotion("sad", 60000)
        p.enter_sleep_animation()
        self.steps(p, 3)
        self.assertIsNone(p._rig.mood)

    def test_in_the_air(self):
        p = self.pet(gravity_mode="anti")
        p.request_flight(True)
        self.steps(p, 900, lambda: p._air == "hover")
        for e in EMOTIONS:
            p.set_emotion(e, 3000)
            self.steps(p, 20)
            self.assertEqual(p.current_action_key, "jetpack_fly")
            self.assertTrue(p._rig.mood)

    def test_drawings_of_the_static_pet(self):
        from ui.pet_widget import DRAWING_FOR, EMOTION_MAP
        for e in EMOTIONS:
            self.assertIn(DRAWING_FOR.get(e, e), EMOTION_MAP)


for _name in dir(test_gravity.Gravity):
    if _name.startswith("test_"):
        setattr(Shown, _name, None)
del _name


if __name__ == "__main__":
    unittest.main()
