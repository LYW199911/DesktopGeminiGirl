"""The pets' names in what speech recognition writes: put back where she is meant, and nowhere else."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain.pet_duo import called
from brain.plain_orders import type_order, web_order
from perception import voice_controller
from perception.pet_names import _SYLLABLES, corrector, same_sound

BOTH = {"pet_name": "哈Gemi", "second_pet_enabled": True, "second_pet_name": "小Gemi"}


class Names(unittest.TestCase):
    def check(self, cases, cfg=BOTH):
        correct = corrector(cfg)
        for heard, want in cases.items():
            self.assertEqual(correct(heard), want, heard)
            self.assertEqual(correct(want), want, "twice")

    def test_she_is_called(self):
        """The first ones are what SenseVoice wrote for artificial voices."""
        for heard in ("小吉米", "小鸡米", "小基米", "小金米", "小詹米", "小jamy", "小jammy", "小jemmy", "小杰米", "小 Jimmy", "小Jamie", "小ja米", "小吉密", "小 gemi", "小Gemini"):
            self.check({f"{heard}，你在干嘛？": "小Gemi，你在干嘛？", f"{heard}你觉得呢？": "小Gemi你觉得呢？", f"{heard}。": "小Gemi。",
                        f"喂，{heard}过来": "喂，小Gemi过来", f"你觉得呢，{heard}？": "你觉得呢，小Gemi？", f"悄悄告诉{heard}，我偷吃了": "悄悄告诉小Gemi，我偷吃了"})
            self.assertEqual(called(corrector(BOTH)(f"{heard}，你在干嘛？"), "哈Gemi", "小Gemi"), "b", heard)
        for heard in ("哈吉米", "哈基米", "海吉米", "海基米", "hi jammy", "hijamy", "hi jmy", "好jamy", "嗨杰米", "哈 Gemini"):
            self.check({f"{heard},今天天气怎么样？": "哈Gemi,今天天气怎么样？", f"{heard}今天天气怎么样？": "哈Gemi今天天气怎么样？"})
            self.assertEqual(called(corrector(BOTH)(f"{heard},今天天气怎么样？"), "哈Gemi", "小Gemi"), "", heard)

    def test_both(self):
        for heard in ("小吉米和哈吉米谁更聪明？", "小鸡米和海基米谁更聪明？", "小jammy和哈jamy谁更聪明？", "小Gemi和哈基米谁更聪明？"):
            self.check({heard: "小Gemi和哈Gemi谁更聪明？"})
            self.assertEqual(called(corrector(BOTH)(heard), "哈Gemi", "小Gemi"), "both")
        self.check({"小鸡米，别告诉哈基米。": "小Gemi，别告诉哈Gemi。"})

    def test_other_words_stay(self):
        self.check({t: t for t in (
            "", "今天吃小鸡米花", "小鸡米花多少钱", "小鸡米花，来一份", "大吉米饭", "来一碗大吉米饭", "Gemini 出新模型了", "嗨，Gemini 出新模型了", "hi Gemini 出新模型了",
            "哈哈Gemini又出错了", "小Gemini模型怎么样", "哈基米是什么梗", "哈基米这个梗好好笑", "帮我搜哈基米", "在b站搜一下哈基米", "搜一下，哈基米", "打开哈基米的视频",
            "那个叫哈基米的猫", "给我来点小米", "小金库", "打开吉米的邮件", "吉米，你好", "告诉你一个小机密", "再往左小几米", "你好jamy", "这只小鸡米都不吃", "海鸡米粒", "鸡米花")})

    def test_what_is_to_be_written_or_looked_up(self):
        self.check({"输入小鸡米，你好": "输入小鸡米，你好", "帮我在微信上输入 你觉得呢，哈基米": "帮我在微信上输入 你觉得呢，哈基米",
                    "把哈基米，你好打到微信里": "把哈基米，你好打到微信里",
                    "哈基米，帮我输入小吉米和哈基米都来了": "哈Gemi，帮我输入小吉米和哈基米都来了", "哈吉米，在b站搜哈基米": "哈Gemi，在b站搜哈基米"})
        correct = corrector(BOTH)
        self.assertEqual(type_order(correct("哈基米，帮我输入小吉米和哈基米都来了")).text, "小吉米和哈基米都来了")
        self.assertEqual(web_order(correct("哈吉米，在b站搜哈基米")).query, "哈基米")

    def test_the_names_in_the_settings(self):
        self.check({"小英，早": "小樱，早", "小鹰": "小樱", "你觉得呢，小英？": "你觉得呢，小樱？", "小英你过来": "小樱你过来", "团子，早": "团子，早",
                    "小英文怎么说": "小英文怎么说", "有个小英雄": "有个小英雄", "小鸡米，早": "小鸡米，早"},
                   {"pet_name": "团子", "second_pet_enabled": True, "second_pet_name": "小樱"})
        self.check({"大鸡米，早": "大Gemi，早", "小鸡米，早": "小鸡米，早", "momo，早": "momo，早"}, {"pet_name": "大Gemi"})
        self.check({"吉米，你好": "Gemi，你好", "小鸡米，早": "小鸡米，早"}, {"pet_name": "Gemi"})
        self.check({"小英，早": "小英，早", "小樱，早": "小樱，早"}, {"pet_name": "小英", "second_pet_enabled": True, "second_pet_name": "小樱"})
        self.check({"木木，早": "木木，早", "哈吉米，早": "哈吉米，早"}, {"pet_name": "Momo🐱", "second_pet_enabled": True, "second_pet_name": "(^_^)[a"})

    def test_only_who_is_there(self):
        self.check({"小鸡米，早": "小鸡米，早", "哈基米，早": "哈Gemi，早"}, {**BOTH, "second_pet_enabled": False})
        self.check({"小鸡米，早": "小Gemi，早", "哈基米，早": "哈Gemi，早"}, {"pet_name": "", "second_pet_enabled": True, "second_pet_name": None})

    def test_every_way_of_recognition(self):
        for way in ("local_asr", "gemini_audio", "tencent"):
            for language, heard in (("zh", "小雞米，你在幹嘛"), ("auto", "小鸡米，你在干嘛")):
                with mock.patch.object(voice_controller, "_recogniser", return_value=lambda pcm: heard):
                    hear = voice_controller.recogniser({**BOTH, "asr_provider": way, "asr_language": language})
                self.assertEqual(hear(b""), "小Gemi，你在干嘛")
        with mock.patch.object(voice_controller, "_recogniser", return_value=lambda pcm: None):
            self.assertEqual(voice_controller.recogniser({"asr_language": "auto"})(b""), "")

    def test_same_sound(self):
        self.assertEqual(len(_SYLLABLES), 396)
        for a, others in {"樱": "英鹰", "雨": "鱼语", "吉": "鸡基几", "花": "画", "座": "做"}.items():
            self.assertLessEqual(set(others + a), set(same_sound(a)), a)
        self.assertNotIn("米", same_sound("吉"))
        for char in "橘咪a😀":                                              # not among the common ones
            self.assertEqual(same_sound(char), char)


if __name__ == "__main__":
    unittest.main()
