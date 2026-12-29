"""设置中心 → 陪伴: the reminders, working and music, and the weekly summary."""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QLabel

from brain.reminders import DEFAULT_MINUTES, clock, minutes
from config_manager import DEFAULT_CONFIG
from lang import later, tr
from .settings_kit import Card, Combo, Switch, button, page

EVERY = (15, 20, 30, 40, 50, 60, 90, 120, 180)
BEDTIMES = [f"{h % 24:02d}:{m:02d}" for h in range(21, 27) for m in (0, 30)]
QUIET_FROM = [f"{h % 24:02d}:00" for h in range(20, 27)]
QUIET_TO = [f"{h:02d}:00" for h in range(5, 13)]
NEVER = ("不设", "")


def _choose(combo: Combo, value, title: str):
    """A value set by hand is offered as well."""
    if combo.findData(value) < 0:
        combo.addItem(title, value)
    combo.setCurrentIndex(combo.findData(value))


class CompanionPage:
    """`widget` for the stack; load() and values() like the pages of the settings window."""

    def __init__(self, title: str = "陪伴"):
        self.widget, lay = page(title)
        self.controls = {}
        c = Card("提醒")
        for kind, name, hint in (("water", later("喝水"), ""), ("sit", later("坐太久"), later("只算坐在电脑前的时间，离开 5 分钟以上就重新算。")),
                                 ("eyes", later("歇歇眼睛"), "")):
            every = Combo(*((tr("每 {n} 分钟", n=n), n) for n in EVERY))
            self._add(f"remind_{kind}_minutes", every)
            c.row(name, every, self._add(f"remind_{kind}", Switch()), hint=hint)
        at = self._add("remind_sleep_at", Combo(*((t, t) for t in BEDTIMES)))
        c.row("该睡觉了", at, self._add("remind_sleep", Switch()), hint="没睡的话隔半小时再说一次，一晚最多三次。")
        self._add("remind_quiet_from", Combo(NEVER, *((t, t) for t in QUIET_FROM)))
        self._add("remind_quiet_to", Combo(*((t, t) for t in QUIET_TO)))
        self.controls["remind_quiet_from"].currentIndexChanged.connect(self._fit)
        self._add("agent_watch_enabled", Switch()).toggled.connect(self._fit)
        c.row("安静时段", self.controls["remind_quiet_from"], QLabel(tr("到")), self.controls["remind_quiet_to"],
              hint="这段时间里只提醒睡觉。")
        c.row("定时提醒", QLabel(tr("直接跟她说")), hint="打字或语音都行：「20分钟后叫我关火」「每天早上8点提醒我吃药」「有哪些提醒」「取消提醒」。")
        c.note("玩游戏、全屏看视频或者不在电脑前时，她会等你忙完再说；你自己定的时间会准点叫。提醒不用 AI，不花额度。")
        lay.addWidget(c)

        c = Card("陪你干活、听歌")
        c.row("陪着编程助手干活", self.controls["agent_watch_enabled"],
              hint="Claude Code、Codex 或 Antigravity 干活时她也打开小电脑，做完了或者有话问你时叫你。只看它们有没有在忙，不上传。")
        c.row("说清楚进度和要你做什么", self._add("agent_watch_words", Switch()),
              hint="叫你时把做到第几步、结果和它问你的话写在气泡里。只在本机读，不念出来，也不记日志；旁边的人看得到气泡。")
        row = c.row("跟着音乐摇摆", self._add("music_sway_enabled", Switch()), hint="电脑放歌时她会跟着节拍晃。声音只在本机算节拍，不保存。要用动态立绘。")
        row.setVisible(sys.platform == "win32")
        c.row("摸她会有反应", self._add("touch_reactions_enabled", Switch()), hint="点她，或者用鼠标来回摸她，不同的地方反应不一样。不用 AI，不花额度。")
        lay.addWidget(c)

        c = Card("每周总结")
        c.row("每周一告诉我总结好了", self._add("weekly_notice", Switch()), hint="要先打开「我的标签」里的记录，全在这台电脑上算。")
        self.open_weekly = lambda: None         # the companion puts its own here
        c.row("这周过得怎么样", button("打开…", lambda: self.open_weekly()), hint="也可以右键她，选「专注模式」。专注计时也在那里。")
        lay.addWidget(c)
        lay.addStretch()

    def _add(self, key: str, control):
        self.controls[key] = control
        return control

    def _fit(self, *_):
        self.controls["remind_quiet_to"].setEnabled(bool(self.controls["remind_quiet_from"].currentData()))
        if "agent_watch_words" in self.controls:
            self.controls["agent_watch_words"].setEnabled(self.controls["agent_watch_enabled"].isChecked())

    def load(self, cfg):
        for kind in DEFAULT_MINUTES:
            n = minutes(cfg.get, kind)
            _choose(self.controls[f"remind_{kind}_minutes"], n, tr("每 {n} 分钟", n=n))
        for key, usual in (("remind_sleep_at", "23:30"), ("remind_quiet_from", "23:00"), ("remind_quiet_to", "08:00")):
            value = str(cfg.get(key, usual) or "")
            if clock(value) is None:
                value = "" if key == "remind_quiet_from" else usual
            _choose(self.controls[key], value, value)
        for key, control in self.controls.items():
            if isinstance(control, Switch):
                control.setChecked(bool(cfg.get(key, DEFAULT_CONFIG[key])))
        self._fit()

    def values(self) -> dict:
        return {k: c.isChecked() if isinstance(c, Switch) else c.currentData() for k, c in self.controls.items()}
