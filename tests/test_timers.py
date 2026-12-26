import json
import os
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import timers as tm
from brain.timers import Book, Timer, read

NOW = datetime(2026, 3, 4, 10, 0).timestamp()          # a Wednesday morning


def at(text, now=NOW):
    o = read(text, now)
    return None if o is None else (datetime.fromtimestamp(o.timer.at).strftime("%d %H:%M:%S"), o.timer.what) if o.kind == "set" else o.kind


class Reading(unittest.TestCase):
    def test_after_a_while(self):
        for text, want in {
            "20分钟后叫我关火": ("04 10:20:00", "关火"), "二十分钟后提醒我喝药。": ("04 10:20:00", "喝药"),
            "半小时后叫我": ("04 10:30:00", ""), "一个半小时后提醒我去接孩子": ("04 11:30:00", "接孩子"),
            "1小时20分钟以后喊我一声": ("04 11:20:00", ""), "两个小时之后提醒我开会": ("04 12:00:00", "开会"),
            "提醒我10分钟后看锅": ("04 10:10:00", "看锅"), "哈Gemi，你能不能15分钟后提醒我一下倒垃圾吗？": ("04 10:15:00", "倒垃圾"),
            "倒计时5分钟": ("04 10:05:00", ""), "帮我定个3分钟的倒计时": ("04 10:03:00", ""), "计时90秒": ("04 10:01:30", ""),
            "过十分钟叫我": ("04 10:10:00", ""), "半个小时后叫我": ("04 10:30:00", ""), "30秒后叫我": ("04 10:00:30", ""),
        }.items():
            self.assertEqual(at(text), want, text)

    def test_at_a_time(self):
        for text, want in {
            "下午3点提醒我开会": ("04 15:00:00", "开会"), "3点叫我": ("04 15:00:00", ""), "11点半叫我吃饭": ("04 11:30:00", "吃饭"),
            "明天早上8点叫我起床": ("05 08:00:00", "起床"), "明早八点一刻叫我起床": ("05 08:15:00", "起床"),
            "今晚十点二十提醒我睡觉": ("04 22:20:00", "睡觉"), "15:30提醒我交报告": ("04 15:30:00", "交报告"),
            "提醒我后天下午两点去医院": ("06 14:00:00", "医院"), "定个明天7点的闹钟": ("05 07:00:00", ""),
            "定个闹钟，7点半": ("04 19:30:00", ""), "晚上12点提醒我关电脑": ("05 00:00:00", "关电脑"), "明天3点提醒我开会": ("05 15:00:00", "开会"),
            "中午12点提醒我点外卖": ("04 12:00:00", "点外卖"), "9点的时候叫我": ("04 21:00:00", ""),
        }.items():
            self.assertEqual(at(text), want, text)
        night = datetime(2026, 3, 4, 22, 0).timestamp()
        self.assertEqual(at("8点叫我起床", night), ("05 08:00:00", "起床"))
        self.assertEqual(at("凌晨2点叫我", night), ("05 02:00:00", ""))
        self.assertEqual(at("今天早上8点提醒我"), "past")

    def test_every_day(self):
        o = read("每天早上8点提醒我吃药", NOW)
        self.assertEqual((o.timer.daily, o.timer.what, datetime.fromtimestamp(o.timer.at).day), (True, "吃药", 5))
        for text in ("每周一9点提醒我开会", "每隔20分钟提醒我喝水", "工作日早上8点叫我起床"):
            self.assertEqual(at(text), "odd", text)

    def test_the_rest_is_for_the_ai(self):
        for text in ("", "你好", "叫我小明", "昨天3点你为什么没提醒我", "刚才3点叫我干嘛", "这个视频还有20分钟", "20分钟后比赛开始", "谢谢你提醒我",
                     "3点了", "怎么定闹钟", "他三点叫我去开会，我该不该去呢？你说说", "关掉喝水提醒吧", "我3点有个会", "取消订阅", "什么是番茄钟",
                     "10分钟能干什么", "帮我把提醒事项写成文章", "a" * 200):
            o = read(text, NOW)
            self.assertTrue(o is None or o.kind == "cancel" and o.which == "喝水", (text, o))

    def test_looking_and_cancelling(self):
        for text in ("有哪些提醒", "我定了哪些闹钟？", "看看我的提醒", "现在有什么提醒"):
            self.assertEqual(at(text), "list", text)
        for text, which in {"取消提醒": "", "取消所有提醒": "所有", "把开会的提醒取消掉": "开会", "取消闹钟吧": "", "删掉开会的提醒": "开会"}.items():
            o = read(text, NOW)
            self.assertEqual((o.kind, o.which), ("cancel", which), text)
        self.assertEqual(at("提醒我喝水"), "when")

    def test_misheard(self):
        """The first one is what speech recognition made of 一分钟后提醒我喝水 on the day this was found."""
        for text, want in {
            "一分鐘後,齊醒我喝水": ("04 10:01:00", "喝水"), "两分钟好,提醒我喝水。": ("04 10:02:00", "喝水"), "五分鐘後,叫我去關火": ("04 10:05:00", "关火"),
            "两分钟提醒我喝水": ("04 10:02:00", "喝水"), "半小时后题型我收衣服": ("04 10:30:00", "收衣服"), "每隔20分钟齐醒我喝水": "odd",
            "2分鐘後提醒我喝水啊": ("04 10:02:00", "喝水"), "倒计时5分钟叫我": ("04 10:05:00", ""),
        }.items():
            self.assertEqual(at(text), want, text)
        for text in ("五分钟后陪我打游戏", "其实我喝水了", "20分钟好像我就能打完", "这个体型我喜欢"):
            self.assertIsNone(at(text), text)

    def test_what_the_ai_makes_of_it(self):
        line, o, tagged = tm.take_tag("[happy] 好呀，到点叫你！[TIMER: 2分钟后|喝水]", NOW)
        self.assertEqual((line, o.timer, tagged), ("[happy] 好呀，到点叫你！", Timer(NOW + 120, "喝水"), True))
        self.assertTrue(tm.take_tag("好【TIMER：每天22:00｜吃药】", NOW)[1].timer.daily)
        self.assertEqual(tm.take_tag("好[TIMER: 明天早上8:00]", NOW)[1].timer.what, "")
        for bad in ("好[TIMER: 过一会|喝水]", "好[TIMER: 今天早上8点|喝水]", "好[TIMER: 取消提醒|x]", "好[TIMER: 每周一9:00|开会]"):
            self.assertEqual(tm.take_tag(bad, NOW), ("好", None, True), bad)
        self.assertEqual(tm.take_tag("好", NOW), ("好", None, False))

    def test_when_the_ai_is_told(self):
        for text in ("兩分鐘,否則其實我喝水", "待会叫我一下", "晚上8点喊我", "你有闹钟吗"):
            self.assertTrue(tm.maybe(text), text)
        for text in ("你好呀", "晚饭吃什么好", "讲个冷笑话"):
            self.assertFalse(tm.maybe(text), text)
        for text in ("兩分鐘,否則其實我喝水", "晚上8点喊我", "一个半小时后", "7:30"):
            self.assertTrue(tm.names_time(text), text)
        for text in ("你有闹钟吗", "待会叫我一下", "明天提醒我"):
            self.assertFalse(tm.names_time(text), text)

    def test_no_words_make_it_fail(self):
        bits = ["提醒我", "叫我", "点", "分钟", "后", "二十", "99", "半", "明天", "晚上", "：", ":", "每天", "取消", "小时", "十十", "零", "25", "闹钟", "定个"]
        import random
        rng = random.Random(4)
        for _ in range(20000):
            o = read("".join(rng.choice(bits) for _ in range(rng.randint(1, 7))), NOW)
            if o and o.kind == "set":
                self.assertGreater(o.timer.at, NOW)
                self.assertTrue(tm.tell(o.timer, NOW))


