import json
import os
import shutil
import sys
import time
from PyQt6.QtWidgets import (
    QApplication, QWidget, QMainWindow, QStackedWidget, QListWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QSlider, QComboBox, QTextEdit, QTextBrowser, QFileDialog, QMessageBox, QScrollArea, QKeySequenceEdit, QProgressBar
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QObject, QEvent
from PyQt6.QtGui import QIcon, QTextCursor, QKeySequence

import antigravity_watch
from config_manager import ConfigManager
from ui.full_control_bar import HOLD_KEY_NAMES
from brain import chat_api, lm_studio, relationship
import lang
from lang import later, original, styled, tr
from log_manager import get_log_manager
from app_paths import ASSETS_DIR
from version import VERSION
from .hidpi import PictureLabel
from .img_utils import remove_white_background
from .cache_rows import CacheRows
from .lm_studio_rows import LmStudioRows
from .voice_model_row import VoiceModelRow
from .companion_page import CompanionPage
from .dynamic_pet_widget import resolve_idle_style
from .memory_dialog import EVERYTHING_CONSENT
from .relation_card import RelationCard
from .second_pet_settings import SecondPetCard
from .neighbour import NeighbourCard
from .settings_kit import SIDE, STYLE, Card, Combo, Switch, button, hint_label, page, TitleBar

DEFAULT_CATCHPHRASES = ("喵~", "喵？！", "哼~", "盯——")
LANGUAGE_HINT = "菜单、设置、她说的话、默认的音色和听你说话都会跟着换，自己改过的不动。还没翻译的窗口先显示中文。"

PERSONA_PRESETS = {
    "元气毒舌 (默认)": {
        "style": "元气毒舌",
        "desc": "活泼元气，笑容灿烂，嘴硬毒舌，一针见血嘲讽主人的菜操作与摸鱼行为。"
    },
    "傲娇大小姐": {
        "style": "傲娇大小姐",
        "desc": "高高在上又极度傲娇，明明很在乎主人却绝不承认，说话充满娇蛮大小姐范。"
    },
    "软萌治愈猫娘": {
        "style": "软萌治愈",
        "desc": "极度温柔软萌，遇到主人打游戏逆风或写代码报错会送上摸头安慰与元气加油。"
    },
    "高冷毒舌监工": {
        "style": "高冷监工",
        "desc": "冷峻严格的桌面监工，对任何怠惰和低级失误施以冷酷无情的犀利吐槽。"
    }
}

TTS_VOICES = [
    ("zh-CN-XiaoyiNeural", "晓伊 (活泼元气少女 / 经典傲娇 / 默认推荐)"),
    ("zh-TW-HsiaoChenNeural", "晓臻 (台湾软萌甜美 / 超自然不生硬)"),
    ("zh-CN-XiaoxiaoNeural", "晓晓 (知性温柔清澈)"),
    ("zh-TW-HsiaoYuNeural", "晓雨 (台湾柔和少女)"),
    ("zh-CN-liaoning-XiaobeiNeural", "晓北 (东北幽默萌妹)"),
    ("zh-CN-shaanxi-XiaoniNeural", "晓妮 (陕西可爱方言妹)"),
    ("zh-HK-HiuMaanNeural", "晓曼 (粤语甜美少女)"),
    ("zh-CN-YunxiNeural", "云希 (温润清爽少年)"),
    ("zh-CN-YunjianNeural", "云健 (元气活力正太)"),
    ("ja-JP-NanamiNeural", "七海 Nanami (日系萌系二次元少女)"),
    ("ja-JP-KeitaNeural", "圭太 Keita (日系温和男声)"),
    ("en-US-AnaNeural", "Ana (美式英语，活泼可爱的小女孩)"),
    ("en-US-AvaNeural", "Ava (美式英语，自然亲切)"),
    ("en-US-EmmaNeural", "Emma (美式英语，开朗)"),
    ("en-GB-MaisieNeural", "Maisie (英式英语，小女孩)"),
    ("en-US-AndrewNeural", "Andrew (美式英语，温和男声)"),
    ("custom", "自定义 (在下方输入 Edge-TTS 音色代码)")
]

GEMINI_TTS_VOICES = [
    ("Aoede", "Aoede (傲娇/萌系少女音 · 官方推荐匹配哈Gemi)"),
    ("Kore", "Kore (知性温柔清澈少女)"),
    ("Puck", "Puck (元气活力少年/正太)"),
    ("Fenrir", "Fenrir (沉稳磁性男声)"),
    ("Charon", "Charon (冷静克制男声)"),
]


class _NoWheelFilter(QObject):
    """Prevents mouse-wheel scrolling from accidentally changing sliders/combos/spinboxes and forwards scroll to parent QScrollArea."""
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            parent = obj.parent()
            while parent is not None:
                if isinstance(parent, QScrollArea):
                    QApplication.sendEvent(parent.viewport(), event)
                    break
                parent = parent.parent()
            return True
        return super().eventFilter(obj, event)


AGY_PAGE = "https://antigravity.google/docs/getting-started/?tab=cli"        # its command line tool is installed on its own


class SettingsWindow(QMainWindow):
    """Only what people really change. The rest is in options_dialog.py:
    saving writes just the values that were changed here, so what was set by hand there stays."""
    settings_applied = pyqtSignal()
    appearance_preview = pyqtSignal(int, int, int)
    _models_fetched = pyqtSignal(list, str, bool, str)     # models, error, silent, provider
    _balance_fetched = pyqtSignal(bool, str)
    _price_found = pyqtSignal()
    open_full_control_requested = pyqtSignal()

    def __init__(self, parent=None, is_dynamic: bool = None):
        super().__init__(parent)
        self.config_mgr = ConfigManager()
        self.logger = get_log_manager()
        self.outfit_cards = {}
        self._agy_models = []                   # what `agy models` said, once asked
        self._hachimic_voices = [("kimi", "预设音色1-哈基米 (kimi)")]
        self._custom_capture_rect = []
        self._dev_disclaimer_accepted = False
        self._as_loaded = {}
        self._starts_as_loaded = ()
        self._is_loading = False
        self._models, self._place = {}, ""      # the model last used with each provider or address; the one shown
        self._asking = False
        self._chosen, self._retired = lang.current(), []

        self.setWindowTitle(tr("哈Gemi · 设置中心 {version}", version=VERSION))
        self.setMinimumSize(860, 600)
        self.resize(1000, 720)
        icon_path = os.path.join(ASSETS_DIR, "app_icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self._init_ui()
        TitleBar(self, SIDE)
        self._models_fetched.connect(self._on_models_fetched)
        self._balance_fetched.connect(self._on_balance_fetched)
        self._price_found.connect(self._show_price)
        self._no_wheel_filter = _NoWheelFilter(self)
        self._watch_wheel()
        self._load_values()
        self.logger.log_added.connect(self._append_log)

    def _watch_wheel(self):
        for w in self.findChildren((QSlider, QComboBox)):
            w.installEventFilter(self._no_wheel_filter)

    # ==========================
    # Frame
    # ==========================
    def _init_ui(self):
        self.setStyleSheet(styled(STYLE))
        central = QWidget()
        self.setCentralWidget(central)
        across = QHBoxLayout(central)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(0)

        side = QWidget()
        side.setObjectName("Side")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(168 if original() else 186)
        s = QVBoxLayout(side)
        s.setContentsMargins(0, 8, 0, 14)
        self.nav = QListWidget()
        self.nav.setObjectName("Nav")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        s.addWidget(self.nav)
        lbl = hint_label(str(VERSION))
        lbl.setContentsMargins(20, 0, 0, 0)
        s.addWidget(lbl)
        across.addWidget(side)

        right = QVBoxLayout()
        right.setSpacing(0)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        bottom = QWidget()
        bottom.setObjectName("Bottom")
        bottom.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        b = QHBoxLayout(bottom)
        b.setContentsMargins(28, 12, 28, 12)
        self.lbl_saved = hint_label("改完点保存才会生效。")
        b.addWidget(self.lbl_saved, 1)
        self.btn_save = button("保存并立即生效", self.save_and_apply, main=True)
        b.addWidget(self.btn_save)
        right.addWidget(bottom)
        across.addLayout(right, 1)

        from .live_watch_tab import LiveWatchTab
        from .tags_tab import TagsTab
        self.tab_tags = TagsTab(self.config_mgr)
        self.page_companion = CompanionPage()
        self.tab_live = LiveWatchTab(self.config_mgr)
        for title, build in ((later("AI 模型"), self._build_model_page), (later("说话与互动"), self._build_company_page),
                             (later("陪伴"), lambda _title: self.page_companion.widget), (later("陪看模式"), lambda _title: self.tab_live),
                             (later("外观"), self._build_look_page), (later("声音"), self._build_voice_page),
                             (later("人设"), self._build_persona_page), (later("我的标签"), lambda _title: self.tab_tags),
                             (later("通用"), self._build_general_page), (later("日志"), self._build_logs_page)):
            self.stack.addWidget(build(title))
            self.nav.addItem(tr(title))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    def open_update_dialog(self):
        from .update_dialog import UpdateDialog
        UpdateDialog(parent=self).exec()

    def open_feedback_dialog(self):
        from .feedback_dialog import FeedbackDialog
        FeedbackDialog(parent=self, is_dynamic=self.is_dynamic).exec()

    # ==========================
    # AI 模型
    # ==========================
    def _build_model_page(self, title):
        outside, lay = page(title)
        c = Card("接口")
        self.combo_provider = Combo(("Google Gemini（AI Studio）", "gemini"), ("Antigravity 会员（不用 Key）", "antigravity"),
                                    ("Google Cloud Vertex AI", "vertex"), ("OpenRouter / OpenAI 兼容接口", "openai_compatible"))
        self.combo_provider.currentIndexChanged.connect(self._on_provider_changed)
        self.row_provider = c.row("用哪家的 AI", self.combo_provider)
        self.input_api_url = QLineEdit()
        self.input_api_url.setPlaceholderText(tr("https://openrouter.ai/api/v1 或中转站地址"))
        self.row_api_url = c.row("接口地址", self.input_api_url)
        self.row_api_known = c.row("常用地址", button("OpenAI 官方", self._use_openai), button("本机 LM Studio", self._use_lm_studio),
                                   button("本机 Ollama", self._use_ollama), hint="Key 要和地址是同一家的，本机的不用填。")
        self.input_api_url.textChanged.connect(lambda _t: self._on_address_changed())

        self.input_vertex_project = QLineEdit()
        self.input_vertex_project.setPlaceholderText(tr("留空时从密钥文件或 gcloud 读取"))
        self.combo_vertex_loc = Combo(*((r, r) for r in ("global", "us-central1", "us-east4", "us-west1", "asia-southeast1",
                                                         "asia-northeast1", "europe-west2", "europe-west4")))
        self.combo_vertex_loc.setEditable(True)
        self.input_vertex_creds = QLineEdit()
        self.input_vertex_creds.setPlaceholderText(tr("service-account.json；登录过 gcloud 可留空"))
        self.rows_vertex = [
            c.row("GCP 项目 ID", self.input_vertex_project),
            c.row("区域", self.combo_vertex_loc, hint="推荐 global，不容易被限流。"),
            c.row("服务账号密钥文件", self.input_vertex_creds, button("选择…", self._browse_vertex_creds),
                  hint="账号需要有 Vertex AI User 权限。")]

        self.input_key = QLineEdit()
        self.input_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.btn_show_key = button("显示", self._toggle_key_visibility)
        self.row_key = c.row("API Key", self.input_key, self.btn_show_key, hint="只保存在这台电脑上。")
        self.input_agy_path = QLineEdit()
        self.input_agy_path.setPlaceholderText(tr("agy.exe 的位置"))
        self.row_agy_path = c.row("Antigravity 命令行", button("去官网下载", lambda: self._open_url(AGY_PAGE), AGY_PAGE),
                                  self.input_agy_path, button("选择…", self._browse_agy_cli),
                                  hint="没找到 agy。按官网的步骤装好再回到这里；已经装了就指给我看。")

        self.combo_model = Combo()
        self.combo_model.setEditable(True)
        self._price_timer = QTimer(self)
        self._price_timer.setSingleShot(True)
        self._price_timer.setInterval(500)
        self._price_timer.timeout.connect(self._look_up_price)
        self.combo_model.currentTextChanged.connect(lambda _t: self._on_price_source())
        self.btn_refresh_models = button("刷新", lambda: self._refresh_models_async(silent=False), "拉取这个账号现在能用的模型")
        c.row("模型", self.combo_model, self.btn_refresh_models, hint="列表里没有的，直接输入名字。")
        self.lms = LmStudioRows(c, lambda: self.input_api_url.text().strip(), lambda: self.combo_model.currentText().strip(),
                                lambda: str(self.config_mgr.get("model", "") or ""), self._open_url, self)
        self.chk_agy_quick = Switch()
        self.row_agy_quick = c.row("回话更快", self.chk_agy_quick, hint="说话前少想一点，大约快一倍，也更省额度。")
        self.chk_web_search = Switch()
        self.row_web_search = c.row("联网搜索", self.chk_web_search, hint="说「搜一下…」就去查，拿不准的也会查，每天学一次新梗。不带截图和记忆。")
        c.row("试一下能不能用", button("测试连接", self._test_api_connection))
        lay.addWidget(c)

        c = Card("用量")
        self.combo_token_scope = Combo(("今天", "day"), ("本月", "month"), ("全部", "total"))
        self.combo_token_scope.currentIndexChanged.connect(lambda _: self._refresh_token_stats_label())
        self.combo_token_scope.setFixedWidth(100 if original() else 130)
        self.row_usage = c.row("", self._pushed_right(self.combo_token_scope))
        self.progress_budget = QProgressBar()
        self.progress_budget.setRange(0, 1000)
        self.progress_budget.setTextVisible(False)
        self.lbl_budget = hint_label()
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(self.progress_budget)
        col.addWidget(self.lbl_budget)
        c.wide(col)
        self.combo_price_mode = Combo(("自动参考价", "auto"), ("自己填", "custom"))
        self.combo_price_mode.currentIndexChanged.connect(lambda _: self._on_price_source())
        self.input_price_in, self.input_price_out = QLineEdit(), QLineEdit()
        self.input_price_in.setToolTip(tr("输入的单价"))
        self.input_price_out.setToolTip(tr("输出的单价"))
        self.row_price = c.row("单价", self.combo_price_mode, self.input_price_in, self.input_price_out)
        self.lbl_api_balance = hint_label("还没有查")
        self.btn_check_balance = button("查询", self._check_balance_async)
        self.row_balance = c.row("账户余额", self.lbl_api_balance, self.btn_check_balance)
        c.note("费用是估算，以平台账单为准。")
        lay.addWidget(c)
        self.cache = CacheRows(self.config_mgr, self._agy_binary, self)
        lay.addWidget(self.cache.card)
        lay.addStretch()
        return outside

    @staticmethod
    def _pushed_right(w):
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(w)
        return h

    # ==========================
    # 说话与互动
    # ==========================
    def _build_company_page(self, title):
        outside, lay = page(title)
        c = Card("什么时候说话")
        self.chk_auto = Switch()
        c.row("自动感知", self.chk_auto, hint="她会不时看一眼屏幕，有感想就说。关掉后只在你叫她时说。")
        self.slider_cooldown, self.row_cooldown = c.slider("两次之间至少隔", 15, 120, lambda v: tr("{v} 秒", v=v))
        self.chk_auto.toggled.connect(self.row_cooldown.setVisible)
        self.combo_capture_mode = Combo(("主屏幕", "primary"), ("所有屏幕", "all_screens"), ("第二块屏幕", "monitor_2"),
                                        ("只看当前窗口", "active_window"), ("自己框一块区域", "custom_region"))
        self.combo_capture_mode.currentIndexChanged.connect(lambda _: self._show_region())
        c.row("她能看到", self.combo_capture_mode, hint="登录、密码、银行、邮箱这类窗口她不看，截图里也会涂掉。")
        self.row_region = c.row("框选的区域", button("重新框选…", self._open_region_selector))
        self.key_picture = QKeySequenceEdit()
        self.key_picture.setMaximumSequenceLength(1)
        self.key_picture.setClearButtonEnabled(True)
        c.row("定住画面问她", self.key_picture,
              button("恢复", lambda: self.key_picture.setKeySequence(QKeySequence("Ctrl+Alt+S")), "恢复成 Ctrl+Alt+S"),
              hint="框一块问她，或让她改图；全屏时不框也行。改图除了 Antigravity 都要另外付费。")
        lay.addWidget(c)

        c = Card("在桌面上活动")
        self.chk_walk_enabled, self.chk_jetpack_enabled, self.chk_ai_idle_think = Switch(), Switch(), Switch()
        self.rows_dynamic = [
            c.row("走来走去", self.chk_walk_enabled),
            c.row("背着喷气背包飞", self.chk_jetpack_enabled, hint="想让她停在半空，右键「快捷开关」里打开「反重力」。"),
            c.row("没人理她时自己找事做", self.chk_ai_idle_think, hint="会多发少量纯文字请求。")]
        self.card_moves = c
        lay.addWidget(c)

        c = Card("记忆")
        self.chk_memory, self._memory_agreed = Switch(), False
        self.chk_memory.clicked.connect(self._on_memory)
        self.row_memory = c.row("让她记事", button("她记得的事…", self._show_long_memory), button("说明…", self._explain_memory), self.chk_memory,
                                hint="聊过的、屏幕上看到的、你告诉她的个人信息都会记，保存在这台电脑上，随时可以查看和删除。")
        lay.addWidget(c)

        c = Card("帮你动手（实验功能）")
        self.chk_dev_agent_enabled = Switch()
        self.chk_dev_agent_enabled.toggled.connect(self._on_dev_agent_toggled)
        c.row("允许她操作电脑", button("她能做什么…", self._show_dev_disclaimer_readonly), self.chk_dev_agent_enabled,
              hint="点开视频、发弹幕、打开桌面图标、调音量等。")
        self.combo_dev_permission = Combo(("只看不点：圈出位置就好", "observe_only"), ("每次都先问我", "confirm_each"),
                                          ("倒数 3 秒自动点，可以取消", "trusted_auto"))
        self.row_permission = c.row("要点的时候", self.combo_dev_permission, hint="发弹幕、不熟悉的软件和脚本总是先问你。")
        self.chk_full_control = Switch()
        self.chk_full_control.toggled.connect(lambda _: self._sync_dev_agent_controls())
        self.row_full_control = c.row("允许全程操控", button("打开控制条…", self._open_full_control), self.chk_full_control,
                                      hint="开启独立的多步自主操控模式，带顶部悬浮「立即停止」按钮；动鼠标或按 Esc 也能随时急停。")
        self.combo_control_engine = Combo(("自动：有 Antigravity 就用它，没有就用 Live", "auto"), ("Hydrogen（经 Antigravity）", "hydrogen"),
                                          ("Gemini Live API（用你的 Gemini Key）", "live"), ("常规模型（「AI 模型」里选的）", "regular"))
        self.combo_control_key = Combo(*((name, key) for key, name in HOLD_KEY_NAMES.items()), ("不用", ""))
        self.combo_control_memory = Combo(("不带，最快", "none"), ("只带最近的对话", "recent"), ("只带长期记忆", "long"), ("两样都带", "both"))
        self.rows_full_control = [
            c.row("操控用的引擎", self.combo_control_engine, hint="选的那个用不了时会改用常规模型，并在控制条上说明。"),
            c.row("按住说话", self.combo_control_key, hint="控制条开着时按住说话，松开就发送。只支持 Windows。"),
            c.row("操控时带上记忆", self.combo_control_memory, hint="带上后她听得懂“上次说的那个”，但会慢一点；内容会发给操控用的引擎。")]
        self.chk_window_play = Switch()
        self.row_window_play = c.row("和窗口玩", self.chk_window_play, hint="站在窗口上、扛着窗口跑。右键「互动」能放回原位。")
        self.input_code_folder = QLineEdit()
        self.input_code_folder.setReadOnly(True)
        self.input_code_folder.setPlaceholderText(tr("没有选"))
        self.row_code = c.row("让她锐评的代码文件夹", self.input_code_folder, button("选择…", self._choose_code_folder),
                              button("清除", self.input_code_folder.clear), hint="她看的那段代码会发给你选的 AI。")
        lay.addWidget(c)
        lay.addStretch()
        return outside

    # ==========================
    # 外观
    # ==========================
    def _build_look_page(self, title):
        outside, lay = page(title)
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(80)
        self._preview_timer.timeout.connect(self._emit_appearance_preview)

        c = Card("形象")
        self.combo_look = Combo(("动态 WebP 立绘", "dynamic/classic"),
                                ("Live2D 实时（换装、调色、新动作）", "dynamic/live2d_rt"), ("经典静态立绘", "static"))
        self.combo_look.currentIndexChanged.connect(lambda _: self._sync_look())
        c.row("立绘", self.combo_look, hint="只想听声音？右键任务栏的小图标，点「只听声音」。")
        self.slider_height, _row = c.slider("大小", 80, 600, lambda v: f"{v} px")
        lay.addWidget(c)

        self.card_second = SecondPetCard(self.config_mgr)
        lay.addWidget(self.card_second)
        self.card_neighbour = NeighbourCard()
        lay.addWidget(self.card_neighbour)
        self.card_neighbour.setVisible(sys.platform == "win32")

        c = Card("气泡")
        self.chk_quick_replies = Switch()
        c.row("快捷回复", self.chk_quick_replies, hint="给出两三句现成的回话，点一下就能接着聊。")
        self.slider_bubble_scale, _row = c.slider("气泡大小", 50, 250, lambda v: f"{v}%")
        self.slider_bubble_font, _row = c.slider("文字大小", 7, 28, lambda v: f"{v} pt")
        for s in (self.slider_height, self.slider_bubble_scale, self.slider_bubble_font):
            s.valueChanged.connect(lambda _v: self._schedule_appearance_preview())
        lay.addWidget(c)

        c = self.card_outfits = Card("静态立绘的图片")
        across = QHBoxLayout()
        across.setSpacing(14)
        for key, name, default_fn, tip in (
                ("confident", later("自信傲娇"), "avatar_standing.png", later("平时的样子")),
                ("curious", later("呆萌疑惑"), "avatar_bust.png", later("盯着你、感到疑惑时")),
                ("shocked", later("抱头震惊"), "avatar_shocked.png", later("离谱、反转、抓狂时")),
                ("relieved", later("害羞擦汗"), "avatar_relieved.png", later("无语、长吁短叹时"))):
            col = QVBoxLayout()
            col.setSpacing(6)
            pic = PictureLabel()
            pic.setFixedHeight(150)
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pic.setStyleSheet("background-color: #161126; border-radius: 8px;")
            lbl = QLabel(tr(name))
            col.addWidget(pic)
            col.addWidget(lbl)
            col.addWidget(hint_label(tip))
            h = QHBoxLayout()
            h.setSpacing(6)
            h.addWidget(button("更换…", lambda k=key: self._upload_avatar(k)))
            h.addWidget(button("恢复", lambda k=key, fn=default_fn: self._reset_avatar(k, fn)))
            h.addStretch()
            col.addLayout(h)
            across.addLayout(col, 1)
            self.outfit_cards[key] = {"label_prev": pic, "filename": default_fn, "default_fn": default_fn}
        c.wide(across)
        c.note("支持 PNG、JPG、WebP，白色背景可以自动去掉。")
        lay.addWidget(c)
        lay.addStretch()
        return outside

    @property
    def is_dynamic(self) -> bool:
        return self.combo_look.currentData() != "static"

    # ==========================
    # 声音
    # ==========================
    def _build_voice_page(self, title):
        outside, lay = page(title)
        c = Card("她的声音")
        self.chk_tts = Switch()
        c.row("读出来", button("试听", self._test_voice), self.chk_tts)
        self.combo_tts_engine = Combo(("Edge-TTS（免费，不用设置）", "edge_tts"), ("Gemini TTS（用你的 Gemini Key）", "gemini_tts"),
                                      ("HachiMic 哈基麦（本机，免费）", "hachimic"),
                                      ("自定义（若娜瓦、CosyVoice、GPT-SoVITS…）", "openai_tts"))
        self.combo_tts_engine.currentIndexChanged.connect(self._on_tts_engine_changed)
        self.row_engine = c.row("语音引擎", self.combo_tts_engine)
        self.chk_tts.toggled.connect(self._show_voice_rows)
        self.row_service = c.row("本机语音服务", button("选择文件夹…", self._browse_service), button("打开网页", self._open_service),
                                 button("启动", self._launch_service))
        self.input_tts_url = QLineEdit()
        self.input_tts_url.setPlaceholderText("http://127.0.0.1:9880/v1/audio/speech")
        self.input_tts_key = QLineEdit()
        self.input_tts_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_tts_key.setPlaceholderText(tr("本机服务一般留空"))
        self.input_tts_model = QLineEdit()
        self.input_tts_model.setPlaceholderText(tr("可以留空，例如 tts-1、cosyvoice"))
        self.rows_custom_tts = [c.row("接口地址", self.input_tts_url), c.row("接口 Key", self.input_tts_key),
                                c.row("模型或音色", self.input_tts_model)]
        self.combo_voice = Combo()
        self.combo_voice.currentIndexChanged.connect(self._on_voice_changed)
        self.btn_refresh_hachimic = button("刷新", self._refresh_hachimic_voices, "读取 HachiMic 里复刻好的音色")
        self.row_voice = c.row("音色", self.combo_voice, self.btn_refresh_hachimic)
        self.input_custom_voice = QLineEdit()
        self.input_custom_voice.setPlaceholderText(tr("例如 ja-JP-NanamiNeural"))
        self.row_custom_voice = c.row("音色代码", self.input_custom_voice)
        self.slider_rate, row1 = c.slider("语速", -30, 50, lambda v: f"{v:+d}%")
        self.slider_pitch, row2 = c.slider("音高", -20, 30, lambda v: f"{v:+d}Hz")
        self.rows_edge = [row1, row2]
        self.slider_volume, _ = c.slider("音量", 0, 100, lambda v: f"{v}%")
        lay.addWidget(c)

        c = Card("对她说话")
        self.combo_asr_provider = Combo(("本机识别（SenseVoice）", "local_asr"), ("Gemini 听写（用你的 Gemini Key）", "gemini_audio"),
                                        ("腾讯云一句话识别", "tencent"))
        self.combo_asr_provider.currentIndexChanged.connect(lambda _: self._sync_asr())
        c.row("语音识别", self.combo_asr_provider, hint="本机识别时声音不出电脑，要先下载模型。")
        self.voice_model = VoiceModelRow(c, self._open_url, self)
        self.combo_asr_language = Combo(("只认中文，写成简体", "zh"), ("只认英语", "en"), ("只认日语", "ja"),
                                        ("自动判断（会说英文时选）", "auto"))
        c.row("识别语言", self.combo_asr_language, hint="自动判断时，短句子有时会被当成日文或写成繁体。")
        self.key_voice_hotkey = QKeySequenceEdit()
        self.key_voice_hotkey.setMaximumSequenceLength(1)
        c.row("快捷键", self.key_voice_hotkey,
              button("恢复", lambda: self.key_voice_hotkey.setKeySequence(QKeySequence("Ctrl+F1")), "恢复成 Ctrl+F1"),
              hint="点一下输入框再按键。也可以在她身上按住右键说话。")
        self.input_tencent_secret_id = QLineEdit()
        self.input_tencent_secret_key = QLineEdit()
        self.input_tencent_secret_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.rows_tencent = [
            c.row("SecretId", self.input_tencent_secret_id),
            c.row("SecretKey", self.input_tencent_secret_key),
            c.row("还没有密钥？", button("打开腾讯云控制台", lambda: self._open_url("https://console.cloud.tencent.com/cam/capi")))]
        lay.addWidget(c)
        lay.addStretch()
        return outside

    # ==========================
    # 人设
    # ==========================
    def _build_persona_page(self, title):
        outside, lay = page(title)
        c = Card("性格")
        self.input_name = QLineEdit()
        self.input_name.setPlaceholderText(lang.info().pet_name)
        c.row("名字", self.input_name)
        self.combo_persona = Combo(*((k, k) for k in PERSONA_PRESETS))
        self.combo_persona.currentIndexChanged.connect(lambda _i: self._on_persona_preset_changed(self.combo_persona.currentData()))
        self.row_persona = c.row("性格预设", self.combo_persona)
        self.input_catchphrases = QLineEdit()
        self.input_catchphrases.setPlaceholderText(next(iter(lang.info().catchphrases.values())))
        c.row("口癖", self.input_catchphrases, hint="用逗号分开。")
        lay.addWidget(c)
        self.card_relation = RelationCard()
        lay.addWidget(self.card_relation)

        c = Card("完全自己写")
        self.txt_custom_prompt = QTextEdit()
        self.txt_custom_prompt.setMinimumHeight(190)
        self.txt_custom_prompt.setPlaceholderText(tr("留空就用上面的性格，加上她跟你相处中慢慢养成的样子。填了就完全按这里写的来。"))
        col = QVBoxLayout()
        col.setSpacing(10)
        col.addWidget(self.txt_custom_prompt)
        col.addLayout(self._pushed_right(button("清空，用回默认", self.txt_custom_prompt.clear)))
        c.wide(col)
        lay.addWidget(c)
        lay.addStretch()
        return outside

    # ==========================
    # 通用
    # ==========================
    def _build_general_page(self, title):
        outside, lay = page(title)
        c = Card("语言 / Language")
        self.combo_language = Combo(*((language.name, code) for code, language in lang.LANGUAGES.items()))
        self.combo_language.currentIndexChanged.connect(lambda _i: self._on_language_changed())
        self.row_language = c.row("界面和她说的话", self.combo_language, hint=LANGUAGE_HINT)
        lay.addWidget(c)

        c = Card("启动")
        self.chk_autostart, self.chk_with_antigravity = Switch(), Switch()
        c.row("开机时启动", self.chk_autostart)
        c.row("跟着 Antigravity 启动", self.chk_with_antigravity,
              hint="关闭 Antigravity 不会关掉她。").setVisible(sys.platform == "win32")
        lay.addWidget(c)

        c = Card("更新与反馈")
        self.chk_auto_update = Switch()
        c.row("启动时检查新版本", button("现在检查", self.open_update_dialog), self.chk_auto_update)
        c.row("反馈与交流群", button("打开…", self.open_feedback_dialog), hint="QQ 群、邮箱和 GitHub。")
        lay.addWidget(c)

        c = Card("更多选项")
        c.row("不常用的选项", button("打开…", self._open_more_options), hint="哪些场合主动说话、重力、帧率、每月预算等。")
        lay.addWidget(c)
        lay.addStretch()
        return outside

    def _open_more_options(self):
        from .options_dialog import OptionsDialog
        self.config_mgr.take_edits()
        d = OptionsDialog(self.config_mgr, self, self._values())
        for w in d.findChildren((QSlider, QComboBox)):
            w.installEventFilter(self._no_wheel_filter)
        if not d.exec() or not d.changed:
            return
        # What is changed on the pages and not saved yet stays as it is
        both = ("window_interaction_enabled", "window_carry_enabled")
        if any(k in d.changed for k in both):
            self.chk_window_play.setChecked(any(self.config_mgr.get(k, False) for k in both))
            self._as_loaded.update({k: self._values()[k] for k in both})
        self.settings_applied.emit()
        self._sync_look()
        self._show_price()
        self._refresh_token_stats_label()
        self.logger.info("用户在「更多选项」里改了设置，已经生效。")

    # ==========================
    # 日志
    # ==========================
    def _build_logs_page(self, title):
        outside = QWidget()
        lay = QVBoxLayout(outside)
        lay.setContentsMargins(28, 22, 28, 22)
        lay.setSpacing(14)
        h = QHBoxLayout()
        lbl = QLabel(tr(title))
        lbl.setObjectName("PageTitle")
        h.addWidget(lbl)
        h.addStretch()
        h.addWidget(button("打开日志文件", self._open_log_file))
        h.addWidget(button("清空", self._clear_logs))
        lay.addLayout(h)
        self.log_browser = QTextBrowser()
        self.log_browser.setStyleSheet("font-family: Consolas, 'Microsoft YaHei'; font-size: 12px;")
        lay.addWidget(self.log_browser)
        return outside

    # ==========================
    # What is shown
    # ==========================
    def _sync_look(self):
        """Rows that only make sense with the chosen kind of drawing."""
        dyn = self.is_dynamic
        self.card_outfits.setVisible(not dyn)
        self.card_moves.setVisible(dyn)
        self.rows_dynamic[2].setVisible(bool(self.config_mgr.get("ai_intent_enabled", True)))
        self._sync_dev_agent_controls()

    def _sync_dev_agent_controls(self):
        on = self.chk_dev_agent_enabled.isChecked()
        self.row_permission.setVisible(on)
        control = on and sys.platform == "win32"     # its mouse and keyboard are only made for Windows
        self.row_full_control.setVisible(control)
        for r in self.rows_full_control:
            r.setVisible(control and self.chk_full_control.isChecked())
        self.row_window_play.setVisible(on and self.is_dynamic)
        self.row_code.setVisible(on and bool(self.config_mgr.get("code_ideas_enabled", False)))

    def _sync_asr(self):
        self.voice_model.set_visible(self.combo_asr_provider.currentData() == "local_asr")
        for r in self.rows_tencent:
            r.setVisible(self.combo_asr_provider.currentData() == "tencent")
        if self.input_tencent_secret_id.text().strip() and self.input_tencent_secret_key.text().strip():
            self.rows_tencent[-1].hide()        # 还没有密钥？

    def _show_region(self):
        self.row_region.setVisible(self.combo_capture_mode.currentData() == "custom_region")
        r = self._custom_capture_rect
        self.row_region.set_hint(tr("{w} × {h}，左上角在 {x}, {y}", w=r[2], h=r[3], x=r[0], y=r[1]) if isinstance(r, list) and len(r) == 4 else "还没有框。")

    # ==========================
    # Loading
    # ==========================
    def _load_values(self):
        self._is_loading = True
        try:
            self._load(self.config_mgr.config)
        finally:
            self._is_loading = False
        self._as_loaded = self._values()
        self._starts_as_loaded = self._starts()

    @staticmethod
    def _pick(combo, value, default: int = 0):
        i = combo.findData(value)
        combo.setCurrentIndex(i if i >= 0 else default)

    @staticmethod
    def _number(value, default: int) -> int:
        """12 from 12, "12", "+12%" or "+12Hz"."""
        try:
            return int(float(str(value).replace("%", "").replace("Hz", "")))
        except ValueError:
            return default

    def _load(self, cfg):
        # AI
        self.input_agy_path.setText(cfg.get("antigravity_cli_path", ""))
        self.combo_provider.blockSignals(True)
        self._pick(self.combo_provider, cfg.get("api_provider", "gemini"))
        self.combo_provider.blockSignals(False)
        self.input_api_url.setText(cfg.get("custom_api_url", "https://openrouter.ai/api/v1"))
        self.input_vertex_project.setText(cfg.get("vertex_project_id", ""))
        self.combo_vertex_loc.setCurrentText(cfg.get("vertex_location", "global"))
        self.input_vertex_creds.setText(cfg.get("vertex_credentials_file", ""))
        self._on_provider_changed()
        self._models, self._place = dict(cfg.get("models_by_provider") or {}), self._model_place()
        self.input_key.setText(cfg.get("api_key", ""))
        self.combo_model.setCurrentText(cfg.get("model", "gemini-3.8-flash"))
        if cfg.get("api_key", "").strip() and self.combo_provider.currentData() != "antigravity":
            QTimer.singleShot(300, lambda: self._refresh_models_async(silent=True))
        self.chk_agy_quick.setChecked(bool(cfg.get("antigravity_quick", True)))
        self.chk_web_search.setChecked(bool(cfg.get("web_search_enabled", True)))
        self.lms.chk_auto.setChecked(bool(cfg.get("lm_studio_autoload", False)))
        self._pick(self.combo_price_mode, cfg.get("token_price_mode", "auto"))
        self.input_price_in.setText(f"{cfg.get('token_custom_input_price', 0.15)}")
        self.input_price_out.setText(f"{cfg.get('token_custom_output_price', 0.60)}")
        self._show_price()
        self._refresh_token_stats_label()

        # Talking
        self.chk_auto.setChecked(bool(cfg.get("auto_mode", True)))
        self.slider_cooldown.setValue(self._number(cfg.get("cooldown_seconds", 45), 45))
        self.row_cooldown.setVisible(self.chk_auto.isChecked())
        self._custom_capture_rect = cfg.get("custom_capture_rect", [])
        self._pick(self.combo_capture_mode, cfg.get("capture_mode", "primary"))
        self._show_region()
        self.chk_ai_idle_think.setChecked(bool(cfg.get("ai_idle_think_enabled", False)))
        self.chk_memory.setChecked(bool(cfg.get("enable_persistent_memory", True)))
        self._memory_agreed = bool(cfg.get("memory_everything_enabled", False))
        self._show_memory_hint()
        self._dev_disclaimer_accepted = bool(cfg.get("dev_agent_disclaimer_accepted", False))
        self.chk_dev_agent_enabled.setChecked(bool(cfg.get("dev_desktop_agent_enabled", False)) and self._dev_disclaimer_accepted)
        self.chk_full_control.setChecked(bool(cfg.get("full_control_enabled", False)) and self.chk_dev_agent_enabled.isChecked())
        self._pick(self.combo_control_engine, cfg.get("full_control_engine", "auto"))
        self._pick(self.combo_control_key, cfg.get("full_control_ptt_key", "right_alt"))
        self._pick(self.combo_control_memory, cfg.get("full_control_memory", "none"))
        self.chk_window_play.setChecked(bool(cfg.get("window_interaction_enabled", False) or cfg.get("window_carry_enabled", False)))

        # Look
        style = resolve_idle_style(cfg.get("dynamic_idle_style", "live2d_rt"))
        static = str(cfg.get("pet_mode", "dynamic")).strip().lower() == "static"
        self._pick(self.combo_look, "static" if static else f"dynamic/{style}")
        self.chk_quick_replies.setChecked(bool(cfg.get("quick_replies_enabled", True)))
        self._sync_look()
        self.slider_height.setValue(self._number(cfg.get("target_height", 250), 250))
        self.slider_bubble_scale.setValue(self._number(cfg.get("bubble_scale", 100), 100))
        self.slider_bubble_font.setValue(self._number(cfg.get("bubble_font_size", 11), 11))
        for emo, card in self.outfit_cards.items():
            card["filename"] = (cfg.get("outfits") or {}).get(emo, card["default_fn"])
            self._refresh_avatar_preview(emo, card["filename"])
        self.card_second.load(cfg)
        self.card_neighbour.load(cfg)

        # Voice
        self.chk_tts.setChecked(bool(cfg.get("enable_tts", True)))
        self._saved_edge_voice = cfg.get("tts_voice", "zh-CN-XiaoyiNeural")
        self._saved_gemini_voice = cfg.get("gemini_tts_voice", "Aoede")
        self._saved_hachimic_voice = cfg.get("hachimic_voice", "kimi") or "kimi"
        if all(v[0] != self._saved_hachimic_voice for v in self._hachimic_voices):
            self._hachimic_voices.append((self._saved_hachimic_voice, self._saved_hachimic_voice))
        if all(v[0] != self._saved_edge_voice for v in TTS_VOICES):
            self.input_custom_voice.setText(self._saved_edge_voice)
            self._saved_edge_voice = "custom"
        self.input_tts_url.setText(cfg.get("tts_api_url", ""))
        self.input_tts_key.setText(cfg.get("tts_api_key", ""))
        self.input_tts_model.setText(cfg.get("tts_model", ""))
        self._pick(self.combo_tts_engine, cfg.get("tts_engine", "edge_tts"))
        self._on_tts_engine_changed()
        self.slider_rate.setValue(self._number(cfg.get("tts_rate", "+10%"), 10))
        self.slider_pitch.setValue(self._number(cfg.get("tts_pitch", "+10Hz"), 10))
        self.slider_volume.setValue(self._number(cfg.get("tts_volume", 100), 100))
        self._pick(self.combo_asr_provider, cfg.get("asr_provider", "tencent"))
        self._pick(self.combo_asr_language, cfg.get("asr_language", "zh"))
        self.key_voice_hotkey.setKeySequence(QKeySequence(cfg.get("voice_hotkey", "Ctrl+F1") or "Ctrl+F1"))
        self.key_picture.setKeySequence(QKeySequence(cfg.get("picture_hotkey", "Ctrl+Alt+S") or ""))
        self.input_tencent_secret_id.setText(cfg.get("tencent_secret_id", ""))
        self.input_tencent_secret_key.setText(cfg.get("tencent_secret_key", ""))
        self._sync_asr()

        # Persona
        self.input_name.setText(cfg.get("pet_name", "") or lang.info().pet_name)
        self.input_catchphrases.setText(", ".join(cfg.get("catchphrases") or DEFAULT_CATCHPHRASES))
        self._pick(self.combo_persona, cfg.get("persona_style", ""))
        self._update_persona_desc(self.combo_persona.currentData())
        self.txt_custom_prompt.setPlainText(cfg.get("custom_system_prompt", ""))
        self.card_relation.load(cfg)
        self.page_companion.load(cfg)

        # General
        self._pick(self.combo_language, lang.current())
        self._chosen = lang.current()           # the language that the values on the pages go with
        self._show_language_hint()
        self.chk_autostart.setChecked(self.config_mgr.is_autostart_enabled())
        self.chk_with_antigravity.setChecked(bool(antigravity_watch.registered_command()))
        self.chk_auto_update.setChecked(bool(cfg.get("auto_check_update", True)))
        self.sync_move_settings()

    def open_page(self, title: str):
        for i in range(self.nav.count()):
            if self.nav.item(i).text() == tr(title):
                self.nav.setCurrentRow(i)

    def sync_look(self):
        """She has changed to another drawing outside this window."""
        self._pick(self.combo_look, f"dynamic/{resolve_idle_style(self.config_mgr.get('dynamic_idle_style'))}")
        if self._as_loaded:
            now = self._values()
            self._as_loaded.update({k: now[k] for k in ("pet_mode", "dynamic_idle_style") if k in now})

    def sync_voice(self):
        """Her voice has been switched on by 只听声音 in the menus."""
        self.chk_tts.setChecked(bool(self.config_mgr.get("enable_tts", True)))
        if self._as_loaded:
            self._as_loaded["enable_tts"] = self.chk_tts.isChecked()

    def sync_move_settings(self):
        """Walking, flying and clicking as they are now: her menu and the bar that asks switch them too."""
        walk, fly = self.config_mgr.move_settings()
        self.chk_walk_enabled.setChecked(walk)
        self.chk_jetpack_enabled.setChecked(fly)
        self.input_code_folder.setText(str(self.config_mgr.get("code_folder", "") or ""))
        self._pick(self.combo_dev_permission, self.config_mgr.get("dev_agent_permission_level", "observe_only"))
        if self._as_loaded:
            now = self._values()
            self._as_loaded.update({k: now[k] for k in ("walk_enabled", "jetpack_fly_enabled", "wandering_enabled",
                                                        "code_folder", "dev_agent_permission_level")})

    # ==========================
    # Saving
    # ==========================
    def _values(self) -> dict:
        """Every setting of this window as it stands on the page."""
        edge_voice = self._saved_edge_voice
        if edge_voice == "custom":
            edge_voice = self.input_custom_voice.text().strip() or lang.info(self._chosen).voice

        def price(box, key):
            try:
                return max(0.0, float(box.text().strip()))
            except ValueError:
                return self.config_mgr.get(key, 0.0)
        v = {
            "api_provider": self.combo_provider.currentData(),
            "custom_api_url": self.input_api_url.text().strip() or "https://openrouter.ai/api/v1",
            "api_key": self.input_key.text().strip(),
            "vertex_project_id": self.input_vertex_project.text().strip(),
            "vertex_location": self.combo_vertex_loc.currentText().strip() or "global",
            "vertex_credentials_file": self.input_vertex_creds.text().strip(),
            "antigravity_cli_path": self.input_agy_path.text().strip(),
            "antigravity_quick": self.chk_agy_quick.isChecked(),
            "web_search_enabled": self.chk_web_search.isChecked(),
            "model": self.combo_model.currentText().strip(),
            "models_by_provider": {**self._models, self._model_place(): self.combo_model.currentText().strip()},
            "lm_studio_autoload": self.lms.chk_auto.isChecked(),
            "token_price_mode": self.combo_price_mode.currentData(),
            "token_custom_input_price": price(self.input_price_in, "token_custom_input_price"),
            "token_custom_output_price": price(self.input_price_out, "token_custom_output_price"),

            "auto_mode": self.chk_auto.isChecked(),
            "cooldown_seconds": self.slider_cooldown.value(),
            "capture_mode": self.combo_capture_mode.currentData(),
            "custom_capture_rect": self._custom_capture_rect,
            "walk_enabled": self.chk_walk_enabled.isChecked(),
            "jetpack_fly_enabled": self.chk_jetpack_enabled.isChecked(),
            "wandering_enabled": self.chk_walk_enabled.isChecked() or self.chk_jetpack_enabled.isChecked(),
            "ai_idle_think_enabled": self.chk_ai_idle_think.isChecked(),
            "enable_persistent_memory": self.chk_memory.isChecked(),
            "memory_everything_enabled": self._memory_agreed,
            "dev_desktop_agent_enabled": self.chk_dev_agent_enabled.isChecked() and self._dev_disclaimer_accepted,
            "dev_agent_disclaimer_accepted": self._dev_disclaimer_accepted,
            "dev_agent_permission_level": self.combo_dev_permission.currentData(),
            "full_control_enabled": self.chk_full_control.isChecked() and self.chk_dev_agent_enabled.isChecked() and self._dev_disclaimer_accepted,
            "full_control_engine": self.combo_control_engine.currentData(),
            "full_control_ptt_key": self.combo_control_key.currentData(),
            "full_control_memory": self.combo_control_memory.currentData(),
            "window_interaction_enabled": self.chk_window_play.isChecked(),     # one switch for both; either alone: 更多选项
            "window_carry_enabled": self.chk_window_play.isChecked(),
            "code_folder": self.input_code_folder.text(),

            "pet_mode": "dynamic" if self.is_dynamic else "static",
            "target_height": self.slider_height.value(),
            "quick_replies_enabled": self.chk_quick_replies.isChecked(),
            "bubble_scale": self.slider_bubble_scale.value(),
            "bubble_font_size": self.slider_bubble_font.value(),
            "outfits": {emo: card["filename"] for emo, card in self.outfit_cards.items()},

            "enable_tts": self.chk_tts.isChecked(),
            "tts_engine": self.combo_tts_engine.currentData(),
            "tts_voice": edge_voice,
            "gemini_tts_voice": self._saved_gemini_voice,
            "hachimic_voice": self._saved_hachimic_voice,
            "tts_rate": f"{self.slider_rate.value():+d}%",
            "tts_pitch": f"{self.slider_pitch.value():+d}Hz",
            "tts_volume": self.slider_volume.value(),
            "tts_api_url": self.input_tts_url.text().strip(),
            "tts_api_key": self.input_tts_key.text().strip(),
            "tts_model": self.input_tts_model.text().strip(),
            "asr_provider": self.combo_asr_provider.currentData(),
            "asr_language": self.combo_asr_language.currentData(),
            "voice_hotkey": self.key_voice_hotkey.keySequence().toString(QKeySequence.SequenceFormat.PortableText) or "Ctrl+F1",
            "picture_hotkey": self.key_picture.keySequence().toString(QKeySequence.SequenceFormat.PortableText),
            "tencent_secret_id": self.input_tencent_secret_id.text().strip(),
            "tencent_secret_key": self.input_tencent_secret_key.text().strip(),

            "language": self.combo_language.currentData(),
            "pet_name": self.input_name.text().strip() or lang.info(self._chosen).pet_name,
            "catchphrases": [w.strip() for w in self.input_catchphrases.text().replace("，", ",").split(",") if w.strip()]
            or list(DEFAULT_CATCHPHRASES),
            "persona_style": self.combo_persona.currentData(),
            "custom_system_prompt": self.txt_custom_prompt.toPlainText().strip(),
            "auto_check_update": self.chk_auto_update.isChecked(),
        }
        if self.is_dynamic:                     # a static pet keeps the choice for later
            v["dynamic_idle_style"] = self.combo_look.currentData().split("/")[1]
        v.update(self.card_relation.values(), **self.page_companion.values())
        v.update(self.card_second.values())
        v.update(self.card_neighbour.values())
        return v

    def _starts(self) -> tuple:
        """What is kept in Windows and not in config.json."""
        return self.chk_autostart.isChecked(), self.chk_with_antigravity.isChecked()

    def _changed(self) -> dict:
        changed = {k: v for k, v in self._values().items() if k not in self._as_loaded or self._as_loaded[k] != v}
        return {} if set(changed) == {"models_by_provider"} else changed        # (only looked at another provider)

    def may_close(self) -> bool:
        """Asks what to do with changes not saved yet; False: the user wants to go on here."""
        if self._asking:
            return False
        changed = self._changed()
        if not self.isVisible() or not changed and self._starts() == self._starts_as_loaded:
            return True
        if self.isMinimized():
            self.showNormal()
        self._asking = True
        try:
            msg = QMessageBox(self)
            msg.setWindowTitle(tr("还没保存"))
            msg.setIcon(QMessageBox.Icon.Question)
            msg.setText(tr("设置里有改动还没保存，要保存吗？"))
            save = msg.addButton(tr("保存"), QMessageBox.ButtonRole.AcceptRole)
            drop = msg.addButton(tr("不保存"), QMessageBox.ButtonRole.DestructiveRole)
            back = msg.addButton(tr("继续修改"), QMessageBox.ButtonRole.RejectRole)
            msg.setDefaultButton(save)
            msg.setEscapeButton(back)
            msg.exec()
            clicked = msg.clickedButton()
        finally:
            self._asking = False
        if clicked == save:
            self.save_and_apply()
        elif clicked == drop:
            self._load_values()
            self._preview_timer.stop()
            if {"target_height", "bubble_scale", "bubble_font_size"} & set(changed):
                self.settings_applied.emit()    # the pet shows these before they are saved
        return clicked in (save, drop)

    def closeEvent(self, event):
        if self.may_close():
            super().closeEvent(event)
        else:
            event.ignore()

    def save_and_apply(self):
        changed = self._changed()
        by_hand = self.config_mgr.save(changed)
        self.config_mgr.set_autostart(self.chk_autostart.isChecked())
        if sys.platform == "win32":
            antigravity_watch.set_enabled(self.chk_with_antigravity.isChecked())

        self.settings_applied.emit()
        if "language" in {*changed, *(by_hand or ())}:
            self._rebuild()
        elif by_hand:                           # config.json was edited meanwhile
            self._load_values()
        self._as_loaded = self._values()
        self._starts_as_loaded = self._starts()
        self.logger.info("用户保存并应用了新的控制台设置！")
        self.lbl_saved.setText(tr("已保存，已经生效。"))
        self.lbl_saved.setStyleSheet("color: #7ee2a8;")
        QTimer.singleShot(4000, lambda: (self.lbl_saved.setText(tr("改完点保存才会生效。")), self.lbl_saved.setStyleSheet("")))

    def _rebuild(self):
        """Everything anew, in the language just saved. The window itself stays, on the same page."""
        at, open_weekly = self.nav.currentRow(), self.page_companion.open_weekly
        for t in (self._preview_timer, self._price_timer):
            t.stop()
        if self.voice_model._stop:
            self.voice_model._stop.set()        # (a download goes on where it was with the next click)
        for old in (self._preview_timer, self._price_timer, self.lms, self.cache, self.voice_model):
            old.disconnect()                    # what still runs for them in a thread may end in peace
            old.setParent(None)
            self._retired.append(old)
        self.outfit_cards, self._as_loaded = {}, {}
        self.setStyleSheet(styled(STYLE))
        self.setWindowTitle(tr("哈Gemi · 设置中心 {version}", version=VERSION))
        self._init_ui()
        self.page_companion.open_weekly = open_weekly
        self._watch_wheel()
        self._load_values()
        self.nav.setCurrentRow(at)
        if self.isVisible():
            self._look_around()

    def showEvent(self, event):
        super().showEvent(event)
        edited = [] if event.spontaneous() else self.config_mgr.take_edits()
        if edited and "language" in edited:
            self._rebuild()
        elif edited:
            self._load_values()
        self._look_around()

    def _look_around(self):
        self._refresh_token_stats_label()
        self._refresh_log_display()
        self._sync_agy_models()
        self.lms.look()
        self.cache.look()
        self.voice_model.look()

    def _agy_binary(self) -> str:
        from brain.gemini_client import AntigravityEngineHelper
        return AntigravityEngineHelper(config_mgr=self.config_mgr)._find_agy_binary(self.input_agy_path.text().strip()) or "agy"

    # ==========================
    # Voice services on this computer
    # ==========================
    SERVICES = {"hachimic": ("HachiMic 哈基麦", "hachimic_dir"), "openai_tts": ("若娜瓦（CosyVoice 3）", "ronova_tts_dir")}

    def _service(self) -> str:
        return "hachimic" if self.combo_tts_engine.currentData() == "hachimic" else "ronova"

    def _browse_service(self) -> bool:
        name, key = self.SERVICES["hachimic" if self._service() == "hachimic" else "openai_tts"]
        d = QFileDialog.getExistingDirectory(self, tr("选择 {name} 的文件夹", name=tr(name)), str(self.config_mgr.get(key, "") or ""))
        if d:
            self.config_mgr.save({key: d})
            self._show_service()
        return bool(d)

    def _show_service(self):
        found = self._detect_local_tts_dir(self._service())
        name = self.SERVICES["hachimic" if self._service() == "hachimic" else "openai_tts"][0]
        self.row_service.label.setText(tr(name))
        self.row_service.set_hint(found or "没有找到它的文件夹；用别的服务可以不管。" if self._service() == "ronova" else found or "没有找到它的文件夹。")

    def _open_service(self):
        self._open_url(self.config_mgr.get("hachimic_url", "http://127.0.0.1:8794") if self._service() == "hachimic" else "http://127.0.0.1:9880")

    def _launch_service(self):
        self._launch_hachimic_tts() if self._service() == "hachimic" else self._launch_ronova_tts()

    def _on_tts_engine_changed(self):
        engine = self.combo_tts_engine.currentData() or "edge_tts"
        voices, chosen = {"gemini_tts": (GEMINI_TTS_VOICES, self._saved_gemini_voice), "edge_tts": (TTS_VOICES, self._saved_edge_voice),
                          "hachimic": (self._hachimic_voices, self._saved_hachimic_voice)}.get(engine, ((), ""))
        self.combo_voice.blockSignals(True)
        self.combo_voice.clear()
        if not original() and engine == "edge_tts":         # those that can read the language come first
            voices = sorted(voices, key=lambda v: (v[0] == "custom", not v[0].startswith(lang.current() + "-")))
        for v_id, label in voices:
            self.combo_voice.addItem(label, v_id)
        self._pick(self.combo_voice, chosen)
        self.combo_voice.blockSignals(False)
        self._show_language_hint()
        self.btn_refresh_hachimic.setVisible(engine == "hachimic")
        self.row_voice.set_hint("")
        if engine in self.SERVICES:
            self._show_service()
        self._show_voice_rows()

    def _show_voice_rows(self, *_):
        """What fits the engine; with her voice off only the volume, which 陪看模式 uses too."""
        on, engine = self.chk_tts.isChecked(), self.combo_tts_engine.currentData() or "edge_tts"
        self.row_engine.setVisible(on)
        self.row_voice.setVisible(on and engine != "openai_tts")
        self.row_custom_voice.setVisible(on and engine == "edge_tts" and self.combo_voice.currentData() == "custom")
        for r in self.rows_edge:
            r.setVisible(on and engine == "edge_tts")
        for r in self.rows_custom_tts:
            r.setVisible(on and engine == "openai_tts")
        self.row_service.setVisible(on and engine in self.SERVICES)

    def _on_voice_changed(self):
        engine, cur = self.combo_tts_engine.currentData() or "edge_tts", self.combo_voice.currentData()
        if engine == "gemini_tts" and cur:
            self._saved_gemini_voice = cur
        elif engine == "hachimic" and cur:
            self._saved_hachimic_voice = cur
        elif engine == "edge_tts" and cur:
            self._saved_edge_voice = cur
        self._show_voice_rows()
        self._show_language_hint()

    def _on_price_source(self):
        self._show_price()
        self._price_timer.start()

    def _look_up_price(self):
        """The model's public price from the net; the usage numbers are then counted with it."""
        model = self.combo_model.currentText().strip()
        if self.combo_price_mode.currentData() != "auto" or not model or self.combo_provider.currentData() == "antigravity":
            return
        import threading

        def worker():
            from brain.token_tracker import fetch_online_unit_price
            try:
                fetch_online_unit_price(model)
                self._price_found.emit()
            except Exception:
                pass                            # offline: the built-in reference price stays
        threading.Thread(target=worker, daemon=True).start()

    def _show_price(self):
        own = self.combo_price_mode.currentData() == "custom"
        self.row_price.setVisible(own or self.combo_provider.currentData() != "antigravity")    # (nothing to pay per token there)
        self.input_price_in.setVisible(own)
        self.input_price_out.setVisible(own)
        yuan = str(self.config_mgr.get("token_price_currency", "USD")).upper() in ("CNY", "RMB")
        if own:
            self.row_price.set_hint("每百万 token 的人民币价，左边是输入，右边是输出。" if yuan else "每百万 token 的美元价，左边是输入，右边是输出。")
            return
        from brain.token_tracker import get_reference_unit_price
        pin, pout = get_reference_unit_price(self.combo_model.currentText().strip(), self.combo_provider.currentData() or "gemini")
        self.row_price.set_hint(tr("每百万 token：输入 ${pin:g}，输出 ${pout:g}。", pin=pin, pout=pout))

    # ==========================
    # Handlers
    # ==========================
    def _detect_local_tts_dir(self, kind: str) -> str:
        app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parent_root = os.path.dirname(app_root)
        if kind == "ronova":
            saved = self.config_mgr.get("ronova_tts_dir", "")
            candidates = [
                saved,
                os.path.join(parent_root, "CosyVoice-Ronova"),
                os.path.join(app_root, "CosyVoice-Ronova"),
                os.path.expanduser("~/CosyVoice-Ronova"),
                r"F:\CosyVoice-Ronova",
                r"F:\若娜瓦-CosyVoice3-语音包\Ronova-CosyVoice3",
            ]
            markers = ("start_ronova.bat", "start_ronova.sh", "api_server.py")
        else:
            saved = self.config_mgr.get("hachimic_dir", "")
            candidates = [
                saved,
                r"F:\HachiMic",
                os.path.join(parent_root, "HachiMic"),
                os.path.join(app_root, "HachiMic"),
                os.path.expanduser("~/HachiMic"),
                os.path.expanduser("~/Documents/HachiMic"),
                os.path.expanduser("~/Downloads/HachiMic"),
            ]
            markers = ("voice.cmd", "voice", "launcher.py")

        for c in candidates:
            c = (c or "").strip()
            if c and os.path.isdir(c) and any(os.path.isfile(os.path.join(c, m)) for m in markers):
                return c
        return ""

    def _open_url(self, url: str):
        try:
            from PyQt6.QtGui import QDesktopServices
            from PyQt6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl(url))
        except Exception as e:
            QMessageBox.warning(self, tr("提示"), tr("无法打开地址 {url}: {e}", url=url, e=e))

    def _launch_ronova_tts(self):
        import subprocess
        folder = self._detect_local_tts_dir("ronova")
        if not folder:
            QMessageBox.information(self, tr("未找到若娜瓦语音目录"), tr("未检测到 CosyVoice-Ronova 目录，请选择包含 start_ronova.bat 的文件夹。"))
            self._browse_service()
            folder = self._detect_local_tts_dir("ronova")
            if not folder:
                return
        try:
            if sys.platform == "win32":
                bat = os.path.join(folder, "start_ronova.bat")
                if os.path.isfile(bat):
                    subprocess.Popen(["cmd", "/c", "start", "", bat], cwd=folder)
                else:
                    subprocess.Popen(["cmd", "/c", "start", "Ronova TTS", "cmd", "/k", "python api_server.py --port 9880"], cwd=folder)
            elif sys.platform == "darwin":
                sh = os.path.join(folder, "start_ronova.sh")
                if os.path.isfile(sh):
                    subprocess.Popen(["open", "-a", "Terminal", sh], cwd=folder)
                else:
                    subprocess.Popen(["bash", "-lc", "python3 api_server.py --port 9880"], cwd=folder)
            else:
                subprocess.Popen(["bash", "-lc", "python3 api_server.py --port 9880"], cwd=folder)

            # Switch TTS engine to OpenAI-compatible pointing to Ronova 9880
            idx = self.combo_tts_engine.findData("openai_tts")
            if idx >= 0:
                self.combo_tts_engine.setCurrentIndex(idx)
            self.input_tts_url.setText("http://127.0.0.1:9880/v1/audio/speech")
            if not self.input_tts_model.text().strip():
                self.input_tts_model.setText("ronova")
            self.config_mgr.save({"ronova_tts_dir": folder})
            self.row_service.set_hint("已启动，接口地址也填好了。记得保存。", "#7ee2a8")
        except Exception as e:
            QMessageBox.warning(self, tr("启动失败"), tr("无法启动若娜瓦语音: {e}", e=e))

    def _launch_hachimic_tts(self):
        import subprocess
        folder = self._detect_local_tts_dir("hachimic")
        if not folder:
            msg = QMessageBox(self)
            msg.setWindowTitle(tr("未找到 HachiMic 目录"))
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setText(tr("本机尚未检测到 HachiMic（哈基麦）目录。\n你可以选择已下载的本地目录，或打开 GitHub 页面下载。"))
            btn_pick = msg.addButton(tr("选择目录"), QMessageBox.ButtonRole.AcceptRole)
            btn_gh = msg.addButton(tr("打开 GitHub 下载"), QMessageBox.ButtonRole.ActionRole)
            msg.addButton(tr("取消"), QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            if msg.clickedButton() == btn_pick:
                self._browse_service()
                folder = self._detect_local_tts_dir("hachimic")
                if not folder:
                    return
            elif msg.clickedButton() == btn_gh:
                self._open_url("https://github.com/Hajimi0721owo/HachiMic")
                return
            else:
                return

        try:
            if sys.platform == "win32":
                cmd_file = os.path.join(folder, "voice.cmd")
                if os.path.isfile(cmd_file):
                    subprocess.Popen(["cmd", "/c", "start", "HachiMic", "cmd", "/k", "voice.cmd start"], cwd=folder)
                else:
                    subprocess.Popen(["cmd", "/c", "start", "HachiMic", "cmd", "/k", "python launcher.py"], cwd=folder)
            elif sys.platform == "darwin":
                sh = os.path.join(folder, "voice")
                if os.path.isfile(sh):
                    subprocess.Popen(["bash", "-lc", "./voice start"], cwd=folder)
                else:
                    subprocess.Popen(["python3", "launcher.py"], cwd=folder)
            else:
                subprocess.Popen(["bash", "-lc", "./voice start"], cwd=folder)

            idx = self.combo_tts_engine.findData("hachimic")
            if idx >= 0:
                self.combo_tts_engine.setCurrentIndex(idx)
            self.config_mgr.save({"hachimic_dir": folder})
            self.row_service.set_hint("已启动，几秒后会自动刷新音色。", "#7ee2a8")
            QTimer.singleShot(3500, self._refresh_hachimic_voices)
        except Exception as e:
            QMessageBox.warning(self, tr("启动失败"), tr("无法启动 HachiMic: {e}", e=e))

    def _refresh_hachimic_voices(self):
        url = self.config_mgr.get("hachimic_url", "") or "http://127.0.0.1:8794"
        from tts.edge_speaker import EdgeSpeaker
        ok, voices, err = EdgeSpeaker.fetch_hachimic_voices(url)
        if not ok:
            self.logger.info(f"没有连上 HachiMic: {err}")
            self.row_voice.set_hint("没有连上，先点上面的「启动」。", "#ff9e9e")
            return
        self._hachimic_voices = voices
        if (self.combo_tts_engine.currentData() or "edge_tts") == "hachimic":
            cur = self.combo_voice.currentData() or getattr(self, "_saved_hachimic_voice", "kimi")
            self.combo_voice.blockSignals(True)
            self.combo_voice.clear()
            for v_id, label in self._hachimic_voices:
                self.combo_voice.addItem(label, v_id)
            idx = self.combo_voice.findData(cur)
            self.combo_voice.setCurrentIndex(idx if idx >= 0 else 0)
            self._saved_hachimic_voice = self.combo_voice.currentData() or "kimi"
            self.combo_voice.blockSignals(False)
        self.row_voice.set_hint(tr("读到 {n} 个音色。", n=len(voices)), "#7ee2a8")

    def _show_dev_disclaimer_readonly(self):
        from perception.desktop_actor import DEV_DISCLAIMER_TEXT, WHAT_SHE_CAN_DO
        QMessageBox.information(self, tr("她能做什么 · 安全与免责声明"), f"{tr(WHAT_SHE_CAN_DO)}\n\n{tr(DEV_DISCLAIMER_TEXT)}")

    def _on_dev_agent_toggled(self, checked: bool):
        if checked and not self._dev_disclaimer_accepted:
            from perception.desktop_actor import DEV_DISCLAIMER_TEXT
            msg = QMessageBox(self)
            msg.setWindowTitle(tr("Dev 实验性功能 · 安全与免责声明"))
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setText(tr(DEV_DISCLAIMER_TEXT))
            btn_ok = msg.addButton(tr("我已知晓并同意"), QMessageBox.ButtonRole.AcceptRole)
            btn_cancel = msg.addButton(tr("取消"), QMessageBox.ButtonRole.RejectRole)
            msg.setDefaultButton(btn_cancel)
            msg.exec()
            if msg.clickedButton() == btn_ok:
                self._dev_disclaimer_accepted = True
            else:
                self.chk_dev_agent_enabled.blockSignals(True)
                self.chk_dev_agent_enabled.setChecked(False)
                self.chk_dev_agent_enabled.blockSignals(False)
                checked = False
        self._sync_dev_agent_controls()

    def _open_full_control(self):
        if not self.chk_dev_agent_enabled.isChecked():
            return
        if not self.chk_full_control.isChecked():
            self.chk_full_control.setChecked(True)
        self.open_full_control_requested.emit()

    def _choose_code_folder(self):
        d = QFileDialog.getExistingDirectory(self, tr("选择项目文件夹"), self.input_code_folder.text())
        if d:
            self.input_code_folder.setText(d)

    def _refresh_avatar_preview(self, emo_key: str, filename: str):
        full_path = os.path.join(ASSETS_DIR, filename)
        lbl = self.outfit_cards[emo_key]["label_prev"]
        if os.path.exists(full_path):
            lbl.set_picture(full_path, 130, 136, later=True)
        else:
            lbl.setText(tr("暂无图片"))

    def _upload_avatar(self, emo_key: str):
        file_path, _ = QFileDialog.getOpenFileName(
            self, tr("选择立绘图片"), "", tr("图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)")
        )
        if not file_path:
            return

        # Ask if user wants to auto remove white background
        ret = QMessageBox.question(
            self, tr("透明通道处理"),
            tr("所选图片是否含有白色背景？\n点击【是】将自动智能抠除白色背景为透明通道，点击【否】直接保留原图格式。"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes
        )

        out_name = f"custom_{emo_key}_{int(time.time())}.png"
        out_path = os.path.join(ASSETS_DIR, out_name)

        if ret == QMessageBox.StandardButton.Yes:
            ok = remove_white_background(file_path, out_path, tolerance=22)
            if not ok:
                shutil.copy2(file_path, out_path)
        else:
            # Direct convert / copy to PNG
            shutil.copy2(file_path, out_path)

        self.outfit_cards[emo_key]["filename"] = out_name
        self._refresh_avatar_preview(emo_key, out_name)
        QMessageBox.information(self, tr("成功"), tr("表情【{face}】立绘已成功更新并保存！", face=emo_key))

    def _reset_avatar(self, emo_key: str, default_fn: str):
        self.outfit_cards[emo_key]["filename"] = default_fn
        self._refresh_avatar_preview(emo_key, default_fn)

    def _schedule_appearance_preview(self):
        if hasattr(self, "_preview_timer"):
            self._preview_timer.start()

    def _emit_appearance_preview(self):
        if not self.isVisible():
            return
        self.appearance_preview.emit(
            self.slider_height.value(),
            self.slider_bubble_scale.value(),
            self.slider_bubble_font.value(),
        )

    def _browse_agy_cli(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("选择 Antigravity (agy) 可执行文件"),
            "",
            "Executable Files (*.exe *.cmd *.bat agy*);;All Files (*)"
        )
        if file_path:
            self.input_agy_path.setText(file_path)

    def _browse_vertex_creds(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, tr("选择 Google Cloud 服务账号 JSON 密钥文件"), "", tr("JSON 密钥文件 (*.json);;所有文件 (*.*)")
        )
        if file_path:
            self.input_vertex_creds.setText(file_path)
            if not self.input_vertex_project.text().strip():
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        d = json.load(f)
                        pid = d.get("project_id", "")
                        if pid:
                            self.input_vertex_project.setText(pid)
                except Exception:
                    pass

    def _model_place(self) -> str:
        """Where the model on the page belongs: each provider has its own names, and so has each address."""
        prov = self.combo_provider.currentData()
        return chat_api.base(self.input_api_url.text().strip()) if prov == "openai_compatible" else prov

    def _use_address(self, url: str, model: str = ""):
        self._models[self._place] = self.combo_model.currentText().strip()
        self.input_api_url.setText(url)
        self.combo_model.setCurrentText(self._models.get(self._place) or model)

    def _use_openai(self):
        self._use_address(chat_api.OPENAI_URL, chat_api.OPENAI_MODEL)

    def _use_lm_studio(self):
        self._use_address(lm_studio.URL)
        self._refresh_models_async(silent=True)

    def _on_address_changed(self):
        if not self._is_loading and self.combo_provider.currentData() == "openai_compatible":
            self._place = self._model_place()
        self._sync_lm_studio()

    def _sync_lm_studio(self):
        on = self.combo_provider.currentData() == "openai_compatible" and lm_studio.is_here(self.input_api_url.text().strip())
        self.lms.set_visible(on)
        if on and self.isVisible():
            self.lms.look()

    def _use_ollama(self):
        self._use_address("http://localhost:11434/v1")
        self._refresh_models_async()

    def _on_provider_changed(self):
        prov = self.combo_provider.currentData()
        curr_text = self.combo_model.currentText()
        if not self._is_loading:
            self._models[self._place] = curr_text.strip()
            self._place = self._model_place()
        self.combo_model.clear()

        is_vertex = (prov == "vertex")
        is_agy = (prov == "antigravity")
        is_openai = (prov == "openai_compatible")
        is_gemini = (prov == "gemini")

        self.row_api_url.setVisible(is_openai)
        self.row_api_known.setVisible(is_openai)
        self._sync_lm_studio()
        self.row_balance.setVisible(is_openai)
        for r in self.rows_vertex:
            r.setVisible(is_vertex)
        self.row_agy_quick.setVisible(is_agy)
        self.row_web_search.setVisible(is_agy)
        self.row_agy_path.setVisible(False)
        self.row_key.setVisible(not is_agy)
        if is_agy and self.input_key.echoMode() == QLineEdit.EchoMode.Normal:
            self._toggle_key_visibility()
        self.row_provider.set_hint("")

        if is_gemini:
            self.row_key.label.setText("Gemini API Key")
            self.input_key.setPlaceholderText(tr("AQ. 或 AIzaSy 开头"))
            items = [
                "gemini-3.8-flash",
                "gemini-4-hydrogen",
                "gemini-4-argon"
            ]
            self.combo_model.addItems(items)
            if curr_text in items:
                self.combo_model.setCurrentText(curr_text)
            elif curr_text and not any(t in curr_text for t in ("2.5", "2.0", "1.5", "3.8-flash-")):
                self.combo_model.setCurrentText(curr_text)
            else:
                self.combo_model.setCurrentIndex(0)
        elif is_vertex:
            self.row_key.label.setText(tr("API Key（可以不填）"))
            self.input_key.setPlaceholderText(tr("用密钥文件时留空"))
            items = [
                "gemini-4-hydrogen",
                "gemini-4-argon",
                "gemini-3.8-flash",
                "claude-3-5-sonnet-v2@20241022"
            ]
            self.combo_model.addItems(items)
            if curr_text in items:
                self.combo_model.setCurrentText(curr_text)
            elif curr_text and not any(t in curr_text for t in ("2.5", "2.0", "1.5", "3.8-flash-")):
                self.combo_model.setCurrentText(curr_text)
            else:
                self.combo_model.setCurrentText("gemini-4-argon")
        elif is_agy:
            from brain.gemini_client import AGY_MODELS, DEFAULT_AGY_MODEL, AntigravityEngineHelper
            probe_helper = AntigravityEngineHelper(config_mgr=self.config_mgr)
            found_bin = probe_helper._find_agy_binary(self.input_agy_path.text().strip())
            self.row_agy_path.setVisible(not found_bin)
            if found_bin:
                self.row_provider.set_hint(tr("已找到本机的 Antigravity（{file}）。", file=os.path.basename(found_bin)))
            items = list(self._agy_models or AGY_MODELS)
            self.combo_model.addItems(items)
            if curr_text in items:
                self.combo_model.setCurrentText(curr_text)
            else:
                self.combo_model.setCurrentText(DEFAULT_AGY_MODEL)
            self._sync_agy_models()
        else:
            self.row_key.label.setText("API Key")
            self.input_key.setPlaceholderText(tr("sk-or-v1-… 或 sk-…"))
            items = [
                "google/gemini-3.8-flash",
                "google/gemini-4-argon",
                "anthropic/claude-3.5-sonnet",
                "openai/gpt-4o-mini",
                "openai/gpt-4o",
                "deepseek/deepseek-chat"
            ]
            self.combo_model.addItems(items)
            if curr_text in items or (curr_text and not any(t in curr_text for t in ("2.5", "2.0", "1.5")) and curr_text not in ["gemini-3.8-flash", "gemini-4-argon", "gemini-3.8-flash-high"]):
                self.combo_model.setCurrentText(curr_text)
            else:
                self.combo_model.setCurrentIndex(0)

        if not self._is_loading:                # the one used here before, not the name from the provider just left
            from brain.gemini_client import is_local_url
            if self._models.get(self._place):
                self.combo_model.setCurrentText(self._models[self._place])
            elif curr_text not in items and not is_agy:
                self.combo_model.setCurrentText("" if is_openai and is_local_url(self._place) else items[0])

    def _on_persona_preset_changed(self, text: str):
        self._update_persona_desc(text)
        if getattr(self, "_is_loading", False):
            return
        if text in PERSONA_PRESETS:
            self.input_catchphrases.setText(lang.info(self._chosen).catchphrases[text])

    def _on_language_changed(self):
        """Her voice, name and catchphrases and the recognition go along, unless the user has changed them."""
        new = self.combo_language.currentData()
        if self._is_loading or not new or new == self._chosen:
            return
        change = lang.follow(self._values(), self._chosen, new)
        self._chosen = new
        if "tts_voice" in change:
            self._saved_edge_voice = change["tts_voice"]
            self._on_tts_engine_changed()
        if "pet_name" in change:
            self.input_name.setText(change["pet_name"])
        if "second_pet_name" in change:
            self.card_second.input_name.setText(change["second_pet_name"])
        if "catchphrases" in change:
            self.input_catchphrases.setText(", ".join(change["catchphrases"]))
        if "asr_language" in change:
            self._pick(self.combo_asr_language, change["asr_language"])
        self._show_language_hint()

    def _show_language_hint(self):
        """Says so when her voice is one the user picked that cannot read this language."""
        voice = self.input_custom_voice.text().strip() if self._saved_edge_voice == "custom" else self._saved_edge_voice
        mute = (self.combo_tts_engine.currentData() == "edge_tts" and voice and "Multilingual" not in voice
                and voice.split("-")[0].lower() != self._chosen)
        self.row_language.set_hint(tr(LANGUAGE_HINT) + (tr("\n她现在的音色读不好{language}，到「声音」里换一个。", language=lang.info(self._chosen).name) if mute else ""))

    def _update_persona_desc(self, text: str):
        if text in PERSONA_PRESETS:
            p = PERSONA_PRESETS[text]
            self.row_persona.set_hint(relationship.about(tr(p["desc"]), self.config_mgr.get))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self._look_for_installed()

    def _look_for_installed(self):
        """Back from the browser: is there now what was missing?"""
        if not self.row_agy_path.isHidden():
            from brain.gemini_client import AntigravityEngineHelper
            if AntigravityEngineHelper(config_mgr=self.config_mgr)._find_agy_binary(self.input_agy_path.text().strip()):
                self._on_provider_changed()
        if not self.lms.btn_get.isHidden():
            self.lms.look()

    def _sync_agy_models(self):
        """Gets agy's own model list the first time its page is on the screen, not at every start of the pet."""
        if self.isVisible() and not self._agy_models and self.combo_provider.currentData() == "antigravity":
            self._refresh_models_async(silent=True)

    def _refresh_models_async(self, silent: bool = False):
        prov = self.combo_provider.currentData()
        key = self.input_key.text().strip()
        if not key:
            key = self.config_mgr.get("api_key", "").strip()
        base_url = self.input_api_url.text().strip() or "https://openrouter.ai/api/v1"

        if prov not in ("gemini", "openai_compatible", "antigravity"):
            if not silent:
                QMessageBox.information(self, tr("刷新模型"), tr("这种接口没法在线拉取模型列表，下拉框里只是几个常用的名字。\n要用别的模型，直接在框里输入名称就行。"))
            return
        agy_path = self.input_agy_path.text().strip()
        from brain.gemini_client import is_local_url
        at_home = prov == "openai_compatible" and is_local_url(base_url)
        if at_home:
            key = self.input_key.text().strip() or "local"
        if prov != "antigravity" and not key:
            if not silent:
                QMessageBox.warning(self, tr("刷新模型"), tr("请先填写 API Key 再刷新模型列表。"))
            return

        if not silent:
            self.btn_refresh_models.setEnabled(False)
            self.btn_refresh_models.setText(tr("拉取中…"))

        import threading
        import requests

        def worker():
            try:
                models = []
                if prov == "antigravity":
                    from brain.gemini_client import AntigravityEngineHelper
                    models = AntigravityEngineHelper(config_mgr=self.config_mgr).list_models(agy_path)
                elif prov == "gemini":
                    r = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={key}", timeout=10)
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:120]}")
                    for m in r.json().get("models", []):
                        name = m.get("name", "").replace("models/", "")
                        methods = m.get("supportedGenerationMethods", [])
                        low = name.lower()
                        if "generateContent" in methods and low.startswith("gemini-") and not any(
                            skip in low for skip in ("tts", "image", "robotics", "computer-use", "deep-research", "embedding")
                        ):
                            models.append(name)

                    def sort_key(n: str):
                        nl = n.lower()
                        if "3.8-flash" in nl:
                            return (0, nl)
                        if "gemini-4-" in nl:
                            return (1, nl)
                        if "gemini-3" in nl:
                            return (2, nl)
                        if "flash-latest" in nl:
                            return (3, nl)
                        return (4, nl)

                    models = sorted(set(models), key=sort_key)
                elif prov == "openai_compatible":
                    url = chat_api.base(base_url) + "/models"
                    r = requests.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
                    if r.status_code != 200:
                        raise RuntimeError(chat_api.trouble(r.status_code, r.text, base_url, key))
                    for item in r.json().get("data", []):
                        mid = item.get("id", "")
                        if mid and (chat_api.can_chat(mid) or not chat_api.is_openai(base_url)):
                            models.append(mid)
                    models = sorted(set(models))

                self._models_fetched.emit(models, "", silent, prov)
            except Exception as e:
                self._models_fetched.emit([], str(e), silent, prov)

        threading.Thread(target=worker, daemon=True).start()

    def _on_models_fetched(self, models: list, err: str, silent: bool, prov: str):
        self.btn_refresh_models.setEnabled(True)
        self.btn_refresh_models.setText(tr("刷新"))
        if prov == "antigravity" and models:
            self._agy_models = models
        if prov != self.combo_provider.currentData():
            return                              # the user has moved on to another provider meanwhile
        if err:
            if not silent:
                from brain.gemini_client import is_local_url
                hint = tr("\n\n这是本机的地址：请先打开 Ollama 或 LM Studio，再刷新一次。") if prov == "openai_compatible" and is_local_url(self.input_api_url.text().strip()) else ""
                QMessageBox.warning(self, tr("刷新失败"), tr("拉取模型列表失败：{why}", why=err) + hint)
            return
        if not models:
            if not silent:
                QMessageBox.information(self, tr("刷新模型"), tr("未拉取到可用模型。"))
            return
        curr_text = self.combo_model.currentText().strip()
        self.combo_model.blockSignals(True)
        self.combo_model.clear()
        self.combo_model.addItems(models)
        if curr_text in models:
            self.combo_model.setCurrentIndex(models.index(curr_text))
        elif curr_text:
            self.combo_model.setCurrentText(curr_text)
        self.combo_model.blockSignals(False)
        if not silent:
            gone = tr("\n\n注意：你现在选的 {model} 不在列表里，可能已经下架，建议换一个。", model=curr_text) \
                if curr_text and curr_text not in models else ""
            QMessageBox.information(self, tr("刷新成功"), tr("已同步 {n} 个当前可用的模型！", n=len(models)) + gone)

    def _refresh_token_stats_label(self):
        try:
            from brain.token_tracker import TokenTracker
            tracker = TokenTracker()
            scope = self.combo_token_scope.currentData() or "day"
            s = tracker.get_summary(scope)
            usd_cost = float(s.get("estimated_cost_usd", 0.0))
            rmb_cost = usd_cost * 7.25
            self.row_usage.label.setText(tr("约 ¥{yuan:.2f}", yuan=rmb_cost))
            self.row_usage.set_hint(tr("请求 {n} 次 · 输入 {sent:,} · 输出 {got:,} token", n=s["requests"], sent=s["prompt_tokens"], got=s["completion_tokens"]))

            month_s = s if scope == "month" else tracker.get_summary("month")
            month_rmb = float(month_s.get("estimated_cost_usd", 0.0)) * 7.25
            budget_rmb = float(self.config_mgr.get("token_budget_rmb", 50.0) or 50.0)
            pct = month_rmb / budget_rmb * 100.0
            self.progress_budget.setValue(min(1000, int(round(pct * 10))))
            self.lbl_budget.setText(tr("本月已用 ¥{used:.2f} / ¥{budget:g}（{share:.0f}%）", used=month_rmb, budget=budget_rmb, share=pct))
        except Exception:
            pass

    def _check_balance_async(self):
        self.btn_check_balance.setEnabled(False)
        self.btn_check_balance.setText(tr("查询中…"))
        self.lbl_api_balance.setText(tr("正在查…"))
        provider = self.combo_provider.currentData() or "gemini"
        key = self.input_key.text().strip()
        custom_url = self.input_api_url.text().strip()
        import threading

        def worker():
            try:
                from brain.token_tracker import fetch_provider_balance
                res = fetch_provider_balance(provider, key, custom_url)
                self._balance_fetched.emit(bool(res.get("supported")), str(res.get("message", "")))
            except Exception as e:
                self._balance_fetched.emit(False, tr("查询失败：{e}", e=e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_balance_fetched(self, supported: bool, message: str):
        self.btn_check_balance.setEnabled(True)
        self.btn_check_balance.setText(tr("查询"))
        self.lbl_api_balance.setText(message)
        self.lbl_api_balance.setStyleSheet("color: #7ee2a8;" if supported else "")

    def _toggle_key_visibility(self):
        if self.input_key.echoMode() == QLineEdit.EchoMode.Password:
            self.input_key.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_show_key.setText(tr("隐藏"))
        else:
            self.input_key.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_show_key.setText(tr("显示"))

    def _test_api_connection(self):
        prov = self.combo_provider.currentData()
        key = self.input_key.text().strip()
        model = self.combo_model.currentText().strip()
        custom_url = self.input_api_url.text().strip()
        vertex_loc = self.combo_vertex_loc.currentText().strip() or "global"
        vertex_proj = self.input_vertex_project.text().strip()
        vertex_creds = self.input_vertex_creds.text().strip()

        from brain.gemini_client import is_local_url
        if prov == "antigravity":
            # Antigravity uses local credentials
            pass
        elif prov != "vertex" and not key and not (prov == "openai_compatible" and is_local_url(custom_url)):
            QMessageBox.warning(self, tr("提示"), tr("请先填入 API Key！"))
            return
        elif prov == "vertex" and not key and not vertex_creds:
            reply = QMessageBox.question(
                self,
                tr("提示"),
                tr("未填写服务账号 JSON 密钥文件路径或 API Key。\n是否尝试使用本地 gcloud / ADC 自动凭据进行测试？"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        from brain.gemini_client import Busy, GeminiCritiqueEngine, is_valid_gemini_key
        # 若为 Gemini 官方端点且格式不符合常见特征 (兼容 AIzaSy 与 AQ 前缀)，做温和提示但允许用户继续
        if prov == "gemini" and not is_valid_gemini_key(key):
            reply = QMessageBox.question(
                self,
                tr("提示"),
                tr("检测到输入的 API Key 格式可能不属于标准的 Gemini 官方 Key (通常为 AIzaSy... 或 AQ... 开头)。\n是否仍要继续测试？"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        engine = GeminiCritiqueEngine()
        ok, msg = engine.test_connection(
            key=key,
            model=model,
            provider=prov,
            custom_url=custom_url,
            vertex_location=vertex_loc,
            vertex_project_id=vertex_proj,
            vertex_creds_file=vertex_creds,
            timeout=int(self.config_mgr.get("api_timeout", 35))
        )
        if ok:
            QMessageBox.information(self, tr("连接成功"), msg)
        elif isinstance(msg, Busy):
            QMessageBox.warning(self, tr("模型繁忙"), msg)   # Google-side overload, nothing wrong here
        else:
            QMessageBox.critical(self, tr("连接失败"), msg)

    def _open_region_selector(self):
        from .region_selector import RegionSelectorOverlay
        self._region_overlay = RegionSelectorOverlay()
        def on_selected(x, y, w, h):
            self._custom_capture_rect = [x, y, w, h]
            self._pick(self.combo_capture_mode, "custom_region")
            self._show_region()
        self._region_overlay.region_selected.connect(on_selected)
        self._region_overlay.show()

    def _test_voice(self):
        engine_type = self.combo_tts_engine.currentData() or "edge_tts"
        voice = self.combo_voice.currentData()
        if voice == "custom":
            voice = self.input_custom_voice.text().strip() or lang.info().voice

        rate_val = self.slider_rate.value()
        rate_str = f"{rate_val:+d}%"
        pitch_val = self.slider_pitch.value()
        pitch_str = f"{pitch_val:+d}Hz"
        api_url = self.input_tts_url.text().strip()
        api_key = self.input_tts_key.text().strip()
        model = self.input_tts_model.text().strip()

        gemini_key = self.input_key.text().strip()
        if not gemini_key:
            gemini_key = self.config_mgr.get("api_key", "")

        gemini_model = self.config_mgr.get("gemini_tts_model", "gemini-3.8-flash-tts")
        gemini_voice = voice if engine_type == "gemini_tts" else getattr(self, "_saved_gemini_voice", "Aoede")
        hachimic_url = self.config_mgr.get("hachimic_url", "") or "http://127.0.0.1:8794"
        hachimic_voice = voice if engine_type == "hachimic" else getattr(self, "_saved_hachimic_voice", "kimi")

        from tts.edge_speaker import EdgeSpeaker
        speaker = EdgeSpeaker(
            voice=voice,
            rate=rate_str,
            pitch=pitch_str,
            enabled=True,
            engine_type=engine_type,
            api_url=api_url,
            api_key=api_key,
            model=model,
            gemini_api_key=gemini_key,
            gemini_voice=gemini_voice,
            gemini_model=gemini_model,
            hachimic_url=hachimic_url,
            hachimic_voice=hachimic_voice,
            hachimic_speed=self.config_mgr.get("hachimic_speed", 1.0),
            volume=self.slider_volume.value()
        )
        name = self.input_name.text().strip() or lang.info().pet_name
        hello = relationship.say(later("主人你好呀！"), self.config_mgr.get)
        if engine_type == "gemini_tts":
            speaker.speak_async(tr("{hello}我是{name}，这是Google官方Gemini 3.8 Flash TTS拟真少女音色哦，听起来怎么样喵~", hello=hello, name=name))
        elif engine_type == "hachimic":
            speaker.speak_async(tr("{hello}我是{name}，正在用 HachiMic 哈基麦本地音色和你说话哦~", hello=hello, name=name))
        else:
            speaker.speak_async(tr("{hello}我是你的桌面专属猫娘{name}喵~", hello=hello, name=name))

    def _open_log_file(self):
        log_f = getattr(self.logger, "log_file", "")
        if log_f and os.path.exists(log_f):
            try:
                from PyQt6.QtGui import QDesktopServices
                from PyQt6.QtCore import QUrl
                QDesktopServices.openUrl(QUrl.fromLocalFile(log_f))
            except Exception as e:
                QMessageBox.warning(self, tr("错误"), tr("无法打开日志文件: {e}", e=e))
        else:
            QMessageBox.information(self, tr("提示"), tr("日志文件尚未生成或暂无记录。"))

    def _refresh_log_display(self):
        self.log_browser.clear()
        for item in self.logger.get_all_logs():
            self._append_log(item["time"], item["level"], item["message"])
        self.log_browser.moveCursor(QTextCursor.MoveOperation.End)

    def _clear_logs(self):
        self.logger.clear()
        self.log_browser.clear()

    def _on_memory(self, on: bool):
        """Switched on by the user: only after reading what it keeps and where it goes."""
        if on and not self._memory_agreed and not self._explain_memory():
            self.chk_memory.setChecked(False)

    def _explain_memory(self) -> bool:
        """What she keeps; whoever has not agreed yet is asked, and until then she keeps only what was talked about."""
        msg = QMessageBox(self)
        msg.setWindowTitle(tr("记忆 · 说明与免责声明"))
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setText(tr(EVERYTHING_CONSENT))
        if self._memory_agreed:
            msg.exec()
            return True
        ok = msg.addButton(tr("我已知晓并同意"), QMessageBox.ButtonRole.AcceptRole)
        msg.setDefaultButton(msg.addButton(tr("取消"), QMessageBox.ButtonRole.RejectRole))
        msg.exec()
        if msg.clickedButton() == ok:
            self._memory_agreed = True
            self.chk_memory.setChecked(True)
            self._show_memory_hint()
        return self._memory_agreed

    def _show_memory_hint(self):
        self.row_memory.set_hint("聊过的、屏幕上看到的、你告诉她的个人信息都会记，保存在这台电脑上，随时可以查看和删除。" if self._memory_agreed else
                                 "现在只记聊过的事。点「说明…」同意后，屏幕上看到的和个人信息也会记。")

    def _show_long_memory(self):
        from ui.memory_dialog import MemoryDialog
        MemoryDialog(self).exec()

    def _append_log(self, t_str: str, level: str, text: str):
        color_map = {
            "INFO": "#8ce99a",
            "CRITIQUE": "#ff79c6",
            "SCENE": "#8be9fd",
            "MEMORY": "#f1fa8c",
            "ERROR": "#ff5555"
        }
        color = color_map.get(level, "#ffffff")
        line = f"<span style='color:#6272a4;'>[{t_str}]</span> <span style='color:{color}; font-weight:bold;'>[{level}]</span> <span style='color:#f8f8f2;'>{text}</span>"
        self.log_browser.append(line)
        self.log_browser.moveCursor(QTextCursor.MoveOperation.End)
