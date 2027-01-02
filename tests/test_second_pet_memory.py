import os
import tempfile
import time
import unittest

from brain.context_memory import ContextMemoryManager
from brain.long_memory import LongMemory


class _FakeCfg:
    def __init__(self, data=None):
        self.data = dict(data or {})

    def get(self, key, default=None):
        return self.data.get(key, default)


class TestSecondPetMemoryIsolation(unittest.TestCase):
    def test_context_memory_hides_and_restores_second_pet(self):
        cfg = _FakeCfg({
            "pet_name": "哈Gemi",
            "second_pet_name": "小Gemi",
            "second_pet_enabled": True,
            "enable_persistent_memory": False,
        })
        cm = ContextMemoryManager.__new__(ContextMemoryManager)
        cm.config_mgr = cfg
        cm.memory_file = os.path.join(tempfile.gettempdir(), "unused_ctx_mem.json")
        cm.max_total = 40
        cm.history = []

        cm.record_critique("general", "测试窗口", "主人的普通记忆", pet_name="哈Gemi")
        cm.record_second("小Gemi 的悄悄话", "小Gemi", second=True)
        cm.record_second("哈Gemi 回应小Gemi", "哈Gemi", second=False)
        cm.record_user_comment("general", "测试窗口", "你们俩一起加油", with_second=True)
        cm.record_critique("general", "测试窗口", "我今天和小Gemi一起看剧", pet_name="哈Gemi")

        # When second pet is ON: all 5 entries are visible
        self.assertEqual(len(cm.visible_history()), 5)
        ctx_on = cm.get_recent_context("general", "测试窗口", max_items=10)
        self.assertTrue(any("小Gemi" in line for line in ctx_on))
        self.assertTrue(any("你们俩一起加油" in line for line in ctx_on))

        # Turn second pet OFF: only the main pet's ordinary memory remains visible
        cfg.data["second_pet_enabled"] = False
        vis_off = cm.visible_history()
        self.assertEqual(len(vis_off), 1)
        self.assertEqual(vis_off[0]["text"], "哈Gemi: 主人的普通记忆")
        ctx_off = cm.get_recent_context("general", "测试窗口", max_items=10)
        self.assertEqual(ctx_off, ["哈Gemi: 主人的普通记忆"])

        # Turn second pet back ON: all 5 memories resurface intact
        cfg.data["second_pet_enabled"] = True
        self.assertEqual(len(cm.visible_history()), 5)

    def test_long_memory_hides_and_restores_second_pet(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "long_memory.json")
            cfg = _FakeCfg({
                "pet_name": "哈Gemi",
                "second_pet_name": "小Gemi",
                "second_pet_enabled": True,
                "enable_persistent_memory": True,
            })
            lm = LongMemory(path=path, config_mgr=cfg)
            now = time.time()
            lm.notes = [
                {"id": 1, "kind": "user", "text": "主人喜欢喝乌龙茶", "created": now - 100},
                {"id": 2, "kind": "user", "text": "主人让小Gemi记住周五看电影", "created": now - 50},
                {"id": 3, "kind": "self", "text": "少说教，多撒娇", "created": now - 100},
                {"id": 4, "kind": "self", "text": "和小Gemi一起斗嘴", "created": now - 50},
            ]

            self.assertIn("小Gemi", lm.reply_prompt("周五看电影", now=now))
            self.assertIn("小Gemi", lm.persona_prompt())

            # Turn second pet OFF -> second-pet notes disappear from prompts & nudge
            cfg.data["second_pet_enabled"] = False
            rp_off = lm.reply_prompt("周五看电影", now=now)
            self.assertIn("乌龙茶", rp_off)
            self.assertNotIn("小Gemi", rp_off)
            pp_off = lm.persona_prompt()
            self.assertIn("少说教", pp_off)
            self.assertNotIn("小Gemi", pp_off)
            nudge_off, _ = lm.nudge("周五看电影", now=now)
            self.assertNotIn("小Gemi", nudge_off)

            # Turn second pet back ON -> notes resurface automatically
            cfg.data["second_pet_enabled"] = True
            self.assertIn("小Gemi", lm.reply_prompt("周五看电影", now=now))
            self.assertIn("小Gemi", lm.persona_prompt())


if __name__ == "__main__":
    unittest.main()
