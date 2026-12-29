"""设置中心 →「通用」→「更多选项」: what is rarely changed, each with its own control."""
from __future__ import annotations

from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from config_manager import DEFAULT_CONFIG
from lang import tr
from .settings_kit import Card, Combo, Switch, button, page

GRAVITY = (("正常重力：松手会落回地面", "normal"), ("反重力：拖到哪里就站在哪里", "anti"))
UPDATES = (("先问我，再下载安装", "download_prompt"), ("只告诉我一声", "notify_only"), ("自动下载并安装", "download_and_install"))


class OptionsDialog(QDialog):
    """exec() is true once saved; `changed` then holds the settings that were changed here."""

    def __init__(self, config_mgr, parent=None, now=None):
        """now: the settings as they stand on the pages; what does not fit them is not shown (and not touched)."""
        super().__init__(parent)
        self.config_mgr, self.changed, self.controls, self.rows = config_mgr, {}, {}, {}
        now = {**DEFAULT_CONFIG, **config_mgr.config, **(now or {})}
        self.setWindowTitle(tr("更多选项"))
        self.resize(780, 680)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        outside, lay = page("更多选项")
        whole.addWidget(outside, 1)

        c = Card("什么时候主动说话")
        self._add("comment_on_games", c, tr("玩游戏时"), Switch())
        self._add("comment_on_videos", c, tr("看视频和直播时"), Switch())
        self._add("comment_on_work", c, tr("工作、写代码时"), Switch())
        self._add("smart_talk_enabled", c, tr("看情况说话"), Switch(), tr("没有新鲜事就少说，你离开电脑就先不说。"))
        lay.addWidget(c)

        c = Card("她的动作")
        self._add("ai_intent_enabled", c, tr("让 AI 决定她看哪里、做什么动作"), Switch())
        self._slide("ai_idle_think_minutes", c, tr("没人理她时，隔多久想一次"), 2, 60, tr("{} 分钟"), show=now["ai_idle_think_enabled"])
        self._add("gravity_mode", c, tr("重力"), Combo(*GRAVITY), tr("右键菜单里也能改。"))
        self._add("roam_screens", c, tr("自己去别的屏幕逛逛"), Switch(), tr("接了几块屏幕时才有用。"))
        self._add("window_interaction_enabled", c, tr("站在窗口上、贴边偷看"), Switch(), show=now["dev_desktop_agent_enabled"])
        self._add("window_carry_enabled", c, tr("扛着窗口跑、推窗口"), Switch(), show=now["dev_desktop_agent_enabled"])
        lay.addWidget(c)

        c = Card("画面与气泡")
        self._slide("bubble_duration", c, tr("气泡停留"), 3, 60, tr("{} 秒"))
        self._slide("dynamic_fps", c, tr("动态立绘的帧率"), 8, 24, tr("{} 帧"))
        self._add("dynamic_low_memory_mode", c, tr("省内存"), Switch(), tr("关掉后动作更顺滑，多占一些内存。"))
        lay.addWidget(c)

        c = Card("陪看模式")
        self._slide("live_watch_frame_seconds", c, tr("隔多久看一眼画面"), 2, 30, tr("{} 秒"), tr("越短看得越连贯，也越贵。下次开始陪看时生效。"))
        self._slide("live_watch_away_minutes", c, tr("没有动静多久就停"), 5, 120, tr("{} 分钟"), tr("没碰键盘鼠标也没说话。停之前她会先问一声。"))
        self._add("live_watch_model", c, tr("实时模型"), QLineEdit())
        lay.addWidget(c)
        if not now["live_watch_enabled"]:
            c.hide()
            self.rows.update(dict.fromkeys(("live_watch_frame_seconds", "live_watch_away_minutes", "live_watch_model"), c))

        c = Card("网络与服务")
        self._add("auto_update_mode", c, tr("有新版本时"), Combo(*UPDATES))
        self._slide("api_timeout", c, tr("最多等 AI 多久"), 10, 180, tr("{} 秒"))
        self._add("token_budget_rmb", c, tr("每月预算（元）"), QLineEdit(), tr("只用来显示进度，超过了也不会停。"))
        self._add("token_price_currency", c, tr("自己填单价时用的货币"), Combo(("美元 USD", "USD"), ("人民币 CNY", "CNY")),
                  show=now["token_price_mode"] == "custom")
        self._add("gemini_tts_model", c, tr("Gemini 语音的模型"), QLineEdit(), show=now["tts_engine"] == "gemini_tts")
        self._add("hachimic_url", c, tr("HachiMic 的地址"), QLineEdit(), show=now["tts_engine"] == "hachimic")
        lay.addWidget(c)
        lay.addStretch()

        bottom = QWidget()
        bottom.setObjectName("Bottom")
        b = QHBoxLayout(bottom)
        b.setContentsMargins(28, 12, 28, 12)
        b.addWidget(button("恢复默认", self._defaults))
        b.addStretch()
        b.addWidget(button("取消", self.reject))
        self.btn_save = button("保存并立即生效", self.save, main=True)
        self.btn_save.setDefault(True)
        b.addWidget(self.btn_save)
        whole.addWidget(bottom)

        self.show_values(config_mgr.config)
        self._as_shown = self.values()

    def _add(self, key: str, card: Card, title: str, control, hint: str = "", show=True):
        self.controls[key], self.rows[key] = control, card.row(title, control, hint=hint)
        self.rows[key].setVisible(bool(show))

    def _slide(self, key: str, card: Card, title: str, low: int, high: int, unit: str, hint: str = "", show=True):
        self.controls[key], self.rows[key] = card.slider(title, low, high, unit.format, hint=hint)
        self.rows[key].setVisible(bool(show))

    def _defaults(self):
        self.show_values({k: v if self.rows[k].isHidden() else DEFAULT_CONFIG[k] for k, v in self.values().items()})

    def show_values(self, cfg):
        for key, c in self.controls.items():
            value = cfg.get(key, DEFAULT_CONFIG[key])
            if isinstance(c, Switch):
                c.setChecked(bool(value))
            elif isinstance(c, Combo):
                i = c.findData(value)
                if i < 0 and key == "token_price_currency":
                    i = c.findData("CNY" if str(value).upper() in ("CNY", "RMB") else "USD")
                c.setCurrentIndex(max(0, i))
            elif isinstance(c, QLineEdit):
                value = value or DEFAULT_CONFIG[key]
                c.setText(f"{value:g}" if isinstance(value, float) else str(value))
            else:
                try:
                    c.setValue(int(float(value)))
                except (TypeError, ValueError):
                    c.setValue(DEFAULT_CONFIG[key])

    def values(self) -> dict:
        out = {}
        for key, c in self.controls.items():
            out[key] = (c.isChecked() if isinstance(c, Switch) else c.currentData() if isinstance(c, Combo)
                        else c.text().strip() or DEFAULT_CONFIG[key] if isinstance(c, QLineEdit) else c.value())
        try:
            out["token_budget_rmb"] = float(out["token_budget_rmb"])
        except ValueError:
            out["token_budget_rmb"] = 0.0
        if not 0 < out["token_budget_rmb"] < float("inf"):
            out["token_budget_rmb"] = DEFAULT_CONFIG["token_budget_rmb"]
        return out

    def save(self):
        """Only what was changed here: a value set by hand outside a slider's range stays."""
        self.changed = {k: v for k, v in self.values().items() if v != self._as_shown[k]}
        if self.changed:
            self.config_mgr.save(self.changed)
        self.accept()