class Keeping(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "timers.json")

    def test_they_outlive_the_program(self):
        b = Book(self.file)
        b.add(Timer(NOW + 60, "二"))
        b.add(Timer(NOW + 30, "一"))
        b = Book(self.file)
        self.assertIsNone(b.take_due(NOW + 29))
        self.assertEqual(b.take_due(NOW + 500).what, "一")
        self.assertEqual([t.what for t in Book(self.file).timers], ["二"])

    def test_a_daily_one_goes_on(self):
        b = Book(self.file)
        b.add(Timer(NOW, "药", True))
        self.assertEqual(b.take_due(NOW + 3 * tm.DAY + 5).what, "药")
        self.assertEqual(b.timers, [Timer(NOW + 4 * tm.DAY, "药", True)])

    def test_cancelling(self):
        b = Book(self.file)
        self.assertEqual(b.cancel("", NOW), [])
        b.add(Timer(NOW + 60, "开会"))
        b.add(Timer(NOW + 90, "关火"))
        self.assertIsNone(b.cancel("", NOW))
        self.assertIsNone(b.cancel("喝水", NOW))
        self.assertEqual([t.what for t in b.cancel("开会", NOW)], ["开会"])
        self.assertEqual([t.what for t in b.cancel("", NOW)], ["关火"])
        self.assertEqual(Book(self.file).timers, [])

    def test_a_broken_file(self):
        for text in ("", "{", '{"a": 1}', '[{"at": "x"}]', "[3]", "null"):
            with open(self.file, "w") as f:
                f.write(text)
            self.assertEqual(Book(self.file).timers, [], text)

    def test_how_many(self):
        b = Book(self.file)
        self.assertEqual([b.add(Timer(NOW + i)) for i in range(tm.MOST + 1)].count(True), tm.MOST)


if __name__ == "__main__":
    unittest.main()
