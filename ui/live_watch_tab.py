"""Settings page "陪看模式": what it does, what it costs, what she may see and hear, and how long it may run.

Like "我的标签" it saves every change at once, so the settings' Save button never writes older values over it.
"""
from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import QMessageBox, QVBoxLayout, QWidget

from brain import live_watch
from brain.live_watch import DayBook, Limits, money, number
from lang import sentences, tr
from perception import system_audio

from .settings_kit import Card, Combo, Switch, page

PAGE = "陪看模式"
TALK = (("只在我说话时", 0), ("偶尔说一句", 90), ("正常", 45), ("话多一点", 25))
MIC = (("我一开口她就听", "auto"), ("按住语音键才听", "key"))
FREE = ("免费的 Key 不收钱，但 Google 会用你发过去的内容（画面、声音、对话）改进产品，也可能有人工查看。"
        "开了付费的 Key 不会。")
FREE_LIMIT = "免费额度一天只有 {day} 次、一分钟 {minute} 次，用完她会停下，不会扣钱。"
CONSENT = ("开始陪看后，下面这些会实时发给 Google：\n\n"
           "· 最前面那个窗口的画面，每隔几秒一张\n"
           "· 电脑正在播放的声音（可以关）\n"
           "· 你对她说的话（麦克风可以关）\n\n"
           "密码、网银、邮箱、无痕窗口和你屏蔽的窗口在前面时，画面和声音都不会发。\n\n"
           "费用：{cost}\n{free}\n\n"
           "平时不会自己开始：要你在右键菜单里点「开始陪看」，屏幕上会一直有提示。要打开吗？")


def free_limit() -> str:
    return tr(FREE_LIMIT, day=live_watch.FREE_PER_DAY, minute=live_watch.FREE_PER_MINUTE)


