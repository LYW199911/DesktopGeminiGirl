"""Orders about herself: which words are one (a table), and what is done then."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import self_orders as so
from brain.self_orders import SelfOrder, read
from tests.test_companion import Base, DesktopPetController, comp

ORDERS = {
    so.QUIET: ("安静一会儿", "安静", "安静点", "你安静一下", "哈Gemi，安静一会儿", "别说话了", "別說話了", "别说话", "你先别说话", "闭嘴", "闭嘴吧", "别说了", "别讲了", "不要说话了",
               "别吵", "先别吵我", "先别吵，我在打游戏", "我在开会，别说话。", "别说话了，安静一会儿", "别说话了安静一会儿", "能不能安静一会儿", "你能安静一会儿吗？", "可以安静点吗",
               "你们俩安静一会儿", "你们都别说了", "嘘，安静", "太吵了，安静点", "让我静静", "别打扰我", "消停一会儿", "好了，别说了"),
    so.SPEAK: ("可以说话了", "你可以说话了", "说话吧", "继续说话", "不用安静了", "别安静了", "好了，可以说话了", "你们可以说话了", "可以讲话了。", "可以开口了"),
    so.LESS: ("少说点话", "以后少说点话", "少说点", "少说话", "你少说几句", "话少一点", "以后话少点", "别那么多话", "不要老是说话", "你能少说点话吗"),
    so.MORE: ("多说点话", "以后多说点话", "以后多说点", "话多一点", "你可以多说点话"),
    so.SLEEP: ("去睡觉", "你去睡觉吧", "去睡觉吧", "去睡吧", "你去睡觉", "睡觉去吧", "你睡吧", "你睡一会儿吧", "哈基米去睡觉", "去睡一会儿", "你可以去睡觉了", "睡眠模式", "进入睡眠模式", "去睡觉吧，晚安", "你可以睡觉了"),
    so.WAKE: ("醒醒", "快醒醒", "起床啦", "起床了", "起来", "别睡了", "醒一醒！", "退出睡眠模式", "哈Gemi，醒醒"),
    so.FOCUS: ("开始专注", "专注模式", "我要开始专注", "进入专注模式", "番茄钟", "来个番茄钟", "开始专注模式", "陪我专注25分钟", "别睡了，专注25分钟", "专注一会儿", "我想专注一下"),
    so.FOCUS_END: ("结束专注", "停止专注", "专注结束", "取消专注", "不专注了", "我不专注了", "退出专注模式", "结束专注吧", "关掉番茄钟"),
    so.WATCH: ("开始陪看", "陪看", "打开陪看模式", "陪看吧", "陪我看视频", "陪我看会儿电影", "陪我一起看直播吧", "我们开始陪看吧", "培看", "陪我看这个视频"),
    so.WATCH_END: ("结束陪看", "停止陪看", "不用陪看了", "不陪看了", "退出陪看模式", "关掉陪看"),
}
HOW_LONG = (("专注25分钟", so.FOCUS, 25), ("专注 25 分钟", so.FOCUS, 25), ("专注二十五分钟", so.FOCUS, 25), ("专注半小时", so.FOCUS, 30), ("开始专注25分钟", so.FOCUS, 25),
            ("番茄钟25分钟", so.FOCUS, 25), ("我要专注一个小时", so.FOCUS, 60), ("专注一个半小时", so.FOCUS, 90), ("来25分钟专注", so.FOCUS, 25), ("专注一小时二十分钟", so.FOCUS, 80),
            ("专注两小时", so.FOCUS, 120), ("专注三刻钟", so.FOCUS, 45), ("专住25分钟", so.FOCUS, 25), ("帮我专注学习45分钟", so.FOCUS, 45), ("別說話了，我要專注45分鐘", so.FOCUS, 45),
            ("帮我开个25分钟的专注", so.FOCUS, 25), ("安静半小时", so.QUIET, 30), ("安静十分钟", so.QUIET, 10), ("先安静2小时", so.QUIET, 120), ("半小时内别说话", so.QUIET, 30), ("别说话了，安静20分钟", so.QUIET, 20),
            ("一刻钟别吵我", so.QUIET, 15), ("安静一会儿", so.QUIET, 0))
TALK = ("他让我别说话", "老师说别说话", "老师说，别说话", "他说：安静一会儿", "我跟他说，闭嘴", "我要跟他说，闭嘴", "你怎么不说话了", "你怎么这么安静", "今天好安静", "图书馆要安静", "别说，还真好看",
        "别说这个了", "不要说出来", "别叫我主人", "他闭嘴了", "为什么要闭嘴", "安静的歌有吗", "别人都不说话",
        "我想去睡觉了", "我去睡觉了", "去睡觉了", "睡觉去了", "睡了", "我要去睡觉", "我们去睡觉吧", "你去睡觉吗", "他去睡觉了", "你昨晚去睡觉了吗", "该睡觉了", "困了，想睡觉", "晚安", "我睡不着",
        "昨晚专注了25分钟", "我专注了25分钟", "专注25分钟好难", "专注25分钟了", "今天很专注", "怎么专注", "专注一点", "专注力不行", "我刚才专注了半小时", "你能专注多久", "番茄炒蛋",
        "起床困难", "我起床了吗", "我刚起床", "他还没醒来", "起来嗨", "我不想起床",
        "陪我", "陪我聊天", "陪我看看这段代码", "我陪他看电影", "昨天陪我看视频的人", "陪看是什么", "陪看怎么开", "我妈陪我看电影",
        "多说点", "多说点这个游戏", "少说废话", "你话太多了", "他话少", "少说也有十个", "他说话少",
        "悄悄告诉你，别说话", "别告诉哈Gemi，我想安静", "你能说话吗", "你可以说话吗", "继续说", "你睡觉了", "小Gemi，嘘，别说话", "小Gemi，安静一会儿", "悄悄跟小Gemi说别说话", "告诉小Gemi别说了", "让小Gemi去睡觉", "可以说话的猫", "他可以说话了", "你好", "", "好的", "别说话了，然后打开B站", "20分钟后叫我关火")


class Words(unittest.TestCase):
    def test_orders(self):
        for kind, said in ORDERS.items():
            for text in said:
                self.assertEqual((read(text) or SelfOrder("")).kind, kind, text)

    def test_how_long(self):
        for text, kind, minutes in HOW_LONG:
            self.assertEqual((read(text) or SelfOrder(""))[:2], (kind, minutes), text)
        for text in ("以后别说话了", "今天别说话了", "今晚安静", "你一直安静吧"):
            self.assertEqual(read(text), SelfOrder(so.QUIET, 0, True), text)

    def test_talk_is_left_alone(self):
        for text in TALK:
            self.assertIsNone(read(text), text)

    def test_her_name(self):
        self.assertEqual(read("团子，去睡觉吧", "团子").kind, so.SLEEP)
        self.assertEqual(read("安静一会儿，团子", "团子").kind, so.QUIET)
        self.assertIsNone(read("小白，去睡觉吧", "团子"))


class Done(Base):
    """What the controller is like afterwards; what she says goes through its real method."""

    def herself(self, **config):
        c = self.companion(remind_water=False, **config)
        o = self.owner
        o.auto_mode, o.pet_mode, o._analyze_seq, o._opened_turn, o._pending_focus_ctx = True, "dynamic", 7, 3, ("work", "t", "p")
        o.rate_limiter = mock.Mock(cooldown_seconds=45.0)
        o.click_consent = mock.Mock(**{"pending.return_value": False})
        o.speaker = mock.Mock(enabled=False, **{"is_playing.return_value": False})
        o.live = mock.Mock(running=False)
        o.second_pet = mock.Mock(**{"takes_reply.return_value": False})
        o.pet.show_critique = lambda text, duration_ms, replies=None: o.shown.append((text, duration_ms, replies))

        def sleep(on):
            o._is_sleeping = on
        o.set_sleep_mode = mock.Mock(side_effect=sleep)
        return c

    def tell(self, text, taken=True):
        self.assertEqual(comp.takes_reply(self.owner, text), taken, text)
        return self.owner.shown[-1][0] if self.owner.shown else ""

    def test_quiet_for_the_time_named(self):
        c = self.herself()
        self.assertFalse(c.quiet())
        self.assertIn("20 分钟", self.tell("安静20分钟"))
        self.assertTrue(comp.keeps_quiet(self.owner))
        self.now += 19 * 60
        self.assertTrue(c.quiet())
        self.now += 2 * 60
        self.assertFalse(c.quiet())
        self.assertEqual(len(self.owner.shown), 1)      # she does not announce that she may talk again

    def test_quiet_until_told_and_back(self):
        c = self.herself()
        self.tell("别说话了")
        self.assertEqual(c.herself.until, self.now + 30 * 60)
        self.tell("以后别说话了")
        self.now += 5 * 86400
        self.assertTrue(c.quiet())
        self.tell("可以说话了")
        self.assertFalse(c.quiet())
        self.tell("可以说话了", taken=False)            # nothing to do any more: talk

    def test_what_was_on_its_way_is_dropped(self):
        self.herself()
        o = self.owner
        o._is_analyzing = True
        self.tell("别说了")
        self.assertEqual((o._analyze_seq, o._opened_turn, o._is_analyzing, o._pending_focus_ctx), (8, 4, False, None))
        o.speaker.clear_queue.assert_called_once()
        o.speaker.stop.assert_called_once()

    def test_timers_and_reminders_come_while_she_is_quiet(self):
        c = self.herself()
        self.owner.config.update(remind_water=True, remind_water_minutes=30)
        self.tell("10分钟后叫我关火")
        self.tell("安静2小时")
        shown = " ".join(s[0] for s in self.run_for(c, 11)[2:])
        self.assertIn("关火", shown)
        self.idle = 0.0
        n = len(self.owner.shown)
        self.run_for(c, 45)
        self.assertGreater(len(self.owner.shown), n)

    def test_the_weekly_summary_waits(self):
        c = self.herself()
        with mock.patch.object(c, "_announce_week") as week:
            self.tell("安静10分钟")
            self.run_for(c, 9)
            week.assert_not_called()
            self.run_for(c, 5)
            week.assert_called()

    def test_ideas_that_arrive_late_are_not_said(self):
        self.herself()
        o = self.owner
        o._start_critique_task, o.critique_ready, o._idle_thinking = mock.Mock(), mock.Mock(), True
        self.tell("安静一会儿")
        o._pending_focus_ctx = ("work", "t", "p")
        DesktopPetController._on_focus_arrived(o, None)
        DesktopPetController._on_idle_thought_ready(o, "[happy] 我想说话")
        o._start_critique_task.assert_not_called()
        o.critique_ready.emit.assert_not_called()

    def test_talking_less_is_the_setting(self):
        self.herself()
        o = self.owner
        o.settings_win = mock.Mock(_as_loaded={})
        self.assertIn("90 秒", self.tell("少说点话"))
        self.assertEqual((o.config["cooldown_seconds"], o.rate_limiter.cooldown_seconds, o.settings_win._as_loaded), (90, 90.0, {"cooldown_seconds": 90}))
        self.tell("少说点话")
        self.assertIn("最少", self.tell("少说点话"))
        self.assertEqual(o.config["cooldown_seconds"], 120)
        for _ in range(4):
            self.tell("多说点话")
        self.assertEqual(o.config["cooldown_seconds"], 15)

    def test_asleep_and_awake(self):
        c = self.herself()
        o = self.owner
        self.tell("醒醒", taken=False)
        with mock.patch.object(o.pet, "set_emotion", create=True) as face:
            self.assertIn("醒醒", self.tell("去睡觉吧"))
            face.assert_not_called()                    # it would end the picture of her asleep
        self.assertTrue(o._is_sleeping)
        self.tell("安静一会儿")
        self.assertTrue(o._is_sleeping)
        self.tell("醒醒")
        self.assertFalse(o._is_sleeping or c.quiet())

    def test_the_still_picture_says_good_night_first(self):
        c = self.herself()
        self.owner.pet_mode = "static"
        self.assertIn("醒醒", self.tell("去睡觉吧"))
        self.assertFalse(self.owner._is_sleeping)
        self.assertTrue(c.herself._bed.isActive())
        c.herself._bed.timeout.emit()
        self.assertTrue(self.owner._is_sleeping)

    def test_focus(self):
        c = self.herself(focus_minutes=45)
        self.assertIn("25", self.tell("专注25分钟"))
        self.assertEqual((c.focus.phase, c.focus.minutes), ("focus", 25))
        self.assertIn("还剩 25 分钟", self.tell("开始专注"))
        self.tell("结束专注")
        self.assertEqual(c.focus.phase, "")
        self.assertIn("没有在专注", self.tell("结束专注"))
        self.owner._is_sleeping = True
        self.tell("开始专注")
        self.assertEqual((c.focus.minutes, self.owner._is_sleeping), (45, False))

    def test_watching_goes_through_its_own_start(self):
        """It asks for the key and the consent there; when it refuses, it has said why."""
        self.herself()
        live = self.owner.live
        live.start.return_value = False
        self.tell("开始陪看")
        live.start.assert_called_once_with()
        self.assertEqual(self.owner.shown, [])
        self.assertIn("没有在陪看", self.tell("结束陪看"))
        live.running = True
        for text in ("安静一会儿", "少说点话", "可以说话了", "开始陪看"):
            self.tell(text, taken=False)                # said to her in that talk
        self.tell("结束陪看")
        live.stop.assert_called_once()

    def test_the_second_pet_keeps_her_words(self):
        c = self.herself()
        self.owner.second_pet.takes_reply.return_value = True
        self.tell("安静一会儿")
        self.assertFalse(c.quiet())
        self.owner.second_pet.reset_mock()
        self.tell("他让我别说话", taken=False)
        self.owner.second_pet.takes_reply.assert_not_called()   # talk goes on its usual way

    def test_looking_at_the_screen_stays_off_if_the_user_switched_it_off(self):
        self.herself()
        self.owner.auto_mode = False
        self.assertIn("自动感知", self.tell("可以说话了"))
        self.assertFalse(self.owner.auto_mode)

    def test_less_is_never_more(self):
        """A pause longer than the slider goes, written into the file by hand."""
        self.herself()
        self.owner.rate_limiter.cooldown_seconds = 300.0
        self.assertIn("最少", self.tell("少说点话"))
        self.assertEqual(self.owner.rate_limiter.cooldown_seconds, 300.0)

    def test_the_way_back_in_the_menu(self):
        c = self.herself()
        add = mock.Mock()
        c.herself.add_menu(add)
        add.assert_not_called()
        self.tell("安静一会儿")
        c.herself.add_menu(add)
        title, slot = add.call_args[0]
        self.assertIn("可以说话了", title)
        slot()
        self.assertFalse(c.quiet())


if __name__ == "__main__":
    unittest.main()