class LiveWatchTab(QWidget):
    def __init__(self, config_mgr, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self._loading = False
        outside, lay = page(PAGE)

        c = Card("陪看")
        c.note("她和你一起看：看得到画面，听得到影片的声音，用语音跟你聊，你随时可以插话。这一页的改动马上生效，不用点保存。")
        self.chk_enabled = Switch()
        self.chk_enabled.toggled.connect(self._on_enabled)
        self.row_enabled = c.row("使用陪看模式", self.chk_enabled, hint=" ")
        lay.addWidget(c)

        self.cards = []                         # shown once 陪看模式 is on
        c = Card("费用")
        self.cards.append(c)
        self.lbl_cost = c.note(" ")
        self.lbl_today = c.note(" ")
        c.note(FREE)
        limit = c.note(tr("{free}想省着用，把下面的「主动说话」改成「{rare}」。"
                          '以 <a style="color: #ff8fb5;" href="{url}">Google 的额度说明</a>为准。',
                          free=free_limit(), rare=tr(TALK[0][0]), url=live_watch.LIMIT_PAGE))
        limit.setOpenExternalLinks(True)
        price = c.note(tr('价格来自 <a style="color: #ff8fb5;" href="{url}">Google 官方价格页</a>'
                          "（2026 年 12 月 25 日查的），以 Google 的账单为准。", url=live_watch.PRICE_PAGE))
        price.setOpenExternalLinks(True)
        lay.addWidget(c)

        c = Card("时间上限")
        self.cards.append(c)
        self.sld_session, _ = c.slider("一次最多", 5, 120, tr("{} 分钟").format)
        self.sld_day, _ = c.slider("一天最多", 10, 480, tr("{} 分钟").format, hint="到了时间她会说一声，然后自己停。")
        lay.addWidget(c)

        c = Card("她能看到和听到什么")
        self.cards.append(c)
        c.note("只看最前面的窗口。密码、网银、邮箱、无痕窗口在前面时，画面和声音都不发（你按语音键说的话除外）。"
               "还想挡住别的窗口，加到「我的标签」的「不记录这些窗口」里。")
        self.chk_sound = Switch()
        self.row_sound = c.row("电脑正在播放的声音", self.chk_sound, hint="影片、游戏、直播的声音。听不到她自己说的话。")
        self.chk_mic = Switch()
        c.row("麦克风", self.chk_mic, hint="只在陪看时打开，只有你说的话会发出去。")
        self.combo_mic = Combo(*MIC)
        self.row_mic = c.row("什么时候听我说话", self.combo_mic, hint=" ")
        lay.addWidget(c)

        c = Card("她怎么说话")
        self.cards.append(c)
        self.combo_talk = Combo(*TALK)
        c.row("主动说话", self.combo_talk, hint="说得越多，费用越高。")
        self.combo_voice = Combo(*live_watch.VOICES)
        c.row("声音", self.combo_voice, hint="「和平时一样」用「声音」页里选的语音，会慢一两秒。下次开始陪看时生效。")
        lay.addWidget(c)
        lay.addStretch()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(outside)
        self.load()
        self.sld_session.valueChanged.connect(lambda v: self._save(live_watch_session_minutes=v))
        self.sld_day.valueChanged.connect(lambda v: self._save(live_watch_daily_minutes=v))
        self.chk_sound.toggled.connect(lambda on: self._save(live_watch_system_audio=on))
        self.chk_mic.toggled.connect(lambda on: self._save(live_watch_microphone=on))
        self.combo_mic.currentIndexChanged.connect(lambda _i: self._save(live_watch_mic_mode=self.combo_mic.currentData()))
        self.combo_talk.currentIndexChanged.connect(lambda _i: self._save(live_watch_talk_seconds=self.combo_talk.currentData()))
        self.combo_voice.currentIndexChanged.connect(lambda _i: self._save(live_watch_voice=self.combo_voice.currentData()))

    def load(self) -> None:
        cfg = self.config_mgr
        self._loading = True
        self.chk_enabled.setChecked(bool(cfg.get("live_watch_enabled", False)))
        limits = Limits(cfg)
        self.sld_session.setValue(round(limits.session / 60))
        self.sld_day.setValue(round(limits.day / 60))
        self.chk_sound.setChecked(bool(cfg.get("live_watch_system_audio", True)))
        self.chk_mic.setChecked(bool(cfg.get("live_watch_microphone", True)))
        self.combo_mic.setCurrentIndex(max(0, self.combo_mic.findData(cfg.get("live_watch_mic_mode", "auto"))))
        talk = number(cfg, "live_watch_talk_seconds", 0, 600, 45)
        self.combo_talk.setCurrentIndex(min(range(len(TALK)), key=lambda i: abs(TALK[i][1] - talk)))
        self.combo_voice.setCurrentIndex(max(0, self.combo_voice.findData(cfg.get("live_watch_voice", "Aoede"))))
        self._loading = False
        self._describe()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.load()                             # the provider or today's use may have changed

    def _save(self, **changed) -> None:
        if not self._loading:
            self.config_mgr.save(changed)
            self._describe()

    def _cost(self) -> str:
        low, high = live_watch.estimate(self.config_mgr)
        share = Limits(self.config_mgr).session / 3600
        return tr("按现在的设置，付费的 Key 大约每小时 {low:.2f}～{high:.2f} 美元，"
                  "一次 {minutes:.0f} 分钟大约 {low1:.2f}～{high1:.2f} 美元。",
                  low=low, high=high, minutes=share * 60, low1=low * share, high1=high * share)

    def _describe(self) -> None:
        cfg, book = self.config_mgr, DayBook()
        for c in self.cards:
            c.setVisible(bool(cfg.get("live_watch_enabled", False)))
        problem = live_watch.provider_problem(cfg)
        if problem:
            self.row_enabled.set_hint(tr(problem).rstrip("。") + ("" if tr(problem).endswith(".") else "。"), "#ffb86c")
        elif cfg.get("live_watch_enabled", False):
            self.row_enabled.set_hint("已打开。在她身上点右键，选「开始陪看」。")
        else:
            self.row_enabled.set_hint("现在关着，什么都不会发送。")
        self.lbl_cost.setText(sentences(self._cost(), tr("她说得越多越贵。")))
        self.lbl_today.setText(tr("今天已经陪看 {minutes:.0f} 分钟，按官方付费价大约 {money}。", minutes=book.seconds / 60, money=money(book.usd)))
        if not system_audio.supported():
            self.chk_sound.setEnabled(False)
            self.row_sound.set_hint("这个系统上听不到电脑播放的声音，只有 Windows 可以。")
        self.combo_mic.setEnabled(bool(cfg.get("live_watch_microphone", True)))
        key = str(cfg.get("voice_hotkey", "Ctrl+F1") or "Ctrl+F1")
        self.row_mic.set_hint(tr("外放时容易听错，戴耳机或改成按键更准。语音键是 {key}，也可以在她身上按住右键。", key=key))

    def _on_enabled(self, on: bool) -> None:
        if self._loading:
            return
        if on and not self._ask():
            self._loading = True
            self.chk_enabled.setChecked(False)
            self._loading = False
            return
        self._save(live_watch_enabled=on)

    def _ask(self, parent: Optional[QWidget] = None) -> bool:
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        return QMessageBox.question(parent or self, tr("打开陪看模式"), tr(CONSENT, cost=self._cost(), free=sentences(tr(FREE), free_limit())), yes | no, no) == yes
