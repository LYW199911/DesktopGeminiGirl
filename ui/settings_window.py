import os
import shutil
import sys
import time
from typing import Callable, Optional
from PyQt6.QtWidgets import (
    QApplication, QWidget, QMainWindow, QTabWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QLineEdit, QPushButton, QSlider, QSpinBox, QCheckBox, QComboBox,
    QTextEdit, QTextBrowser, QFileDialog, QMessageBox, QGroupBox, QScrollArea,
    QFrame, QSizePolicy, QKeySequenceEdit, QProgressBar
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QObject, QEvent
from PyQt6.QtGui import QFont, QIcon, QPixmap, QTextCursor, QKeySequence

import antigravity_watch
from config_manager import ConfigManager
from log_manager import get_log_manager
from app_paths import ASSETS_DIR
from version import VERSION
from .img_utils import remove_white_background
from .memory_dialog import EVERYTHING_CONSENT
from .pet_gravity import MODE_TITLES

PERSONA_PRESETS = {
    "元气毒舌 (默认)": {
        "style": "元气毒舌",
        "catchphrases": "喵~, 喵？！, 哼~, 盯——",
        "desc": "活泼元气，笑容灿烂，嘴硬毒舌，一针见血嘲讽主人的菜操作与摸鱼行为。"
    },
    "傲娇大小姐": {
        "style": "傲娇大小姐",
        "catchphrases": "哼~, 笨蛋！, 才没有在关心你呢, 盯——",
        "desc": "高高在上又极度傲娇，明明很在乎主人却绝不承认，说话充满娇蛮大小姐范。"
    },
    "软萌治愈猫娘": {
        "style": "软萌治愈",
        "catchphrases": "喵呜~, 主人最棒啦, 蹭蹭~, 喵~",
        "desc": "极度温柔软萌，遇到主人打游戏逆风或写代码报错会送上摸头安慰与元气加油。"
    },
    "高冷毒舌监工": {
        "style": "高冷监工",
        "catchphrases": "呵。, 愚蠢。, 还不去干活？, 盯——",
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
    ("ja-JP-AoiNeural", "葵 Aoi (日系清纯少女)"),
    ("custom", "自定义 (在下方输入 Edge-TTS 音色代码)")
]

GEMINI_TTS_VOICES = [
    ("Aoede", "Aoede (傲娇/萌系少女音 · 官方推荐匹配哈Gemi)"),
    ("Kore", "Kore (知性温柔清澈少女)"),
    ("Puck", "Puck (元气活力少年/正太)"),
    ("Fenrir", "Fenrir (沉稳磁性男声)"),
    ("Charon", "Charon (冷静克制男声)"),
]

GEMINI_TTS_MODELS = [
    ("gemini-3.8-flash-tts", "gemini-3.8-flash-tts (高拟真端到端 · 官方推荐)"),
    ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-lite-tts (极速低延迟轻量版)"),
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


class SettingsWindow(QMainWindow):
    settings_applied = pyqtSignal()
    appearance_preview = pyqtSignal(int, int, int)
    request_manual_critique = pyqtSignal()
    _models_fetched = pyqtSignal(list, str, bool, str)     # models, error, silent, provider
    _token_price_fetched = pyqtSignal(float, float, str, str, bool)
    _balance_fetched = pyqtSignal(bool, str)

    def __init__(self, parent=None, is_dynamic: bool = None):
        super().__init__(parent)
        self.config_mgr = ConfigManager()
        if is_dynamic is None:
            self.is_dynamic = (self.config_mgr.get("pet_mode", "dynamic") == "dynamic")
        else:
            self.is_dynamic = bool(is_dynamic)
        self.logger = get_log_manager()
        self.outfit_cards = {}

        self.setWindowTitle(f"哈Gemi · 控制台与设置中心 {VERSION}")
        self.setMinimumSize(940, 660)
        self.resize(1020, 720)

        icon_path = os.path.join(ASSETS_DIR, "app_icon.ico")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        self._init_ui()
        self._models_fetched.connect(self._on_models_fetched)
        self._agy_models = []                   # what `agy models` said, once asked
        self._token_price_fetched.connect(self._on_token_price_fetched)
        self._balance_fetched.connect(self._on_balance_fetched)
        self._no_wheel_filter = _NoWheelFilter(self)
        for w in self.findChildren((QSlider, QComboBox, QSpinBox)):
            w.installEventFilter(self._no_wheel_filter)
        for cb in self.findChildren(QComboBox):
            cb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(10)
        self._load_values()

        # Connect log stream
        self.logger.log_added.connect(self._append_log)

    def _init_ui(self):
        # Central widget with styling
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(16, 16, 16, 16)
        main_layout.setSpacing(12)

        # Style sheet (Anime Dark Studio Style)
        self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #1a162b;
                color: #e4e0f0;
                font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
            }
            QTabWidget::pane {
                border: 1.5px solid #362d52;
                border-radius: 10px;
                background-color: #211c38;
                padding: 10px;
            }
            QTabBar::tab {
                background-color: #26203f;
                color: #a49cb8;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                padding: 8px 14px;
                margin-right: 4px;
                font-weight: bold;
                font-size: 13px;
            }
            QTabBar::tab:selected {
                background-color: #ff4e88;
                color: #ffffff;
            }
            QGroupBox {
                border: 1px solid #3d335c;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 14px;
                font-weight: bold;
                color: #ff7aa6;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 4px;
            }
            QLineEdit, QComboBox, QTextEdit, QSpinBox {
                background-color: #171326;
                border: 1px solid #3d335c;
                border-radius: 6px;
                padding: 6px 10px;
                color: #ffffff;
            }
            QLineEdit:focus, QComboBox:focus, QTextEdit:focus {
                border: 1.5px solid #ff4e88;
            }
            QPushButton {
                background-color: #ff4e88;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-weight: bold;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #ff689a;
            }
            QPushButton:pressed {
                background-color: #e03b73;
            }
            QPushButton#SecondaryBtn {
                background-color: #2f2747;
                border: 1px solid #4a3e6b;
                color: #c9c3dd;
            }
            QPushButton#SecondaryBtn:hover {
                background-color: #3f345e;
                color: #ffffff;
            }
            QCheckBox {
                color: #e4e0f0;
                spacing: 8px;
                font-size: 13px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 4px;
                border: 1px solid #4a3e6b;
                background-color: #171326;
            }
            QCheckBox::indicator:checked {
                background-color: #ff4e88;
                border-color: #ff4e88;
            }
            QSlider::groove:horizontal {
                height: 6px;
                background: #2a2245;
                border-radius: 3px;
            }
            QSlider::sub-page:horizontal {
                background: #ff4e88;
                border-radius: 3px;
            }
            QSlider::handle:horizontal {
                background: #ffffff;
                border: 2px solid #ff4e88;
                width: 16px;
                margin-top: -5px;
                margin-bottom: -5px;
                border-radius: 8px;
            }
        """)

        # Tabs
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        self.tab_model = QWidget()
        self.tab_general = QWidget()
        self.tab_voice = QWidget()
        self.tab_avatar = QWidget()
        self.tab_persona = QWidget()
        self.tab_community = QWidget()
        self.tab_logs = QWidget()

        self.tabs.addTab(self.tab_model, "模型与 Token")
        self.tabs.addTab(self.tab_general, "核心与感知")
        self.tabs.addTab(self.tab_voice, "语音与外观")
        self.tabs.addTab(self.tab_avatar, "立绘与表情工坊")
        self.tabs.addTab(self.tab_persona, "人设与口癖调教")
        from .tags_tab import TagsTab
        self.tab_tags = TagsTab(self.config_mgr)
        self.tabs.addTab(self.tab_tags, "我的标签")
        self.tabs.addTab(self.tab_community, "QQ群与社区")
        self.tabs.addTab(self.tab_logs, "实时日志与记录")

        self._build_model_tab()
        self._build_general_tab()
        self._build_voice_tab()
        self._build_avatar_tab()
        self._build_persona_tab()
        self._build_community_tab()
        self._build_logs_tab()

        # Bottom Bar
        bottom_bar = QHBoxLayout()
        bottom_bar.setContentsMargins(4, 4, 4, 0)

        self.btn_manual_test = QPushButton("立即让哈Gemi锐评测试", self)
        self.btn_manual_test.setObjectName("SecondaryBtn")
        self.btn_manual_test.clicked.connect(self.request_manual_critique.emit)
        bottom_bar.addWidget(self.btn_manual_test)

        lbl_ver = QLabel(f"Dashboard · {VERSION}", self)
        lbl_ver.setStyleSheet("color: #7d7594; font-size: 11px; font-weight: bold; padding-left: 8px;")
        bottom_bar.addWidget(lbl_ver)

        self.btn_check_update = QPushButton("检查更新与公告", self)
        self.btn_check_update.setObjectName("SecondaryBtn")
        self.btn_check_update.setToolTip("查看最新版本更新公告，或一键检查是否有新版本发布")
        self.btn_check_update.clicked.connect(self.open_update_dialog)
        bottom_bar.addWidget(self.btn_check_update)

        self.btn_feedback = QPushButton("意见反馈", self)
        self.btn_feedback.setObjectName("SecondaryBtn")
        self.btn_feedback.setToolTip("打开意见反馈与交流中心（QQ群 1135775083 / 邮箱 / GitHub Issue）")
        self.btn_feedback.clicked.connect(self.open_feedback_dialog)
        bottom_bar.addWidget(self.btn_feedback)

        bottom_bar.addStretch()

        self.btn_save = QPushButton("保存并立即生效", self)
        self.btn_save.clicked.connect(self.save_and_apply)
        bottom_bar.addWidget(self.btn_save)

        self.btn_hide = QPushButton("最小化到托盘", self)
        self.btn_hide.setObjectName("SecondaryBtn")
        self.btn_hide.clicked.connect(self.hide)
        bottom_bar.addWidget(self.btn_hide)

        main_layout.addLayout(bottom_bar)

    def open_update_dialog(self):
        from .update_dialog import UpdateDialog
        dlg = UpdateDialog(parent=self)
        dlg.exec()

    def open_feedback_dialog(self):
        from .feedback_dialog import FeedbackDialog
        dlg = FeedbackDialog(parent=self, is_dynamic=self.is_dynamic)
        dlg.exec()

    def _create_scroll_tab(self, tab_widget: QWidget, spacing: int = 14) -> QVBoxLayout:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(spacing)
        scroll.setWidget(content)
        outer = QVBoxLayout(tab_widget)
        outer.addWidget(scroll)
        return layout

    # ==========================
    # Tab 1: Model & Token Usage
    # ==========================
    def _build_model_tab(self):
        layout = self._create_scroll_tab(self.tab_model)

        # 1. API Box
        box_api = QGroupBox("AI 算力与大模型接口设置")
        box_api_l = QGridLayout(box_api)
        box_api_l.setSpacing(10)

        # Provider Selector
        box_api_l.addWidget(QLabel("接口类型 (Provider):"), 0, 0)
        self.combo_provider = QComboBox()
        self.combo_provider.addItem("Google Gemini 官方原生接口 (AI Studio)", "gemini")
        self.combo_provider.addItem("Google Cloud Vertex AI (GCP 算力/赠金)", "vertex")
        self.combo_provider.addItem("Google Antigravity 订阅通道 (免Key/烧会员额度)", "antigravity")
        self.combo_provider.addItem("OpenRouter / OpenAI 兼容接口 (第三方/中转/自定义)", "openai_compatible")
        self.combo_provider.currentIndexChanged.connect(self._on_provider_changed)
        box_api_l.addWidget(self.combo_provider, 0, 1, 1, 3)

        # API Base URL (OpenAI compatible)
        self.lbl_api_url = QLabel("API 接口地址 (URL):")
        box_api_l.addWidget(self.lbl_api_url, 1, 0)
        self.input_api_url = QLineEdit()
        self.input_api_url.setPlaceholderText("https://openrouter.ai/api/v1 或中转站地址")
        box_api_l.addWidget(self.input_api_url, 1, 1, 1, 3)

        # Vertex AI Location / Region
        self.lbl_vertex_loc = QLabel("Vertex 区域 (Location):")
        box_api_l.addWidget(self.lbl_vertex_loc, 2, 0)
        self.combo_vertex_loc = QComboBox()
        self.combo_vertex_loc.setEditable(True)
        self.combo_vertex_loc.addItems([
            "global",
            "us-central1",
            "us-east4",
            "us-west1",
            "asia-southeast1",
            "asia-northeast1",
            "europe-west2",
            "europe-west4"
        ])
        box_api_l.addWidget(self.combo_vertex_loc, 2, 1, 1, 3)

        # Vertex AI Project ID
        self.lbl_vertex_project = QLabel("GCP 项目 ID (Project ID):")
        box_api_l.addWidget(self.lbl_vertex_project, 3, 0)
        self.input_vertex_project = QLineEdit()
        self.input_vertex_project.setPlaceholderText("例如: my-project-id (留空可从密钥文件或 gcloud 自动提取)")
        box_api_l.addWidget(self.input_vertex_project, 3, 1, 1, 3)

        # Vertex AI Service Account JSON credentials file
        self.lbl_vertex_creds = QLabel("服务账号密钥 (JSON 路径):")
        box_api_l.addWidget(self.lbl_vertex_creds, 4, 0)
        self.input_vertex_creds = QLineEdit()
        self.input_vertex_creds.setPlaceholderText("选择 service-account.json 文件路径 (若已登录 gcloud 可留空)")
        box_api_l.addWidget(self.input_vertex_creds, 4, 1, 1, 2)
        self.btn_browse_creds = QPushButton("浏览...")
        self.btn_browse_creds.setObjectName("SecondaryBtn")
        self.btn_browse_creds.setFixedWidth(90)
        self.btn_browse_creds.clicked.connect(self._browse_vertex_creds)
        box_api_l.addWidget(self.btn_browse_creds, 4, 3)

        # Antigravity CLI Path (Custom)
        self.lbl_agy_path = QLabel("Antigravity CLI 路径:")
        box_api_l.addWidget(self.lbl_agy_path, 4, 0)
        self.input_agy_path = QLineEdit()
        self.input_agy_path.setPlaceholderText("留空自动探测；或手动指定 agy.exe / agy 路径")
        box_api_l.addWidget(self.input_agy_path, 4, 1, 1, 2)
        self.btn_browse_agy = QPushButton("浏览...")
        self.btn_browse_agy.setObjectName("SecondaryBtn")
        self.btn_browse_agy.setFixedWidth(90)
        self.btn_browse_agy.clicked.connect(self._browse_agy_cli)
        box_api_l.addWidget(self.btn_browse_agy, 4, 3)

        # API Key
        self.lbl_key = QLabel("API 密钥 (API Key):")
        box_api_l.addWidget(self.lbl_key, 5, 0)
        self.input_key = QLineEdit()
        self.input_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_key.setPlaceholderText("填入 API 密钥")
        box_api_l.addWidget(self.input_key, 5, 1)

        self.btn_show_key = QPushButton("显示")
        self.btn_show_key.setObjectName("SecondaryBtn")
        self.btn_show_key.setFixedWidth(75)
        self.btn_show_key.clicked.connect(self._toggle_key_visibility)
        box_api_l.addWidget(self.btn_show_key, 5, 2)

        self.btn_test_key = QPushButton("测试连接")
        self.btn_test_key.setObjectName("SecondaryBtn")
        self.btn_test_key.setFixedWidth(90)
        self.btn_test_key.clicked.connect(self._test_api_connection)
        box_api_l.addWidget(self.btn_test_key, 5, 3)

        # Model Selector (Editable) + Live Refresh
        box_api_l.addWidget(QLabel("视觉推理模型 (Model):"), 6, 0)
        self.combo_model = QComboBox()
        self.combo_model.setEditable(True)
        self._price_fetch_timer = QTimer(self)
        self._price_fetch_timer.setSingleShot(True)
        self._price_fetch_timer.setInterval(450)
        self._price_fetch_timer.timeout.connect(self._auto_fetch_price_for_current_model)
        self.combo_model.currentTextChanged.connect(self._on_model_changed_for_price)
        box_api_l.addWidget(self.combo_model, 6, 1, 1, 2)

        self.btn_refresh_models = QPushButton("刷新模型")
        self.btn_refresh_models.setObjectName("SecondaryBtn")
        self.btn_refresh_models.setFixedWidth(90)
        self.btn_refresh_models.setToolTip("实时拉取当前账号可用的模型列表")
        self.btn_refresh_models.clicked.connect(lambda: self._refresh_models_async(silent=False))
        box_api_l.addWidget(self.btn_refresh_models, 6, 3)

        # API Timeout Setting
        box_api_l.addWidget(QLabel("请求超时时间 (Timeout):"), 7, 0)
        timeout_h = QHBoxLayout()
        timeout_h.setSpacing(8)

        self.spin_timeout = QSpinBox()
        self.spin_timeout.setRange(5, 600)
        self.spin_timeout.setValue(35)
        self.spin_timeout.setSuffix(" 秒")
        self.spin_timeout.setFixedWidth(124)
        self.spin_timeout.setToolTip("输入 API 请求的最大等待时间（秒）。默认推荐 35 秒。")
        timeout_h.addWidget(self.spin_timeout)

        self.btn_reset_timeout = QPushButton("恢复默认")
        self.btn_reset_timeout.setObjectName("SecondaryBtn")
        self.btn_reset_timeout.setFixedWidth(96)
        self.btn_reset_timeout.setToolTip("将请求超时时间快速重置为官方推荐默认值 35 秒")
        self.btn_reset_timeout.clicked.connect(lambda: self.spin_timeout.setValue(35))
        timeout_h.addWidget(self.btn_reset_timeout)

        self.chk_agy_quick = QCheckBox("回话更快 (少想一点)")
        self.chk_agy_quick.setToolTip("她说话前只做简短思考，回话大约快一倍，也更省会员额度。\n关掉后想得更久。模型名自带 -low / -high 等后缀时，以后缀为准。")
        timeout_h.addWidget(self.chk_agy_quick)

        lbl_timeout_desc = QLabel("默认参考值: 35秒；中转站/代理网络慢或使用思考大模型 (如 gemini-4-argon) 建议设为 60~120秒")
        lbl_timeout_desc.setWordWrap(True)
        lbl_timeout_desc.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lbl_timeout_desc.setStyleSheet("color: #a49cb8; font-size: 11px;")
        timeout_h.addWidget(lbl_timeout_desc, 1)

        box_api_l.addLayout(timeout_h, 7, 1, 1, 3)
        box_api_l.setColumnStretch(1, 1)

        # Vertex Tips Hint
        self.lbl_vertex_hint = QLabel("提示：使用 Google Cloud Vertex AI 时，推荐模型填入 gemini-4-argon（前沿推理大模型）或 gemini-3.8-flash；区域推荐 global（全球调度，抗429更稳定）；服务账号需在 GCP 控制台赋予 Vertex AI User (roles/aiplatform.user) 权限。")
        self.lbl_vertex_hint.setWordWrap(True)
        self.lbl_vertex_hint.setStyleSheet("color: #ff99bb; font-size: 11px;")
        box_api_l.addWidget(self.lbl_vertex_hint, 8, 0, 1, 4)

        layout.addWidget(box_api)

        # 1b. Token & Cost Estimation Box
        box_tok = QGroupBox("Token 消耗统计与费用预计")
        box_tok_l = QGridLayout(box_tok)
        box_tok_l.setSpacing(10)
        box_tok_l.setColumnStretch(1, 1)

        stats_h = QHBoxLayout()
        stats_h.setSpacing(8)
        self.combo_token_scope = QComboBox()
        self.combo_token_scope.addItem("按天 (今日)", "day")
        self.combo_token_scope.addItem("按月 (本月)", "month")
        self.combo_token_scope.addItem("累计 (全部)", "total")
        self.combo_token_scope.setFixedWidth(118)
        self.combo_token_scope.currentIndexChanged.connect(lambda _: self._refresh_token_stats_label())
        stats_h.addWidget(self.combo_token_scope)

        self.lbl_token_stats = QLabel("请求: 0 次 | 输入: 0 | 输出: 0 | 预估: ¥0.00 ($0.0000)")
        self.lbl_token_stats.setStyleSheet("color: #8be9fd; font-weight: bold;")
        stats_h.addWidget(self.lbl_token_stats, 1)
        box_tok_l.addLayout(stats_h, 0, 0, 1, 3)

        tok_btn_h = QHBoxLayout()
        tok_btn_h.setSpacing(6)
        btn_refresh_tok = QPushButton("刷新")
        btn_refresh_tok.setObjectName("SecondaryBtn")
        btn_refresh_tok.setMinimumWidth(64)
        btn_refresh_tok.setToolTip("手动重新读取最新 Token 统计与本月预算进度")
        btn_refresh_tok.clicked.connect(self._refresh_token_stats_label)
        tok_btn_h.addWidget(btn_refresh_tok)

        btn_open_tok_dir = QPushButton("打开统计目录")
        btn_open_tok_dir.setObjectName("SecondaryBtn")
        btn_open_tok_dir.setMinimumWidth(116)
        btn_open_tok_dir.setToolTip("按 年/月/日.json 保存记录；如需重置请删除对应文件")
        btn_open_tok_dir.clicked.connect(self._open_token_usage_dir)
        tok_btn_h.addWidget(btn_open_tok_dir)
        box_tok_l.addLayout(tok_btn_h, 0, 3)

        box_tok_l.addWidget(QLabel("本月预算进度:"), 1, 0)
        budget_h = QHBoxLayout()
        budget_h.setSpacing(10)
        self.progress_budget = QProgressBar()
        self.progress_budget.setRange(0, 1000)
        self.progress_budget.setValue(0)
        self.progress_budget.setTextVisible(True)
        self.progress_budget.setFormat("本月已用 ¥0.00 / ¥50.00 (0.0%)")
        self.progress_budget.setFixedHeight(22)
        self.progress_budget.setStyleSheet("""
            QProgressBar {
                background-color: #161224;
                border: 1px solid #3d335c;
                border-radius: 6px;
                text-align: center;
                color: #f8f9fa;
                font-size: 11px;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background-color: #ff4e88;
                border-radius: 5px;
            }
        """)
        budget_h.addWidget(self.progress_budget, 1)
        budget_h.addWidget(QLabel("月预算(元):"))
        self.input_budget_rmb = QLineEdit("50")
        self.input_budget_rmb.setPlaceholderText("默认 50")
        self.input_budget_rmb.setFixedWidth(82)
        self.input_budget_rmb.textChanged.connect(lambda _: self._refresh_token_stats_label())
        budget_h.addWidget(self.input_budget_rmb)
        box_tok_l.addLayout(budget_h, 1, 1, 1, 3)

        box_tok_l.addWidget(QLabel("计费方式:"), 2, 0)
        self.combo_price_mode = QComboBox()
        self.combo_price_mode.addItem("联网自动查价 (切换模型时自动搜索参考单价)", "auto")
        self.combo_price_mode.addItem("手动自定义单价 (支持美元 $ / 人民币 ¥)", "custom")
        self.combo_price_mode.currentIndexChanged.connect(self._on_price_mode_changed)
        box_tok_l.addWidget(self.combo_price_mode, 2, 1, 1, 2)

        self.btn_fetch_price = QPushButton("联网查价")
        self.btn_fetch_price.setObjectName("SecondaryBtn")
        self.btn_fetch_price.setFixedWidth(96)
        self.btn_fetch_price.setToolTip("立即联网搜索当前模型公开价格并更新参考单价")
        self.btn_fetch_price.clicked.connect(lambda: self._fetch_online_price_async(silent=False))
        box_tok_l.addWidget(self.btn_fetch_price, 2, 3)

        self.lbl_price_unit = QLabel("输入/输出单价 ($/1M):")
        box_tok_l.addWidget(self.lbl_price_unit, 3, 0)
        price_h = QHBoxLayout()
        price_h.setSpacing(8)
        self.combo_price_currency = QComboBox()
        self.combo_price_currency.addItem("美元 ($)", "USD")
        self.combo_price_currency.addItem("人民币 (¥)", "CNY")
        self.combo_price_currency.setFixedWidth(112)
        self._last_price_currency = "USD"
        self.combo_price_currency.currentIndexChanged.connect(self._on_price_currency_changed)
        self.input_price_in = QLineEdit("0.15")
        self.input_price_in.setFixedWidth(86)
        self.input_price_out = QLineEdit("0.60")
        self.input_price_out.setFixedWidth(86)
        self.lbl_price_hint = QLabel("当前参考: 输入 $0.15 / 输出 $0.60 (每百万 tokens)")
        self.lbl_price_hint.setStyleSheet("color: #a49cb8; font-size: 11px;")
        price_h.addWidget(self.combo_price_currency)
        price_h.addWidget(QLabel("输入:"))
        price_h.addWidget(self.input_price_in)
        price_h.addWidget(QLabel("输出:"))
        price_h.addWidget(self.input_price_out)
        price_h.addWidget(self.lbl_price_hint, 1)
        box_tok_l.addLayout(price_h, 3, 1, 1, 3)

        box_tok_l.addWidget(QLabel("接口真实余额:"), 4, 0)
        self.lbl_api_balance = QLabel("未查询（支持 OpenRouter 及部分兼容中转站）")
        self.lbl_api_balance.setStyleSheet("color: #8be9fd; font-size: 12px;")
        self.lbl_api_balance.setWordWrap(True)
        box_tok_l.addWidget(self.lbl_api_balance, 4, 1, 1, 2)

        self.btn_check_balance = QPushButton("查询余额")
        self.btn_check_balance.setObjectName("SecondaryBtn")
        self.btn_check_balance.setFixedWidth(96)
        self.btn_check_balance.setToolTip("向当前 API 接口查询账户真实剩余额度（OpenRouter / 兼容中转）")
        self.btn_check_balance.clicked.connect(self._check_balance_async)
        box_tok_l.addWidget(self.btn_check_balance, 4, 3)

        lbl_tok_disclaimer = QLabel("注：以上 Token 统计与费用预估仅作大致参考，不作为官方实际账单依据（实际扣费请以各 API 平台账单为准）。")
        lbl_tok_disclaimer.setWordWrap(True)
        lbl_tok_disclaimer.setStyleSheet("color: #f1fa8c; font-size: 11px;")
        box_tok_l.addWidget(lbl_tok_disclaimer, 5, 0, 1, 4)

        layout.addWidget(box_tok)
        layout.addStretch()

    # ==========================
    # Tab 2: Core & Perception
    # ==========================
    def _build_general_tab(self):
        layout = self._create_scroll_tab(self.tab_general)
        layout.addWidget(self._create_sense_box())

        # Screen capture scope & Dev Demo features
        box_dev = QGroupBox("隐私截屏范围与桌宠交互 (Dev 实验性功能)")
        box_dev_l = QGridLayout(box_dev)
        box_dev_l.setSpacing(10)
        box_dev_l.setColumnStretch(1, 1)

        box_dev_l.addWidget(QLabel("截屏读取范围:"), 0, 0)
        self.combo_capture_mode = QComboBox()
        self.combo_capture_mode.addItem("主屏幕 (默认)", "primary")
        self.combo_capture_mode.addItem("所有屏幕拼接 (多屏全景)", "all_screens")
        self.combo_capture_mode.addItem("副屏幕 (第 2 块屏幕)", "monitor_2")
        self.combo_capture_mode.addItem("仅当前活跃窗口 (保护其他隐私)", "active_window")
        self.combo_capture_mode.addItem("自定义框选矩形区域", "custom_region")
        box_dev_l.addWidget(self.combo_capture_mode, 0, 1, 1, 2)

        self.btn_select_region = QPushButton("框选屏幕区域")
        self.btn_select_region.setObjectName("SecondaryBtn")
        self.btn_select_region.clicked.connect(self._open_region_selector)
        box_dev_l.addWidget(self.btn_select_region, 0, 3)

        self.lbl_custom_region = QLabel("当前框选区域: 未设置")
        self.lbl_custom_region.setStyleSheet("color: #a49cb8; font-size: 11px;")
        box_dev_l.addWidget(self.lbl_custom_region, 1, 0, 1, 4)

        self.chk_walk_enabled = QCheckBox("开启桌面水平漫步 (慢走 / 快走)")
        self.chk_jetpack_enabled = QCheckBox("开启喷气背包全屏飞行 (跨高度焦点巡逻)")
        move_h = QHBoxLayout()
        move_h.setSpacing(24)
        move_h.addWidget(self.chk_walk_enabled)
        move_h.addWidget(self.chk_jetpack_enabled)
        move_h.addStretch()
        box_dev_l.addLayout(move_h, 2, 0, 1, 4)

        self.combo_gravity = QComboBox()
        for mode, title in MODE_TITLES.items():
            self.combo_gravity.addItem(title, mode)
        box_dev_l.addWidget(QLabel("重力模式:"), 3, 0)
        box_dev_l.addWidget(self.combo_gravity, 3, 1, 1, 2)

        self.chk_ai_intent = QCheckBox("让 AI 自己决定看哪里、去哪里、做什么动作 (点评时顺带决定，不额外消耗请求)")
        box_dev_l.addWidget(self.chk_ai_intent, 4, 0, 1, 4)
        self.chk_ai_idle_think = QCheckBox("自由活动：没人理她时自己决定做什么 (会额外发送少量纯文字请求)")
        self.spin_ai_idle_minutes = QSpinBox()
        self.spin_ai_idle_minutes.setRange(2, 120)
        self.spin_ai_idle_minutes.setSuffix(" 分钟一次")
        idle_h = QHBoxLayout()
        idle_h.addWidget(self.chk_ai_idle_think)
        idle_h.addWidget(self.spin_ai_idle_minutes)
        idle_h.addStretch()
        box_dev_l.addLayout(idle_h, 5, 0, 1, 4)
        self.chk_ai_intent.toggled.connect(lambda on: (self.chk_ai_idle_think.setEnabled(on), self.spin_ai_idle_minutes.setEnabled(on)))

        layout.addWidget(box_dev)

        # Dedicated Dev Experimental Box (Default OFF, Disclaimer Required)
        box_dev_agent = QGroupBox("Dev 实验性功能：桌面互动与 Agent 控制（默认关闭 · 需免责确认）")
        box_dev_agent_l = QGridLayout(box_dev_agent)

        self._dev_disclaimer_accepted = bool(self.config_mgr.get("dev_agent_disclaimer_accepted", False))
        self.chk_dev_agent_enabled = QCheckBox("启用 Dev 桌面互动与 Agent 实验功能 (窗口物理互动 / 屏幕指点 / 受控点击)")
        self.chk_dev_agent_enabled.toggled.connect(self._on_dev_agent_toggled)
        box_dev_agent_l.addWidget(self.chk_dev_agent_enabled, 0, 0, 1, 4)

        box_dev_agent_l.addWidget(QLabel("点击控制权限级别:"), 1, 0)
        self.combo_dev_permission = QComboBox()
        self.combo_dev_permission.addItem("只看不点 (最安全 · 只圈出位置，不会有真实点击)", "observe_only")
        self.combo_dev_permission.addItem("每次都问我 (推荐 · 圈出位置，您点头才点)", "confirm_each")
        self.combo_dev_permission.addItem("您答应后倒数 3 秒自动点 (仅浏览器和播放器 · 其余仍先问)", "trusted_auto")
        box_dev_agent_l.addWidget(self.combo_dev_permission, 1, 1, 1, 2)

        self.btn_dev_disclaimer = QPushButton("查看免责声明")
        self.btn_dev_disclaimer.setObjectName("SecondaryBtn")
        self.btn_dev_disclaimer.clicked.connect(self._show_dev_disclaimer_readonly)
        box_dev_agent_l.addWidget(self.btn_dev_disclaimer, 1, 3)

        self.chk_window_interaction = QCheckBox("开启窗口边缘物理交互 (多窗口顶部站立跟随、贴窗边偷窥)")
        self.chk_window_carry = QCheckBox("开启趣味互动：扛着窗口跑 / 推走活跃窗口 (支持一键归位)")
        win_h = QHBoxLayout()
        win_h.setSpacing(24)
        win_h.addWidget(self.chk_window_interaction)
        win_h.addWidget(self.chk_window_carry)
        win_h.addStretch()
        box_dev_agent_l.addLayout(win_h, 2, 0, 1, 4)

        lbl_dev_note = QLabel("她看到想点开的东西会先说出来，您回一句「那你看看」她才去点，倒数时按 Esc 或点「取消」都能停。您的话提到屏幕上的东西时，会随这句话发送一张当前窗口的截图；隐私窗口不发送也不点。右键「窗口互动」里可以一键急停，或把窗口放回原位。")
        lbl_dev_note.setWordWrap(True)
        lbl_dev_note.setStyleSheet("color: #9e96b8; font-size: 11px;")
        box_dev_agent_l.addWidget(lbl_dev_note, 3, 0, 1, 4)

        layout.addWidget(box_dev_agent)
        layout.addStretch()

    # ==========================
    # Tab 3: Voice & Appearance
    # ==========================
    def _build_voice_tab(self):
        layout = self._create_scroll_tab(self.tab_voice)

        # 0. Pet Render Mode Box (Dynamic / Classic Static)
        box_mode = QGroupBox("桌宠立绘模式（动态 / 经典静态自由切换）")
        box_mode_l = QHBoxLayout(box_mode)
        box_mode_l.addWidget(QLabel("当前立绘模式:"))
        self.combo_pet_mode = QComboBox()
        self.combo_pet_mode.addItem("动态立绘模式 (60 FPS 动作交互 · 漫步 · 躲墙角)", "dynamic")
        self.combo_pet_mode.addItem("经典静态立绘模式 (轻量化 · 支持自定义立绘工坊)", "static")
        self.combo_pet_mode.currentIndexChanged.connect(self._on_pet_mode_changed)
        box_mode_l.addWidget(self.combo_pet_mode, 1)
        self.lbl_pet_mode_hint = QLabel("保存后立即热切换，无需重启程序")
        self.lbl_pet_mode_hint.setStyleSheet("color: #9e96b8; font-size: 11px;")
        box_mode_l.addWidget(self.lbl_pet_mode_hint)
        layout.addWidget(box_mode)

        # 3. Voice & Appearance Box
        box_voice = QGroupBox("语音播报 (TTS) 与桌宠外观")
        box_voice_l = QGridLayout(box_voice)

        voice_toggle_row = QVBoxLayout()
        voice_toggle_row.setSpacing(6)
        self.chk_tts = QCheckBox("开启语音")
        sprite_bubble_row = QHBoxLayout()
        sprite_bubble_row.setSpacing(20)
        self.chk_enable_sprite = QCheckBox("显示桌宠立绘 (关闭可省电省内存，仅保留托盘与语音)")
        self.chk_enable_sprite.toggled.connect(self._on_sprite_toggle_changed)
        self.chk_enable_bubble = QCheckBox("显示桌面吐槽气泡框")
        self.chk_quick_replies = QCheckBox("气泡下显示快捷回复")
        self.chk_quick_replies.setToolTip("她说话时顺便给出两三句你可以直接点的回话，点一下就能接着聊。\n每点一次会像打字回复一样请求一次 AI。")
        self.chk_enable_bubble.toggled.connect(self.chk_quick_replies.setEnabled)
        sprite_bubble_row.addWidget(self.chk_enable_sprite)
        sprite_bubble_row.addWidget(self.chk_enable_bubble)
        sprite_bubble_row.addWidget(self.chk_quick_replies)
        sprite_bubble_row.addStretch()
        voice_toggle_row.addWidget(self.chk_tts)
        voice_toggle_row.addLayout(sprite_bubble_row)
        box_voice_l.addLayout(voice_toggle_row, 0, 0, 1, 3)

        # TTS Engine selector
        box_voice_l.addWidget(QLabel("语音引擎类型:"), 1, 0)
        self.combo_tts_engine = QComboBox()
        self.combo_tts_engine.addItem("Edge-TTS (微软云端神经网络 / 免费免配置)", "edge_tts")
        self.combo_tts_engine.addItem("Gemini 3.8 Flash TTS (Google 官方拟真创意音色 · 极速)", "gemini_tts")
        self.combo_tts_engine.addItem("HachiMic 哈基麦 (本地免费声音复刻 / 哈基米预设)", "hachimic")
        self.combo_tts_engine.addItem("自定义兼容接口 (GPT-SoVITS / CosyVoice / Fish Audio / OpenAI)", "openai_tts")
        self.combo_tts_engine.currentIndexChanged.connect(self._on_tts_engine_changed)
        box_voice_l.addWidget(self.combo_tts_engine, 1, 1, 1, 2)

        # Voice options (populated dynamically based on engine)
        self.lbl_voice_choice = QLabel("语音音色:")
        box_voice_l.addWidget(self.lbl_voice_choice, 2, 0)
        self.combo_voice = QComboBox()
        for v_id, label in TTS_VOICES:
            self.combo_voice.addItem(label, v_id)
        self.combo_voice.currentIndexChanged.connect(self._on_voice_changed)
        box_voice_l.addWidget(self.combo_voice, 2, 1)

        self.btn_test_tts = QPushButton("试听发音")
        self.btn_test_tts.setObjectName("SecondaryBtn")
        self.btn_test_tts.clicked.connect(self._test_voice)
        box_voice_l.addWidget(self.btn_test_tts, 2, 2)

        # Gemini-TTS Model options
        self.lbl_gemini_model = QLabel("Gemini TTS 模型:")
        self.combo_gemini_model = QComboBox()
        for m_id, label in GEMINI_TTS_MODELS:
            self.combo_gemini_model.addItem(label, m_id)
        box_voice_l.addWidget(self.lbl_gemini_model, 3, 0)
        box_voice_l.addWidget(self.combo_gemini_model, 3, 1, 1, 2)

        # Custom Edge-TTS input
        self.lbl_custom_voice = QLabel("自定义音色代码:")
        self.input_custom_voice = QLineEdit()
        self.input_custom_voice.setPlaceholderText("例如: zh-TW-HsiaoChenNeural 或 ja-JP-NanamiNeural")
        box_voice_l.addWidget(self.lbl_custom_voice, 4, 0)
        box_voice_l.addWidget(self.input_custom_voice, 4, 1, 1, 2)

        # Rate slider
        self.lbl_rate = QLabel("语音语速:")
        box_voice_l.addWidget(self.lbl_rate, 5, 0)
        rate_box = QHBoxLayout()
        self.slider_rate = QSlider(Qt.Orientation.Horizontal)
        self.slider_rate.setRange(-30, 50)
        self.slider_rate.setValue(10)
        self.lbl_rate_val = QLabel("+10%")
        self.slider_rate.valueChanged.connect(lambda v: self.lbl_rate_val.setText(f"{v:+d}%"))
        rate_box.addWidget(self.slider_rate)
        rate_box.addWidget(self.lbl_rate_val)
        box_voice_l.addLayout(rate_box, 5, 1, 1, 2)

        # Pitch slider
        self.lbl_pitch = QLabel("语音语调 (音高):")
        box_voice_l.addWidget(self.lbl_pitch, 6, 0)
        pitch_box = QHBoxLayout()
        self.slider_pitch = QSlider(Qt.Orientation.Horizontal)
        self.slider_pitch.setRange(-20, 30)
        self.slider_pitch.setValue(10)
        self.lbl_pitch_val = QLabel("+10Hz")
        self.slider_pitch.valueChanged.connect(lambda v: self.lbl_pitch_val.setText(f"{v:+d}Hz"))
        pitch_box.addWidget(self.slider_pitch)
        pitch_box.addWidget(self.lbl_pitch_val)
        box_voice_l.addLayout(pitch_box, 6, 1, 1, 2)

        # Volume slider (applies to all TTS engines)
        self.lbl_volume = QLabel("语音播报音量:")
        box_voice_l.addWidget(self.lbl_volume, 7, 0)
        vol_box = QHBoxLayout()
        self.slider_volume = QSlider(Qt.Orientation.Horizontal)
        self.slider_volume.setRange(0, 100)
        self.slider_volume.setValue(100)
        self.lbl_volume_val = QLabel("100%")
        self.slider_volume.valueChanged.connect(lambda v: self.lbl_volume_val.setText(f"{v}%"))
        vol_box.addWidget(self.slider_volume)
        vol_box.addWidget(self.lbl_volume_val)
        box_voice_l.addLayout(vol_box, 7, 1, 1, 2)

        # Custom TTS API fields (OpenAI / GPT-SoVITS)
        self.lbl_tts_url = QLabel("TTS API 接口地址:")
        self.input_tts_url = QLineEdit()
        self.input_tts_url.setPlaceholderText("例如: http://127.0.0.1:9880/v1/audio/speech 或 http://localhost:5000/tts")
        box_voice_l.addWidget(self.lbl_tts_url, 8, 0)
        box_voice_l.addWidget(self.input_tts_url, 8, 1, 1, 2)

        self.lbl_tts_key = QLabel("TTS API Key (可选):")
        self.input_tts_key = QLineEdit()
        self.input_tts_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_tts_key.setPlaceholderText("本地服务通常留空；第三方服务填入 Key")
        box_voice_l.addWidget(self.lbl_tts_key, 9, 0)
        box_voice_l.addWidget(self.input_tts_key, 9, 1, 1, 2)

        self.lbl_tts_model = QLabel("TTS 模型/音色 (可选):")
        self.input_tts_model = QLineEdit()
        self.input_tts_model.setPlaceholderText("例如: default / tts-1 / cosyvoice")
        box_voice_l.addWidget(self.lbl_tts_model, 10, 0)
        box_voice_l.addWidget(self.input_tts_model, 10, 1, 1, 2)

        self.lbl_gemini_hint = QLabel("提示: 自动复用上方配置的 Gemini API Key，采用 Google 最新端到端原生拟真音色！")
        self.lbl_gemini_hint.setStyleSheet("color: #ff94ba; font-size: 11px;")
        box_voice_l.addWidget(self.lbl_gemini_hint, 11, 0, 1, 3)

        # HachiMic (哈基麦本地声音工作室) controls
        self._hachimic_voices = [("kimi", "预设音色1-哈基米 (kimi)")]
        self.hachimic_panel = QWidget()
        hm_vbox = QVBoxLayout(self.hachimic_panel)
        hm_vbox.setContentsMargins(0, 0, 0, 0)
        hm_vbox.setSpacing(6)
        hm_row = QHBoxLayout()
        hm_row.setContentsMargins(0, 0, 0, 0)
        hm_row.addWidget(QLabel("HachiMic 地址:"))
        self.input_hachimic_url = QLineEdit()
        self.input_hachimic_url.setPlaceholderText("http://127.0.0.1:8794")
        hm_row.addWidget(self.input_hachimic_url)
        self.btn_refresh_hachimic = QPushButton("刷新音色")
        self.btn_refresh_hachimic.setObjectName("SecondaryBtn")
        self.btn_refresh_hachimic.clicked.connect(self._refresh_hachimic_voices)
        hm_row.addWidget(self.btn_refresh_hachimic)
        hm_vbox.addLayout(hm_row)
        self.lbl_hachimic_hint = QLabel("提示: 请先在本地启动 HachiMic 哈基麦（默认 8794 端口），可点「刷新音色」读取已复刻角色。")
        self.lbl_hachimic_hint.setStyleSheet("color: #9dd6ff; font-size: 11px;")
        hm_vbox.addWidget(self.lbl_hachimic_hint)
        box_voice_l.addWidget(self.hachimic_panel, 11, 0, 1, 3)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(80)
        self._preview_timer.timeout.connect(self._emit_appearance_preview)

        box_voice_l.addWidget(QLabel("桌宠立绘高度:"), 12, 0)
        size_box = QHBoxLayout()
        self.slider_height = QSlider(Qt.Orientation.Horizontal)
        self.slider_height.setRange(80, 600)
        self.spin_height = QSpinBox()
        self.spin_height.setRange(80, 600)
        self.spin_height.setSuffix(" px")
        self.spin_height.setFixedWidth(92)
        self._bind_slider_spin(self.slider_height, self.spin_height)
        size_box.addWidget(self.slider_height)
        size_box.addWidget(self.spin_height)
        box_voice_l.addLayout(size_box, 12, 1, 1, 2)

        box_voice_l.addWidget(QLabel("对话泡泡大小:"), 13, 0)
        bscale_box = QHBoxLayout()
        self.slider_bubble_scale = QSlider(Qt.Orientation.Horizontal)
        self.slider_bubble_scale.setRange(50, 250)
        self.spin_bubble_scale = QSpinBox()
        self.spin_bubble_scale.setRange(50, 250)
        self.spin_bubble_scale.setSuffix("%")
        self.spin_bubble_scale.setFixedWidth(92)
        self._bind_slider_spin(self.slider_bubble_scale, self.spin_bubble_scale)
        bscale_box.addWidget(self.slider_bubble_scale)
        bscale_box.addWidget(self.spin_bubble_scale)
        box_voice_l.addLayout(bscale_box, 13, 1, 1, 2)

        box_voice_l.addWidget(QLabel("对话文字大小:"), 14, 0)
        bfont_box = QHBoxLayout()
        self.slider_bubble_font = QSlider(Qt.Orientation.Horizontal)
        self.slider_bubble_font.setRange(7, 28)
        self.spin_bubble_font = QSpinBox()
        self.spin_bubble_font.setRange(7, 28)
        self.spin_bubble_font.setSuffix(" pt")
        self.spin_bubble_font.setFixedWidth(92)
        self._bind_slider_spin(self.slider_bubble_font, self.spin_bubble_font)
        bfont_box.addWidget(self.slider_bubble_font)
        bfont_box.addWidget(self.spin_bubble_font)
        box_voice_l.addLayout(bfont_box, 14, 1, 1, 2)

        box_voice_l.addWidget(QLabel("动态立绘帧率调整:"), 15, 0)
        fps_box = QHBoxLayout()
        self.slider_fps = QSlider(Qt.Orientation.Horizontal)
        self.slider_fps.setRange(8, 24)
        current_fps = int(self.config_mgr.get("dynamic_fps", 15))
        self.slider_fps.setValue(current_fps)
        self.lbl_fps_val = QLabel(f"{current_fps} FPS ({current_fps/12.0:.2f}x 动作倍速)")
        self.slider_fps.valueChanged.connect(
            lambda v: self.lbl_fps_val.setText(f"{v} FPS ({v/12.0:.2f}x 动作倍速)")
        )
        fps_box.addWidget(self.slider_fps)
        fps_box.addWidget(self.lbl_fps_val)
        box_voice_l.addLayout(fps_box, 15, 1, 1, 2)

        box_voice_l.addWidget(QLabel("动态内存优化模式:"), 16, 0)
        self.chk_low_mem = QCheckBox("启用低内存优化 (勾选=12 FPS 轻量图集；取消勾选=24 FPS 丝滑高帧率全图)")
        self.chk_low_mem.setChecked(bool(self.config_mgr.get("dynamic_low_memory_mode", True)))
        box_voice_l.addWidget(self.chk_low_mem, 16, 1, 1, 2)

        box_voice_l.addWidget(QLabel("待机动画风格:"), 17, 0)
        self.combo_idle_style = QComboBox()
        self.combo_idle_style.addItem("原版动态立绘（默认）", "classic")
        self.combo_idle_style.addItem("Live2D 待机（预渲染 · 呼吸/眨眼/摇尾/眼神）", "live2d")
        self.combo_idle_style.addItem("Live2D 实时（实验性 · 转头/摸头/口型/物理）", "live2d_rt")
        self._select_idle_style(self.config_mgr.get("dynamic_idle_style", "classic"))
        box_voice_l.addWidget(self.combo_idle_style, 17, 1, 1, 2)

        layout.addWidget(box_voice)
        layout.addWidget(self._create_local_tts_launcher_box())
        layout.addWidget(self._create_asr_box())
        layout.addStretch()

    def _detect_local_tts_dir(self, kind: str) -> str:
        app_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        parent_root = os.path.dirname(app_root)
        if kind == "ronova":
            saved = (self.input_ronova_dir.text().strip() if hasattr(self, "input_ronova_dir") else "") or self.config_mgr.get("ronova_tts_dir", "")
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
            saved = (self.input_hachimic_dir.text().strip() if hasattr(self, "input_hachimic_dir") else "") or self.config_mgr.get("hachimic_dir", "")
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

    def _create_local_tts_launcher_box(self):
        box = QGroupBox("本地语音服务 · 一键启动（若娜瓦 CosyVoice 3 / HachiMic）")
        vbox = QVBoxLayout(box)
        vbox.setSpacing(8)

        # Row 1: 若娜瓦语音 (CosyVoice-Ronova)
        row_ronova = QHBoxLayout()
        lbl_r = QLabel("若娜瓦语音:")
        lbl_r.setFixedWidth(96)
        row_ronova.addWidget(lbl_r)
        self.input_ronova_dir = QLineEdit()
        self.input_ronova_dir.setPlaceholderText("自动探测 CosyVoice-Ronova 目录，或点「浏览」指定")
        row_ronova.addWidget(self.input_ronova_dir)
        btn_r_browse = QPushButton("浏览")
        btn_r_browse.setObjectName("SecondaryBtn")
        btn_r_browse.clicked.connect(self._browse_ronova_dir)
        row_ronova.addWidget(btn_r_browse)
        btn_r_start = QPushButton("一键启动")
        btn_r_start.clicked.connect(self._launch_ronova_tts)
        row_ronova.addWidget(btn_r_start)
        btn_r_web = QPushButton("控制台")
        btn_r_web.setObjectName("SecondaryBtn")
        btn_r_web.clicked.connect(lambda: self._open_url("http://127.0.0.1:9880"))
        row_ronova.addWidget(btn_r_web)
        vbox.addLayout(row_ronova)

        # Row 2: HachiMic 哈基麦
        row_hm = QHBoxLayout()
        lbl_h = QLabel("HachiMic 哈基麦:")
        lbl_h.setFixedWidth(96)
        row_hm.addWidget(lbl_h)
        self.input_hachimic_dir = QLineEdit()
        self.input_hachimic_dir.setPlaceholderText("自动探测 HachiMic 目录，或点「浏览」指定")
        row_hm.addWidget(self.input_hachimic_dir)
        btn_h_browse = QPushButton("浏览")
        btn_h_browse.setObjectName("SecondaryBtn")
        btn_h_browse.clicked.connect(self._browse_hachimic_dir)
        row_hm.addWidget(btn_h_browse)
        btn_h_start = QPushButton("一键启动")
        btn_h_start.clicked.connect(self._launch_hachimic_tts)
        row_hm.addWidget(btn_h_start)
        btn_h_web = QPushButton("工作室")
        btn_h_web.setObjectName("SecondaryBtn")
        btn_h_web.clicked.connect(lambda: self._open_url((self.input_hachimic_url.text().strip() or "http://127.0.0.1:8794")))
        row_hm.addWidget(btn_h_web)
        vbox.addLayout(row_hm)

        self.lbl_local_tts_status = QLabel("提示: 一键启动会自动在独立终端拉起本地服务，并将上方语音引擎切换为对应接口。")
        self.lbl_local_tts_status.setStyleSheet("color: #b7b3d6; font-size: 11px;")
        vbox.addWidget(self.lbl_local_tts_status)
        return box

    def _open_url(self, url: str):
        try:
            from PyQt6.QtGui import QDesktopServices
            from PyQt6.QtCore import QUrl
            QDesktopServices.openUrl(QUrl(url))
        except Exception as e:
            QMessageBox.warning(self, "提示", f"无法打开地址 {url}: {e}")

    def _browse_ronova_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择 CosyVoice-Ronova 目录", self.input_ronova_dir.text().strip() or "")
        if d:
            self.input_ronova_dir.setText(d)

    def _browse_hachimic_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择 HachiMic (哈基麦) 目录", self.input_hachimic_dir.text().strip() or "")
        if d:
            self.input_hachimic_dir.setText(d)

    def _launch_ronova_tts(self):
        import subprocess
        folder = self._detect_local_tts_dir("ronova")
        if not folder:
            QMessageBox.information(self, "未找到若娜瓦语音目录", "未检测到 CosyVoice-Ronova 目录，请先点击「浏览」选择包含 start_ronova.bat 的文件夹。")
            self._browse_ronova_dir()
            folder = self._detect_local_tts_dir("ronova")
            if not folder:
                return
        self.input_ronova_dir.setText(folder)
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
            self.lbl_local_tts_status.setText(f"已启动若娜瓦语音 ({folder})，已自动填入 http://127.0.0.1:9880/v1/audio/speech。")
            self.lbl_local_tts_status.setStyleSheet("color: #98f5b1; font-size: 11px;")
        except Exception as e:
            QMessageBox.warning(self, "启动失败", f"无法启动若娜瓦语音: {e}")

    def _launch_hachimic_tts(self):
        import subprocess
        folder = self._detect_local_tts_dir("hachimic")
        if not folder:
            msg = QMessageBox(self)
            msg.setWindowTitle("未找到 HachiMic 目录")
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setText("本机尚未检测到 HachiMic（哈基麦）目录。\n你可以选择已下载的本地目录，或打开 GitHub 页面下载。")
            btn_pick = msg.addButton("选择目录", QMessageBox.ButtonRole.AcceptRole)
            btn_gh = msg.addButton("打开 GitHub 下载", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("取消", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            if msg.clickedButton() == btn_pick:
                self._browse_hachimic_dir()
                folder = self._detect_local_tts_dir("hachimic")
                if not folder:
                    return
            elif msg.clickedButton() == btn_gh:
                self._open_url("https://github.com/Hajimi0721owo/HachiMic")
                return
            else:
                return

        self.input_hachimic_dir.setText(folder)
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
            self.lbl_local_tts_status.setText(f"已启动 HachiMic ({folder})，已切换引擎为 HachiMic（3.5 秒后自动刷新音色）。")
            self.lbl_local_tts_status.setStyleSheet("color: #98f5b1; font-size: 11px;")
            QTimer.singleShot(3500, self._refresh_hachimic_voices)
        except Exception as e:
            QMessageBox.warning(self, "启动失败", f"无法启动 HachiMic: {e}")

    def _select_idle_style(self, style):
        idx = self.combo_idle_style.findData(str(style or "classic").strip().lower())
        self.combo_idle_style.setCurrentIndex(idx if idx >= 0 else 0)

    def _show_dev_disclaimer_readonly(self):
        from perception.desktop_actor import DEV_DISCLAIMER_TEXT
        QMessageBox.information(self, "Dev 实验性功能 · 安全与免责声明", DEV_DISCLAIMER_TEXT)

    def _on_dev_agent_toggled(self, checked: bool):
        if checked and not getattr(self, "_dev_disclaimer_accepted", False):
            from perception.desktop_actor import DEV_DISCLAIMER_TEXT
            msg = QMessageBox(self)
            msg.setWindowTitle("Dev 实验性功能 · 安全与免责声明")
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setText(DEV_DISCLAIMER_TEXT)
            btn_ok = msg.addButton("我已知晓并同意", QMessageBox.ButtonRole.AcceptRole)
            btn_cancel = msg.addButton("取消", QMessageBox.ButtonRole.RejectRole)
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

    def _sync_dev_agent_controls(self):
        dev_on = bool(hasattr(self, "chk_dev_agent_enabled") and self.chk_dev_agent_enabled.isChecked())
        is_dyn = (self.combo_pet_mode.currentData() == "dynamic") if hasattr(self, "combo_pet_mode") else self.is_dynamic
        if hasattr(self, "combo_dev_permission"):
            self.combo_dev_permission.setEnabled(dev_on)
        for w_name in ("chk_window_interaction", "chk_window_carry"):
            w = getattr(self, w_name, None)
            if w is not None:
                w.setEnabled(dev_on and is_dyn)

    def _on_pet_mode_changed(self):
        mode = self.combo_pet_mode.currentData() if hasattr(self, "combo_pet_mode") else "dynamic"
        is_dyn = (mode == "dynamic")
        self.is_dynamic = is_dyn
        for w_name in ("slider_fps", "chk_low_mem", "chk_walk_enabled", "chk_jetpack_enabled", "combo_gravity",
                       "chk_ai_intent", "chk_ai_idle_think", "spin_ai_idle_minutes"):
            w = getattr(self, w_name, None)
            if w is not None:
                w.setEnabled(is_dyn)
        if hasattr(self, "chk_ai_intent"):
            on = is_dyn and self.chk_ai_intent.isChecked()
            self.chk_ai_idle_think.setEnabled(on)
            self.spin_ai_idle_minutes.setEnabled(on)
        self._sync_dev_agent_controls()
        if hasattr(self, "lbl_pet_mode_hint"):
            if is_dyn:
                self.lbl_pet_mode_hint.setText("动态模式：支持动作序列、漫步与躲墙角；保存即热切换")
            else:
                self.lbl_pet_mode_hint.setText("静态模式：可使用「立绘与表情工坊」自定义立绘；保存即热切换")

    def _create_sense_box(self) -> QGroupBox:
        box_sense = QGroupBox("自动感知与场景设置")
        box_sense_l = QGridLayout(box_sense)

        self.chk_auto = QCheckBox("启用全自动感知模式（定时巡逻屏幕与活跃窗口）")
        box_sense_l.addWidget(self.chk_auto, 0, 0, 1, 2)

        box_sense_l.addWidget(QLabel("自动锐评冷却时间:"), 1, 0)
        cooldown_box = QHBoxLayout()
        self.slider_cooldown = QSlider(Qt.Orientation.Horizontal)
        self.slider_cooldown.setRange(15, 120)
        self.lbl_cooldown_val = QLabel("45 秒")
        self.slider_cooldown.valueChanged.connect(lambda v: self.lbl_cooldown_val.setText(f"{v} 秒"))
        cooldown_box.addWidget(self.slider_cooldown)
        cooldown_box.addWidget(self.lbl_cooldown_val)
        box_sense_l.addLayout(cooldown_box, 1, 1)

        box_sense_l.addWidget(QLabel("气泡停留基础时长:"), 2, 0)
        bubble_box = QHBoxLayout()
        self.slider_bubble = QSlider(Qt.Orientation.Horizontal)
        self.slider_bubble.setRange(4, 30)
        self.lbl_bubble_val = QLabel("8 秒 (开启语音时自动同步延展)")
        self.slider_bubble.valueChanged.connect(lambda v: self.lbl_bubble_val.setText(f"{v} 秒 (开启语音时自动同步延展)"))
        bubble_box.addWidget(self.slider_bubble)
        bubble_box.addWidget(self.lbl_bubble_val)
        box_sense_l.addLayout(bubble_box, 2, 1)

        scene_h = QHBoxLayout()
        self.chk_game = QCheckBox("打游戏战况锐评")
        self.chk_video = QCheckBox("看视频/直播弹幕互动")
        self.chk_work = QCheckBox("码字/写代码摸鱼抓包")
        scene_h.addWidget(self.chk_game)
        scene_h.addWidget(self.chk_video)
        scene_h.addWidget(self.chk_work)
        box_sense_l.addLayout(scene_h, 3, 0, 1, 2)

        self.chk_autostart = QCheckBox("开机自动在后台启动哈Gemi (Windows 自启动)")
        self.chk_with_antigravity = QCheckBox("打开 Antigravity 时自动启动哈Gemi")
        self.chk_with_antigravity.setToolTip("登录 Windows 后在后台等 Antigravity 打开，再把哈Gemi 叫出来。\n关闭 Antigravity 不会关掉哈Gemi；手动退出哈Gemi 后，下次重新打开 Antigravity 时才会再启动。")
        self.chk_with_antigravity.setVisible(sys.platform == "win32")
        autostart_v = QVBoxLayout()
        autostart_v.addWidget(self.chk_autostart)
        autostart_v.addWidget(self.chk_with_antigravity)
        box_sense_l.addLayout(autostart_v, 4, 0, 1, 2)

        self.chk_memory = QCheckBox("开启长期记忆 (记住最近的对话和你告诉她的事，保存在本机)")
        self.chk_memory.setToolTip("关掉后不再记新的，也不会想起以前的事；已经记下的会留着，可以在右边删除。")
        memory_row = QHBoxLayout()
        memory_row.addWidget(self.chk_memory)
        btn_notes = QPushButton("她记得的事…")
        btn_notes.setObjectName("SecondaryBtn")
        btn_notes.clicked.connect(self._show_long_memory)
        memory_row.addWidget(btn_notes)
        memory_row.addStretch()
        self.chk_memory_all = QCheckBox("什么都记：也记她看到的队伍、视频、UP 主，和你告诉她的个人信息 (只存本机)")
        self.chk_memory_all.setToolTip("打开前请先看声明。默认关闭。")
        self.chk_memory_all.clicked.connect(self._on_memory_all)
        self.chk_memory.toggled.connect(self.chk_memory_all.setEnabled)
        btn_memory_terms = QPushButton("查看声明")
        btn_memory_terms.setObjectName("SecondaryBtn")
        btn_memory_terms.clicked.connect(lambda: QMessageBox.information(self, "什么都记 · 说明与免责声明", EVERYTHING_CONSENT))
        all_row = QHBoxLayout()
        all_row.addWidget(self.chk_memory_all)
        all_row.addWidget(btn_memory_terms)
        all_row.addStretch()
        memory_v = QVBoxLayout()
        memory_v.addLayout(memory_row)
        memory_v.addLayout(all_row)
        box_sense_l.addLayout(memory_v, 5, 0, 1, 2)

        self.chk_auto_update = QCheckBox("启动时自动检查新版本与最新公告 (GitHub Releases)")
        box_sense_l.addWidget(self.chk_auto_update, 6, 0, 1, 2)

        box_sense_l.addWidget(QLabel("发现新版本时策略:"), 7, 0)
        self.combo_auto_update_mode = QComboBox()
        self.combo_auto_update_mode.addItem("自动下载并提示是否立即更新 (推荐 · 默认)", "download_prompt")
        self.combo_auto_update_mode.addItem("仅通知 (弹出更新公告，手动决定是否下载)", "notify_only")
        self.combo_auto_update_mode.addItem("自动下载并立即安装更新 (静默覆盖重启)", "download_and_install")
        box_sense_l.addWidget(self.combo_auto_update_mode, 7, 1)

        self.chk_smart_talk = QCheckBox("看情况说话（没有新鲜事就少说，人离开电脑就先不说）")
        self.chk_smart_talk.setToolTip(
            "一直停在同一件事上时，她会逐渐拉长间隔；换了新内容就恢复上面的冷却时间。\n"
            "看了画面觉得没什么可说时，她会安静，最多连续安静 4 次。\n"
            "3 分钟没碰键盘鼠标就先不点评（看视频、打游戏除外）。\n"
            "双击她、按快捷键或回复她时，她一定会回应。")
        box_sense_l.addWidget(self.chk_smart_talk, 8, 0, 1, 2)
        return box_sense

    def _create_asr_box(self) -> QGroupBox:
        box_asr = QGroupBox("语音输入 (自定义快捷键 / 右键长按立绘)")
        box_asr_l = QGridLayout(box_asr)
        box_asr_l.setSpacing(10)
        box_asr_l.setColumnStretch(1, 1)

        box_asr_l.addWidget(QLabel("语音识别引擎:"), 0, 0)
        self.combo_asr_provider = QComboBox()
        self.combo_asr_provider.addItem("腾讯云一句话识别 (需填下方密钥)", "tencent")
        self.combo_asr_provider.addItem("Gemini 原生听写 (直接传音频给 Gemini，免配 ASR 密钥)", "gemini_audio")
        self.combo_asr_provider.addItem("本地离线 ASR (faster-whisper，参考 Coopanion)", "local_asr")
        box_asr_l.addWidget(self.combo_asr_provider, 0, 1, 1, 3)

        box_asr_l.addWidget(QLabel("语音输入快捷键:"), 1, 0)
        hk_h = QHBoxLayout()
        hk_h.setSpacing(8)
        self.key_voice_hotkey = QKeySequenceEdit()
        self.key_voice_hotkey.setMaximumSequenceLength(1)
        self.key_voice_hotkey.setStyleSheet("background-color: #161224; color: #f8f9fa; border: 1px solid #3d335c; border-radius: 6px; padding: 6px 10px;")
        self.key_voice_hotkey.setToolTip("点击输入框后直接按下想要设置的快捷键组合（如 Ctrl+F1、Alt+V、F2）")
        hk_h.addWidget(self.key_voice_hotkey, 1)

        btn_reset_hk = QPushButton("恢复默认")
        btn_reset_hk.setObjectName("SecondaryBtn")
        btn_reset_hk.setFixedWidth(96)
        btn_reset_hk.clicked.connect(lambda: self.key_voice_hotkey.setKeySequence(QKeySequence("Ctrl+F1")))
        hk_h.addWidget(btn_reset_hk)
        box_asr_l.addLayout(hk_h, 1, 1, 1, 3)

        box_asr_l.addWidget(QLabel("腾讯云 SecretId:"), 2, 0)
        self.input_tencent_secret_id = QLineEdit()
        self.input_tencent_secret_id.setPlaceholderText("腾讯云 API 密钥管理中的 SecretId")
        box_asr_l.addWidget(self.input_tencent_secret_id, 2, 1, 1, 3)
        box_asr_l.addWidget(QLabel("腾讯云 SecretKey:"), 3, 0)
        self.input_tencent_secret_key = QLineEdit()
        self.input_tencent_secret_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.input_tencent_secret_key.setPlaceholderText("腾讯云 API 密钥管理中的 SecretKey")
        box_asr_l.addWidget(self.input_tencent_secret_key, 3, 1, 1, 3)

        # Tencent Cloud console link and copy button
        tencent_link_h = QHBoxLayout()
        lbl_tencent_url = QLabel("腾讯云密钥控制台: <a href='https://console.cloud.tencent.com/cam/capi' style='color:#ff7aa6;'>https://console.cloud.tencent.com/cam/capi</a>")
        lbl_tencent_url.setOpenExternalLinks(True)
        lbl_tencent_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        tencent_link_h.addWidget(lbl_tencent_url)

        btn_copy_tencent = QPushButton("复制网址")
        btn_copy_tencent.setObjectName("SecondaryBtn")
        btn_copy_tencent.setFixedWidth(85)
        btn_copy_tencent.setToolTip("点击一键复制腾讯云 API 密钥控制台链接")
        btn_copy_tencent.clicked.connect(lambda: QApplication.clipboard().setText("https://console.cloud.tencent.com/cam/capi"))
        tencent_link_h.addWidget(btn_copy_tencent)
        tencent_link_h.addStretch()

        box_asr_l.addLayout(tencent_link_h, 4, 0, 1, 4)

        asr_hint = QLabel("按下快捷键开关录音，或直接在桌宠立绘上「右键长按」说话、松开结束；识别后自动发送。")
        asr_hint.setWordWrap(True)
        asr_hint.setStyleSheet("color: #a49cb8; font-size: 11px;")
        box_asr_l.addWidget(asr_hint, 5, 0, 1, 4)
        return box_asr

    # ==========================
    # Tab 2: Avatar & Outfits
    # ==========================
    def _build_avatar_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(16)

        desc = QLabel("在这里可以为哈Gemi的 4 套情绪表情上传自定义立绘。支持 PNG、JPG、WebP，可一键自动去除白色背景！")
        desc.setStyleSheet("color: #ff99bb; font-size: 12px;")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        self.outfit_cards = {}
        emotions = [
            ("confident", "自信傲娇 (默认站姿)", "avatar_standing.png", "日常元气站姿、傲娇嘴硬或调侃"),
            ("curious", "呆萌疑惑 (Q版抓头)", "avatar_bust.png", "盯——、摸鱼抓现行、感到疑惑"),
            ("shocked", "抱头震惊 (抓狂冒汗)", "avatar_shocked.png", "游戏离谱暴毙、下饭反转、弹幕刷问号"),
            ("relieved", "害羞擦汗 (无语扶额)", "avatar_relieved.png", "代码满屏报错、长吁短叹、感到无语")
        ]

        grid = QGridLayout()
        grid.setSpacing(14)

        for idx, (emo_key, title, default_fn, tip) in enumerate(emotions):
            card = QFrame()
            card.setStyleSheet("""
                QFrame {
                    background-color: #241d3d;
                    border: 1px solid #3d335c;
                    border-radius: 8px;
                    padding: 8px;
                }
            """)
            card_l = QVBoxLayout(card)
            card_l.setSpacing(6)

            lbl_t = QLabel(title)
            lbl_t.setStyleSheet("font-weight: bold; color: #ff7aa6; font-size: 13px;")
            card_l.addWidget(lbl_t)

            lbl_tip = QLabel(tip)
            lbl_tip.setStyleSheet("color: #a49cb8; font-size: 11px;")
            card_l.addWidget(lbl_tip)

            # Preview label
            lbl_prev = QLabel()
            lbl_prev.setFixedSize(140, 160)
            lbl_prev.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_prev.setStyleSheet("background-color: #171326; border-radius: 6px; border: 1px dashed #3d335c;")
            card_l.addWidget(lbl_prev, alignment=Qt.AlignmentFlag.AlignCenter)

            # Buttons
            btn_h = QHBoxLayout()
            btn_upload = QPushButton("更换图片")
            btn_upload.setObjectName("SecondaryBtn")
            btn_upload.clicked.connect(lambda checked=False, k=emo_key: self._upload_avatar(k))
            btn_h.addWidget(btn_upload)

            btn_reset = QPushButton("恢复默认")
            btn_reset.setObjectName("SecondaryBtn")
            btn_reset.clicked.connect(lambda checked=False, k=emo_key, df=default_fn: self._reset_avatar(k, df))
            btn_h.addWidget(btn_reset)
            card_l.addLayout(btn_h)

            row = idx // 2
            col = idx % 2
            grid.addWidget(card, row, col)

            self.outfit_cards[emo_key] = {
                "label_prev": lbl_prev,
                "filename": default_fn,
                "default_fn": default_fn
            }

        layout.addLayout(grid)
        scroll.setWidget(content)
        v = QVBoxLayout(self.tab_avatar)
        v.addWidget(scroll)

    # ==========================
    # Tab 3: Persona & Prompt
    # ==========================
    def _build_persona_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setSpacing(14)

        box_p = QGroupBox("角色基本设定与口癖")
        box_p_l = QGridLayout(box_p)

        box_p_l.addWidget(QLabel("桌宠名字:"), 0, 0)
        self.input_name = QLineEdit()
        self.input_name.setPlaceholderText("例如: 哈Gemi")
        box_p_l.addWidget(self.input_name, 0, 1)

        box_p_l.addWidget(QLabel("常用口癖 (英文或中文逗号分隔):"), 1, 0)
        self.input_catchphrases = QLineEdit()
        self.input_catchphrases.setPlaceholderText("例如: 喵~, 喵？！, 哼~, 盯——, 笨蛋主人")
        box_p_l.addWidget(self.input_catchphrases, 1, 1)

        box_p_l.addWidget(QLabel("快速性格预设:"), 2, 0)
        self.combo_persona = QComboBox()
        self.combo_persona.addItems(list(PERSONA_PRESETS.keys()))
        self.combo_persona.currentTextChanged.connect(self._on_persona_preset_changed)
        box_p_l.addWidget(self.combo_persona, 2, 1)

        self.lbl_persona_desc = QLabel()
        self.lbl_persona_desc.setStyleSheet("color: #a49cb8; font-size: 11px;")
        box_p_l.addWidget(self.lbl_persona_desc, 3, 1)

        layout.addWidget(box_p)

        box_custom = QGroupBox("高级自定义 System Prompt (留空则使用内置精调设定)")
        box_c_l = QVBoxLayout(box_custom)

        self.txt_custom_prompt = QTextEdit()
        self.txt_custom_prompt.setPlaceholderText("在这里可自定义完整的猫娘 Prompt 指令。留空会自动应用上方的口癖和性格预设，以及她跟你相处中慢慢养成的性格；填了就完全按这里的来~")
        box_c_l.addWidget(self.txt_custom_prompt)

        btn_h = QHBoxLayout()
        btn_reset_prompt = QPushButton("一键恢复官方推荐 Prompt")
        btn_reset_prompt.setObjectName("SecondaryBtn")
        btn_reset_prompt.clicked.connect(lambda: self.txt_custom_prompt.clear())
        btn_h.addWidget(btn_reset_prompt)
        btn_h.addStretch()
        box_c_l.addLayout(btn_h)

        layout.addWidget(box_custom)

        scroll.setWidget(content)
        v = QVBoxLayout(self.tab_persona)
        v.addWidget(scroll)

    # ==========================
    # Tab 5: QQ Group & Community
    # ==========================
    def _build_community_tab(self):
        layout = self._create_scroll_tab(self.tab_community)
        from app_paths import ASSETS_DIR
        from ui.qq_group_dialog import QQ_GROUP, DEV_EMAIL

        box_qq = QGroupBox("官方 QQ 交流群与作者直连")
        box_qq_l = QHBoxLayout(box_qq)
        box_qq_l.setSpacing(18)

        info_col = QVBoxLayout()
        info_col.setSpacing(10)

        lbl_intro = QLabel("欢迎加入官方交流群反馈问题、许愿新功能、分享自定义立绘与语音包。")
        lbl_intro.setWordWrap(True)
        lbl_intro.setStyleSheet("color: #c8c0dc;")
        info_col.addWidget(lbl_intro)

        row_qq = QHBoxLayout()
        row_qq.addWidget(QLabel("交流反馈 QQ 群:"))
        lbl_qq_num = QLabel(QQ_GROUP)
        lbl_qq_num.setStyleSheet("color: #8be9fd; font-size: 16px; font-weight: bold;")
        lbl_qq_num.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row_qq.addWidget(lbl_qq_num)
        btn_copy_qq = QPushButton("复制群号")
        btn_copy_qq.setObjectName("SecondaryBtn")
        btn_copy_qq.clicked.connect(lambda: QApplication.clipboard().setText(QQ_GROUP))
        row_qq.addWidget(btn_copy_qq)
        row_qq.addStretch()
        info_col.addLayout(row_qq)

        row_mail = QHBoxLayout()
        row_mail.addWidget(QLabel("作者 Gmail:"))
        lbl_mail = QLabel(DEV_EMAIL)
        lbl_mail.setStyleSheet("color: #8be9fd; font-size: 14px; font-weight: bold;")
        lbl_mail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row_mail.addWidget(lbl_mail)
        btn_copy_mail = QPushButton("复制邮箱")
        btn_copy_mail.setObjectName("SecondaryBtn")
        btn_copy_mail.clicked.connect(lambda: QApplication.clipboard().setText(DEV_EMAIL))
        row_mail.addWidget(btn_copy_mail)
        row_mail.addStretch()
        info_col.addLayout(row_mail)

        btn_open_fb = QPushButton("打开一键意见反馈窗口")
        btn_open_fb.setFixedWidth(200)
        btn_open_fb.clicked.connect(self.open_feedback_dialog)
        info_col.addWidget(btn_open_fb)
        info_col.addStretch()

        box_qq_l.addLayout(info_col, 1)

        qr_col = QVBoxLayout()
        qr_col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr_path = os.path.join(ASSETS_DIR, "qq_group_qr.png")
        if os.path.exists(qr_path):
            lbl_qr = QLabel()
            lbl_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_qr.setPixmap(QPixmap(qr_path).scaled(
                170, 170,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))
            qr_col.addWidget(lbl_qr)
            lbl_qr_cap = QLabel("QQ 扫码加入群聊")
            lbl_qr_cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_qr_cap.setStyleSheet("color: #a49cb8; font-size: 11px;")
            qr_col.addWidget(lbl_qr_cap)
        box_qq_l.addLayout(qr_col)

        layout.addWidget(box_qq)
        layout.addStretch()

    # ==========================
    # Tab 6: Live Logs
    # ==========================
    def _build_logs_tab(self):
        layout = QVBoxLayout(self.tab_logs)
        layout.setSpacing(10)

        # Toolbar
        tb = QHBoxLayout()
        lbl = QLabel(f"实时感知流水线与 AI 锐评记录 ({VERSION}):")
        lbl.setStyleSheet("font-weight: bold; color: #ff7aa6;")
        tb.addWidget(lbl)
        tb.addStretch()

        btn_open_file = QPushButton("打开日志文件")
        btn_open_file.setObjectName("SecondaryBtn")
        btn_open_file.clicked.connect(self._open_log_file)
        tb.addWidget(btn_open_file)

        btn_refresh = QPushButton("刷新日志")
        btn_refresh.setObjectName("SecondaryBtn")
        btn_refresh.clicked.connect(self._refresh_log_display)
        tb.addWidget(btn_refresh)

        btn_clear = QPushButton("清空日志")
        btn_clear.setObjectName("SecondaryBtn")
        btn_clear.clicked.connect(self._clear_logs)
        tb.addWidget(btn_clear)

        layout.addLayout(tb)

        # Toolbar 2: Persistent Memory
        tb_mem = QHBoxLayout()
        self.lbl_mem_info = QLabel("长期记忆管理 (memory.json):")
        self.lbl_mem_info.setStyleSheet("font-weight: bold; color: #f1fa8c;")
        tb_mem.addWidget(self.lbl_mem_info)
        tb_mem.addStretch()

        btn_view_mem = QPushButton("查看记忆明细")
        btn_view_mem.setObjectName("SecondaryBtn")
        btn_view_mem.clicked.connect(self._view_memory_details)
        tb_mem.addWidget(btn_view_mem)

        btn_open_mem = QPushButton("打开记忆文件")
        btn_open_mem.setObjectName("SecondaryBtn")
        btn_open_mem.clicked.connect(self._open_memory_file)
        tb_mem.addWidget(btn_open_mem)

        btn_clear_mem = QPushButton("清空长期记忆")
        btn_clear_mem.setObjectName("SecondaryBtn")
        btn_clear_mem.clicked.connect(self._clear_memory)
        tb_mem.addWidget(btn_clear_mem)

        layout.addLayout(tb_mem)

        self.log_browser = QTextBrowser()
        self.log_browser.setStyleSheet("""
            QTextBrowser {
                background-color: #120f20;
                border: 1.5px solid #2e2647;
                border-radius: 8px;
                padding: 10px;
                font-family: "Consolas", "Microsoft YaHei Mono", monospace;
                font-size: 12px;
                line-height: 140%;
            }
        """)
        layout.addWidget(self.log_browser)

    # ==========================
    # Logic & Event Handlers
    # ==========================
    def _load_values(self):
        self._is_loading = True
        try:
            cfg = self.config_mgr.config

            # 1. General & API
            prov = cfg.get("api_provider", "gemini")
            idx = self.combo_provider.findData(prov)
            if idx >= 0:
                self.combo_provider.setCurrentIndex(idx)
            else:
                self.combo_provider.setCurrentIndex(0)

            self.input_api_url.setText(cfg.get("custom_api_url", "https://openrouter.ai/api/v1"))
            self.input_vertex_project.setText(cfg.get("vertex_project_id", ""))
            v_loc = cfg.get("vertex_location", "global")
            v_idx = self.combo_vertex_loc.findText(v_loc)
            if v_idx >= 0:
                self.combo_vertex_loc.setCurrentIndex(v_idx)
            else:
                self.combo_vertex_loc.setCurrentText(v_loc)
            self.input_vertex_creds.setText(cfg.get("vertex_credentials_file", ""))
            self._on_provider_changed()

            if self.input_key.isEnabled():          # with Antigravity it shows a status in clear text
                self.input_key.setText(cfg.get("api_key", ""))
            self.combo_model.setCurrentText(cfg.get("model", "gemini-3.8-flash"))
            if cfg.get("api_key", "").strip() and self.combo_provider.currentData() != "antigravity":
                QTimer.singleShot(300, lambda: self._refresh_models_async(silent=True))

            pm_idx = self.combo_price_mode.findData(cfg.get("token_price_mode", "auto"))
            if pm_idx >= 0:
                self.combo_price_mode.setCurrentIndex(pm_idx)
            cur_code = str(cfg.get("token_price_currency", "USD")).upper()
            if cur_code not in ("USD", "CNY"):
                cur_code = "CNY" if cur_code == "RMB" else "USD"
            self._last_price_currency = cur_code
            self.combo_price_currency.blockSignals(True)
            cur_idx = self.combo_price_currency.findData(cur_code)
            if cur_idx >= 0:
                self.combo_price_currency.setCurrentIndex(cur_idx)
            self.combo_price_currency.blockSignals(False)
            self.lbl_price_unit.setText("输入/输出单价 (¥/1M):" if cur_code == "CNY" else "输入/输出单价 ($/1M):")
            self.input_price_in.setText(str(cfg.get("token_custom_input_price", 0.15)))
            self.input_price_out.setText(str(cfg.get("token_custom_output_price", 0.60)))
            budget_val = float(cfg.get("token_budget_rmb", 50.0) or 50.0)
            self.input_budget_rmb.setText(f"{budget_val:g}")
            self._on_price_mode_changed()
            if (self.combo_price_mode.currentData() or "auto") == "auto":
                QTimer.singleShot(500, lambda: self._fetch_online_price_async(silent=True))
            self._refresh_token_stats_label()
            self.spin_timeout.setValue(int(cfg.get("api_timeout", 35)))
            self.input_tencent_secret_id.setText(cfg.get("tencent_secret_id", ""))
            self.input_tencent_secret_key.setText(cfg.get("tencent_secret_key", ""))
            asr_idx = self.combo_asr_provider.findData(cfg.get("asr_provider", "tencent"))
            if asr_idx >= 0:
                self.combo_asr_provider.setCurrentIndex(asr_idx)
            self.key_voice_hotkey.setKeySequence(QKeySequence(cfg.get("voice_hotkey", "Ctrl+F1") or "Ctrl+F1"))

            cap_idx = self.combo_capture_mode.findData(cfg.get("capture_mode", "primary"))
            if cap_idx >= 0:
                self.combo_capture_mode.setCurrentIndex(cap_idx)
            self._custom_capture_rect = cfg.get("custom_capture_rect", [])
            if isinstance(self._custom_capture_rect, list) and len(self._custom_capture_rect) == 4:
                self.lbl_custom_region.setText(f"当前框选区域: X={self._custom_capture_rect[0]}, Y={self._custom_capture_rect[1]}, {self._custom_capture_rect[2]}x{self._custom_capture_rect[3]}")
            self.sync_move_settings()
            self.combo_gravity.setCurrentIndex(max(0, self.combo_gravity.findData(cfg.get("gravity_mode", "normal"))))
            self.chk_ai_intent.setChecked(bool(cfg.get("ai_intent_enabled", True)))
            self.chk_ai_idle_think.setChecked(bool(cfg.get("ai_idle_think_enabled", False)))
            try:
                self.spin_ai_idle_minutes.setValue(int(cfg.get("ai_idle_think_minutes", 8)))
            except (TypeError, ValueError):
                self.spin_ai_idle_minutes.setValue(8)
            self.chk_ai_idle_think.setEnabled(self.chk_ai_intent.isChecked())
            self.spin_ai_idle_minutes.setEnabled(self.chk_ai_intent.isChecked())
            self._dev_disclaimer_accepted = bool(cfg.get("dev_agent_disclaimer_accepted", False))
            self.chk_dev_agent_enabled.blockSignals(True)
            self.chk_dev_agent_enabled.setChecked(bool(cfg.get("dev_desktop_agent_enabled", False)) and self._dev_disclaimer_accepted)
            self.chk_dev_agent_enabled.blockSignals(False)
            perm_idx = self.combo_dev_permission.findData(cfg.get("dev_agent_permission_level", "observe_only"))
            if perm_idx >= 0:
                self.combo_dev_permission.setCurrentIndex(perm_idx)
            self.chk_window_interaction.setChecked(bool(cfg.get("window_interaction_enabled", False)))
            self.chk_window_carry.setChecked(bool(cfg.get("window_carry_enabled", False)))
            self._sync_dev_agent_controls()
            if hasattr(self, "combo_pet_mode"):
                pet_mode = str(cfg.get("pet_mode", "dynamic")).strip().lower()
                if pet_mode not in ("dynamic", "static"):
                    pet_mode = "dynamic"
                idx_mode = self.combo_pet_mode.findData(pet_mode)
                if idx_mode >= 0:
                    self.combo_pet_mode.setCurrentIndex(idx_mode)
                self._on_pet_mode_changed()
            self.chk_auto.setChecked(cfg.get("auto_mode", True))
            self.slider_cooldown.setValue(int(cfg.get("cooldown_seconds", 45)))
            self.lbl_cooldown_val.setText(f"{self.slider_cooldown.value()} 秒")

            b_dur = int(cfg.get("bubble_duration", 8))
            self.slider_bubble.setValue(b_dur)
            self.lbl_bubble_val.setText(f"{b_dur} 秒 (开启语音时自动同步延展)")

            b_scale = int(cfg.get("bubble_scale", 100) or 100)
            self.slider_bubble_scale.setValue(max(50, min(250, b_scale)))
            self.spin_bubble_scale.setValue(self.slider_bubble_scale.value())

            b_font = int(cfg.get("bubble_font_size", 11) or 11)
            self.slider_bubble_font.setValue(max(7, min(28, b_font)))
            self.spin_bubble_font.setValue(self.slider_bubble_font.value())

            self.chk_game.setChecked(cfg.get("comment_on_games", True))
            self.chk_video.setChecked(cfg.get("comment_on_videos", True))
            self.chk_work.setChecked(cfg.get("comment_on_work", True))

            self.chk_autostart.setChecked(self.config_mgr.is_autostart_enabled())
            self.chk_with_antigravity.setChecked(bool(antigravity_watch.registered_command()))
            self.chk_memory.setChecked(cfg.get("enable_persistent_memory", True))
            self.chk_memory_all.setChecked(bool(cfg.get("memory_everything_enabled", False)))
            self.chk_memory_all.setEnabled(self.chk_memory.isChecked())
            self.chk_smart_talk.setChecked(bool(cfg.get("smart_talk_enabled", True)))
            self.chk_auto_update.setChecked(cfg.get("auto_check_update", True))
            um_idx = self.combo_auto_update_mode.findData(cfg.get("auto_update_mode", "download_prompt"))
            if um_idx >= 0:
                self.combo_auto_update_mode.setCurrentIndex(um_idx)

            self.input_agy_path.setText(cfg.get("antigravity_cli_path", ""))
            self.chk_agy_quick.setChecked(bool(cfg.get("antigravity_quick", True)))

            self.chk_tts.setChecked(cfg.get("enable_tts", True))
            sprite_on = bool(cfg.get("enable_pet_sprite", True))
            self.chk_enable_sprite.blockSignals(True)
            self.chk_enable_sprite.setChecked(sprite_on)
            self.chk_enable_sprite.blockSignals(False)
            self.chk_enable_bubble.setChecked(bool(cfg.get("enable_bubble", True)) if sprite_on else False)
            self.chk_enable_bubble.setEnabled(sprite_on)
            self.chk_quick_replies.setChecked(bool(cfg.get("quick_replies_enabled", True)))
            self.chk_quick_replies.setEnabled(self.chk_enable_bubble.isChecked())
            self.chk_quick_replies.setVisible(sprite_on)
            self.chk_enable_bubble.setVisible(sprite_on)
            tts_engine = cfg.get("tts_engine", "edge_tts")
            self._saved_edge_voice = cfg.get("tts_voice", "zh-CN-XiaoyiNeural")
            self._saved_gemini_voice = cfg.get("gemini_tts_voice", "Aoede")
            self._saved_hachimic_voice = cfg.get("hachimic_voice", "kimi")
            if self._saved_hachimic_voice and all(v[0] != self._saved_hachimic_voice for v in self._hachimic_voices):
                self._hachimic_voices.append((self._saved_hachimic_voice, self._saved_hachimic_voice))
            self.input_hachimic_url.setText(cfg.get("hachimic_url", "http://127.0.0.1:8794"))
            if hasattr(self, "input_ronova_dir"):
                self.input_ronova_dir.setText(cfg.get("ronova_tts_dir", "") or self._detect_local_tts_dir("ronova"))
            if hasattr(self, "input_hachimic_dir"):
                self.input_hachimic_dir.setText(cfg.get("hachimic_dir", "") or self._detect_local_tts_dir("hachimic"))

            gemini_model = cfg.get("gemini_tts_model", "gemini-3.8-flash-tts")
            gm_idx = self.combo_gemini_model.findData(gemini_model)
            if gm_idx >= 0:
                self.combo_gemini_model.setCurrentIndex(gm_idx)

            e_idx = self.combo_tts_engine.findData(tts_engine)
            if e_idx >= 0:
                self.combo_tts_engine.setCurrentIndex(e_idx)
            else:
                self.combo_tts_engine.setCurrentIndex(0)

            self._on_tts_engine_changed()

            if tts_engine == "edge_tts":
                voice_found = False
                for i in range(self.combo_voice.count()):
                    if self.combo_voice.itemData(i) == self._saved_edge_voice:
                        self.combo_voice.setCurrentIndex(i)
                        voice_found = True
                        break
                if not voice_found:
                    c_idx = self.combo_voice.findData("custom")
                    if c_idx >= 0:
                        self.combo_voice.setCurrentIndex(c_idx)
                    self.input_custom_voice.setText(self._saved_edge_voice)

            # Parse rate (e.g. "+12%" -> 12)
            try:
                rate_val = int(str(cfg.get("tts_rate", "+10%")).replace("%", "").replace("+", ""))
            except Exception:
                rate_val = 10
            self.slider_rate.setValue(rate_val)
            self.lbl_rate_val.setText(f"{rate_val:+d}%")

            # Parse pitch (e.g. "+15Hz" -> 15)
            try:
                pitch_val = int(str(cfg.get("tts_pitch", "+10Hz")).replace("Hz", "").replace("+", ""))
            except Exception:
                pitch_val = 10
            self.slider_pitch.setValue(pitch_val)
            self.lbl_pitch_val.setText(f"{pitch_val:+d}Hz")

            vol_val = max(0, min(100, int(cfg.get("tts_volume", 100))))
            self.slider_volume.setValue(vol_val)
            self.lbl_volume_val.setText(f"{vol_val}%")

            self.input_tts_url.setText(cfg.get("tts_api_url", ""))
            self.input_tts_key.setText(cfg.get("tts_api_key", ""))
            self.input_tts_model.setText(cfg.get("tts_model", ""))
            self._on_tts_engine_changed()

            self.slider_height.setValue(max(80, min(600, int(cfg.get("target_height", 250)))))
            self.spin_height.setValue(self.slider_height.value())

            if hasattr(self, 'slider_fps'):
                fps_val = int(cfg.get("dynamic_fps", 15))
                self.slider_fps.setValue(fps_val)
                self.lbl_fps_val.setText(f"{fps_val} FPS ({fps_val/12.0:.2f}x 动作倍速)")

            if hasattr(self, 'chk_low_mem'):
                self.chk_low_mem.setChecked(bool(cfg.get("dynamic_low_memory_mode", True)))

            if hasattr(self, 'combo_idle_style'):
                self._select_idle_style(cfg.get("dynamic_idle_style", "classic"))

            # 2. Avatar Outfits
            if hasattr(self, 'outfit_cards') and self.outfit_cards:
                outfits = cfg.get("outfits", {})
                for emo, card in self.outfit_cards.items():
                    fn = outfits.get(emo, card["default_fn"])
                    card["filename"] = fn
                    self._refresh_avatar_preview(emo, fn)

            # 3. Persona
            self.input_name.setText(cfg.get("pet_name", "哈Gemi"))
            c_list = cfg.get("catchphrases", ["喵~", "喵？！", "哼~", "盯——"])
            self.input_catchphrases.setText(", ".join(c_list))

            p_style = cfg.get("persona_style", "元气毒舌 (默认)")
            if p_style in PERSONA_PRESETS:
                self.combo_persona.setCurrentText(p_style)
            self._update_persona_desc(self.combo_persona.currentText())

            self.txt_custom_prompt.setPlainText(cfg.get("custom_system_prompt", ""))
        finally:
            self._is_loading = False

    def _refresh_avatar_preview(self, emo_key: str, filename: str):
        full_path = os.path.join(ASSETS_DIR, filename)
        lbl = self.outfit_cards[emo_key]["label_prev"]
        if os.path.exists(full_path):
            pix = QPixmap(full_path)
            scaled = pix.scaled(130, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            lbl.setPixmap(scaled)
        else:
            lbl.setText("暂无图片")

    def _upload_avatar(self, emo_key: str):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择立绘图片", "", "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if not file_path:
            return

        # Ask if user wants to auto remove white background
        ret = QMessageBox.question(
            self, "透明通道处理",
            "所选图片是否含有白色背景？\n点击【是】将自动智能抠除白色背景为透明通道，点击【否】直接保留原图格式。",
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
        QMessageBox.information(self, "成功", f"表情【{emo_key}】立绘已成功更新并保存！")

    def _reset_avatar(self, emo_key: str, default_fn: str):
        self.outfit_cards[emo_key]["filename"] = default_fn
        self._refresh_avatar_preview(emo_key, default_fn)

    def _browse_agy_cli(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 Antigravity (agy) 可执行文件",
            "",
            "Executable Files (*.exe *.cmd *.bat agy*);;All Files (*)"
        )
        if file_path:
            self.input_agy_path.setText(file_path)

    def _bind_slider_spin(self, slider: QSlider, spin: QSpinBox):
        def on_slider(v):
            if spin.value() != v:
                spin.blockSignals(True)
                spin.setValue(v)
                spin.blockSignals(False)
            self._schedule_appearance_preview()

        def on_spin(v):
            if slider.value() != v:
                slider.blockSignals(True)
                slider.setValue(v)
                slider.blockSignals(False)
            self._schedule_appearance_preview()

        slider.valueChanged.connect(on_slider)
        spin.valueChanged.connect(on_spin)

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

    def _on_sprite_toggle_changed(self, checked: bool):
        if not checked:
            self.chk_enable_bubble.setChecked(False)
            self.chk_enable_bubble.setEnabled(False)
            self.chk_enable_bubble.setVisible(False)
            self.chk_quick_replies.setVisible(False)
            self.chk_tts.setChecked(True)
        else:
            self.chk_enable_bubble.setEnabled(True)
            self.chk_enable_bubble.setVisible(True)
            self.chk_quick_replies.setVisible(True)

    def _on_tts_engine_changed(self):
        engine = self.combo_tts_engine.currentData() or "edge_tts"
        is_edge = (engine == "edge_tts")
        is_gemini = (engine == "gemini_tts")
        is_hachimic = (engine == "hachimic")
        is_openai = (engine == "openai_tts")

        # Repopulate voice combobox if switching between engines
        self.combo_voice.blockSignals(True)
        self.combo_voice.clear()

        if is_gemini:
            self.lbl_voice_choice.setText("Gemini 音色:")
            for v_id, label in GEMINI_TTS_VOICES:
                self.combo_voice.addItem(label, v_id)
            g_voice = getattr(self, "_saved_gemini_voice", "Aoede")
            idx = self.combo_voice.findData(g_voice)
            self.combo_voice.setCurrentIndex(idx if idx >= 0 else 0)
        elif is_hachimic:
            self.lbl_voice_choice.setText("HachiMic 音色:")
            for v_id, label in self._hachimic_voices:
                self.combo_voice.addItem(label, v_id)
            h_voice = getattr(self, "_saved_hachimic_voice", "kimi")
            idx = self.combo_voice.findData(h_voice)
            self.combo_voice.setCurrentIndex(idx if idx >= 0 else 0)
        elif is_edge:
            self.lbl_voice_choice.setText("语音音色:")
            for v_id, label in TTS_VOICES:
                self.combo_voice.addItem(label, v_id)
            e_voice = getattr(self, "_saved_edge_voice", "zh-CN-XiaoyiNeural")
            idx = self.combo_voice.findData(e_voice)
            self.combo_voice.setCurrentIndex(idx if idx >= 0 else 0)
        else:
            self.lbl_voice_choice.setText("语音音色 (可选):")
            self.combo_voice.addItem("默认音色 (default)", "default")
            self.combo_voice.setCurrentIndex(0)
        self.combo_voice.blockSignals(False)

        # Visibility controls
        self.lbl_voice_choice.setVisible(not is_openai)
        self.combo_voice.setVisible(not is_openai)
        self.btn_test_tts.setVisible(True)

        is_custom_voice = (is_edge and self.combo_voice.currentData() == "custom")
        self.lbl_custom_voice.setVisible(is_custom_voice)
        self.input_custom_voice.setVisible(is_custom_voice)

        self.lbl_gemini_model.setVisible(is_gemini)
        self.combo_gemini_model.setVisible(is_gemini)
        self.lbl_gemini_hint.setVisible(is_gemini)
        self.hachimic_panel.setVisible(is_hachimic)

        self.lbl_rate.setVisible(is_edge)
        self.slider_rate.setVisible(is_edge)
        self.lbl_rate_val.setVisible(is_edge)
        self.lbl_pitch.setVisible(is_edge)
        self.slider_pitch.setVisible(is_edge)
        self.lbl_pitch_val.setVisible(is_edge)

        self.lbl_tts_url.setVisible(is_openai)
        self.input_tts_url.setVisible(is_openai)
        self.lbl_tts_key.setVisible(is_openai)
        self.input_tts_key.setVisible(is_openai)
        self.lbl_tts_model.setVisible(is_openai)
        self.input_tts_model.setVisible(is_openai)

    def _on_voice_changed(self):
        engine = self.combo_tts_engine.currentData() or "edge_tts"
        cur = self.combo_voice.currentData()
        if engine == "gemini_tts" and cur:
            self._saved_gemini_voice = cur
        elif engine == "hachimic" and cur:
            self._saved_hachimic_voice = cur
        elif engine == "edge_tts" and cur:
            self._saved_edge_voice = cur

        is_custom = (engine == "edge_tts" and cur == "custom")
        self.lbl_custom_voice.setVisible(is_custom)
        self.input_custom_voice.setVisible(is_custom)

    def _refresh_hachimic_voices(self):
        url = self.input_hachimic_url.text().strip() or "http://127.0.0.1:8794"
        from tts.edge_speaker import EdgeSpeaker
        ok, voices, err = EdgeSpeaker.fetch_hachimic_voices(url)
        if not ok:
            self.lbl_hachimic_hint.setText(f"未检测到 HachiMic 服务 ({err})，请先启动本地 HachiMic。")
            self.lbl_hachimic_hint.setStyleSheet("color: #ff9e9e; font-size: 11px;")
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
        self.lbl_hachimic_hint.setText(f"已连接 HachiMic，读取到 {len(voices)} 个音色。")
        self.lbl_hachimic_hint.setStyleSheet("color: #98f5b1; font-size: 11px;")

    def _browse_vertex_creds(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择 Google Cloud 服务账号 JSON 密钥文件", "", "JSON 密钥文件 (*.json);;所有文件 (*.*)"
        )
        if file_path:
            self.input_vertex_creds.setText(file_path)
            if not self.input_vertex_project.text().strip():
                try:
                    import json
                    with open(file_path, "r", encoding="utf-8") as f:
                        d = json.load(f)
                        pid = d.get("project_id", "")
                        if pid:
                            self.input_vertex_project.setText(pid)
                except Exception:
                    pass

    def _on_provider_changed(self):
        prov = self.combo_provider.currentData()
        curr_text = self.combo_model.currentText()
        self.combo_model.clear()

        is_vertex = (prov == "vertex")
        is_agy = (prov == "antigravity")
        is_openai = (prov == "openai_compatible")
        is_gemini = (prov == "gemini")

        self.lbl_api_url.setVisible(is_openai)
        self.input_api_url.setVisible(is_openai)

        self.lbl_vertex_loc.setVisible(is_vertex)
        self.combo_vertex_loc.setVisible(is_vertex)
        self.lbl_vertex_project.setVisible(is_vertex)
        self.input_vertex_project.setVisible(is_vertex)
        self.lbl_vertex_creds.setVisible(is_vertex)
        self.input_vertex_creds.setVisible(is_vertex)
        self.btn_browse_creds.setVisible(is_vertex)
        self.lbl_vertex_hint.setVisible(is_vertex or is_agy)
        self.chk_agy_quick.setVisible(is_agy)

        # Restore key inputs if moving away from antigravity
        if not is_agy:
            had_status = not self.input_key.isEnabled()
            self.input_key.setEnabled(True)
            self.btn_show_key.setVisible(True)
            if had_status:
                self.input_key.setText(self.config_mgr.get("api_key", ""))
                self.input_key.setEchoMode(QLineEdit.EchoMode.Password)

        if is_gemini:
            self.lbl_key.setText("Gemini API Key:")
            self.input_key.setPlaceholderText("填入 Gemini 官方 API 密钥 (AQ. 或 AIzaSy 开头)")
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
            self.lbl_vertex_hint.setText("提示：使用 Google Cloud Vertex AI 时，推荐模型填入 gemini-4-argon（前沿推理大模型）或 gemini-3.8-flash；区域推荐 global（全球调度，抗429更稳定）；服务账号需在 GCP 控制台赋予 Vertex AI User (roles/aiplatform.user) 权限。")
            self.lbl_key.setText("API Key / Token (可选):")
            self.input_key.setPlaceholderText("若使用服务账号 JSON 则此处留空；或填入 Vertex API Key / ya29 Access Token")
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
            if found_bin:
                status_tip = f"已自动识别本机 Antigravity CLI ({os.path.basename(found_bin)})"
                self.lbl_vertex_hint.setText(f"提示：Antigravity 订阅通道完全免 Key！已成功适配本机 agy 命令行：{found_bin}，直接消耗会员算力，免受 429 限流。")
            else:
                status_tip = "未在标准目录找到 agy 命令行，请在下方点击「浏览」指定"
                self.lbl_vertex_hint.setText("提示：若未在默认目录找到 agy，请在下方「Antigravity CLI 路径」点击「浏览」选中您的 agy.exe / agy 路径即可。")

            self.lbl_key.setText("本地订阅凭据:")
            self.input_key.setEnabled(False)
            self.input_key.setEchoMode(QLineEdit.EchoMode.Normal)
            self.input_key.setText(status_tip)
            self.btn_show_key.setVisible(False)
            items = list(self._agy_models or AGY_MODELS)
            self.combo_model.addItems(items)
            if curr_text in items:
                self.combo_model.setCurrentText(curr_text)
            else:
                self.combo_model.setCurrentText(DEFAULT_AGY_MODEL)
            self._sync_agy_models()
        else:
            self.lbl_key.setText("OpenRouter / API Key:")
            self.input_key.setPlaceholderText("填入 sk-or-v1-... 或 sk-... 密钥")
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

    def _on_persona_preset_changed(self, text: str):
        self._update_persona_desc(text)
        if getattr(self, "_is_loading", False):
            return
        if text in PERSONA_PRESETS:
            p = PERSONA_PRESETS[text]
            self.input_catchphrases.setText(p["catchphrases"])

    def _update_persona_desc(self, text: str):
        if text in PERSONA_PRESETS:
            p = PERSONA_PRESETS[text]
            self.lbl_persona_desc.setText(f"说明: {p['desc']}")

    def _sync_agy_models(self):
        """Gets agy's own model list the first time its page is on the screen, not at every start of the pet."""
        if self.isVisible() and not self._agy_models and self.combo_provider.currentData() == "antigravity":
            self._refresh_models_async(silent=True)

    def _refresh_models_async(self, silent: bool = False):
        prov = self.combo_provider.currentData()
        key = self.input_key.text().strip()
        if not key or key.startswith(("已自动识别", "未在标准目录")):
            key = self.config_mgr.get("api_key", "").strip()
        base_url = self.input_api_url.text().strip() or "https://openrouter.ai/api/v1"

        if prov not in ("gemini", "openai_compatible", "antigravity"):
            if not silent:
                QMessageBox.information(self, "刷新模型", "这种接口没法在线拉取模型列表，下拉框里只是几个常用的名字。\n要用别的模型，直接在框里输入名称就行。")
            return
        agy_path = self.input_agy_path.text().strip()
        if prov != "antigravity" and not key:
            if not silent:
                QMessageBox.warning(self, "刷新模型", "请先填写 API Key 再刷新模型列表。")
            return

        if not silent:
            self.btn_refresh_models.setEnabled(False)
            self.btn_refresh_models.setText("拉取中...")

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
                    url = f"{base_url.rstrip('/')}/models"
                    r = requests.get(url, headers={"Authorization": f"Bearer {key}"}, timeout=10)
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:120]}")
                    for item in r.json().get("data", []):
                        mid = item.get("id", "")
                        if mid:
                            models.append(mid)
                    models = sorted(set(models))

                self._models_fetched.emit(models, "", silent, prov)
            except Exception as e:
                self._models_fetched.emit([], str(e), silent, prov)

        threading.Thread(target=worker, daemon=True).start()

    def _on_models_fetched(self, models: list, err: str, silent: bool, prov: str):
        self.btn_refresh_models.setEnabled(True)
        self.btn_refresh_models.setText("刷新模型")
        if prov == "antigravity" and models:
            self._agy_models = models
        if prov != self.combo_provider.currentData():
            return                              # the user has moved on to another provider meanwhile
        if err:
            if not silent:
                QMessageBox.warning(self, "刷新失败", f"拉取模型列表失败：{err}")
            return
        if not models:
            if not silent:
                QMessageBox.information(self, "刷新模型", "未拉取到可用模型。")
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
            gone = f"\n\n注意：你现在选的 {curr_text} 不在列表里，可能已经下架，建议换一个。" \
                if curr_text and curr_text not in models else ""
            QMessageBox.information(self, "刷新成功", f"已同步 {len(models)} 个当前可用的模型！{gone}")

    def _on_price_currency_changed(self):
        new_cur = self.combo_price_currency.currentData() or "USD"
        old_cur = getattr(self, "_last_price_currency", "USD")
        self.lbl_price_unit.setText("输入/输出单价 (¥/1M):" if new_cur == "CNY" else "输入/输出单价 ($/1M):")
        if new_cur == old_cur:
            return
        self._last_price_currency = new_cur
        is_custom = (self.combo_price_mode.currentData() == "custom")
        if is_custom:
            factor = 7.25 if new_cur == "CNY" else (1.0 / 7.25)
            for box in (self.input_price_in, self.input_price_out):
                try:
                    val = float(box.text().strip())
                    box.setText(f"{round(val * factor, 4):g}")
                except Exception:
                    pass
            sym = "¥" if new_cur == "CNY" else "$"
            self.lbl_price_hint.setText(f"已启用自定义单价 ({sym}/1M tokens)")
        else:
            self._on_price_mode_changed()

    def _on_price_mode_changed(self):
        is_custom = (self.combo_price_mode.currentData() == "custom")
        cur = self.combo_price_currency.currentData() or "USD"
        sym = "¥" if cur == "CNY" else "$"
        self.lbl_price_unit.setText(f"输入/输出单价 ({sym}/1M):")
        self.input_price_in.setEnabled(is_custom)
        self.input_price_out.setEnabled(is_custom)
        if not is_custom:
            try:
                from brain.token_tracker import get_reference_unit_price
                pin, pout = get_reference_unit_price(
                    self.combo_model.currentText().strip(),
                    self.combo_provider.currentData() or "gemini",
                )
                if cur == "CNY":
                    pin = round(pin * 7.25, 4)
                    pout = round(pout * 7.25, 4)
                self.input_price_in.setText(f"{pin:g}")
                self.input_price_out.setText(f"{pout:g}")
                self.lbl_price_hint.setText(f"自动参考价: 输入 {sym}{pin:g} / 输出 {sym}{pout:g} (每百万 tokens)")
            except Exception:
                pass
        else:
            self.lbl_price_hint.setText(f"已启用自定义单价 ({sym}/1M tokens)")

    def _get_budget_rmb(self) -> float:
        raw = self.input_budget_rmb.text().strip()
        if not raw:
            return 50.0
        try:
            val = float(raw)
            return val if val > 0 else 50.0
        except Exception:
            return 50.0

    def _refresh_token_stats_label(self):
        try:
            from brain.token_tracker import TokenTracker
            tracker = TokenTracker()
            scope = self.combo_token_scope.currentData() or "day"
            s = tracker.get_summary(scope)
            usd_cost = float(s.get("estimated_cost_usd", 0.0))
            rmb_cost = usd_cost * 7.25
            self.lbl_token_stats.setText(
                f"请求: {s['requests']} 次 | 输入: {s['prompt_tokens']:,} | 输出: {s['completion_tokens']:,} | 预估: ¥{rmb_cost:.3f} (${usd_cost:.4f})"
            )

            month_s = s if scope == "month" else tracker.get_summary("month")
            month_rmb = float(month_s.get("estimated_cost_usd", 0.0)) * 7.25
            budget_rmb = self._get_budget_rmb()
            pct = (month_rmb / budget_rmb) * 100.0 if budget_rmb > 0 else 0.0
            self.progress_budget.setValue(min(1000, int(round(pct * 10))))
            self.progress_budget.setFormat(f"本月已用 ¥{month_rmb:.2f} / ¥{budget_rmb:.2f} ({pct:.1f}%)")
        except Exception:
            pass

    def _open_token_usage_dir(self):
        try:
            from brain.token_tracker import TokenTracker
            from PyQt6.QtGui import QDesktopServices
            from PyQt6.QtCore import QUrl
            usage_dir = TokenTracker().get_usage_dir()
            QDesktopServices.openUrl(QUrl.fromLocalFile(usage_dir))
        except Exception as e:
            QMessageBox.warning(self, "打开失败", f"无法打开统计目录：{e}")

    def _on_model_changed_for_price(self, _text: str = ""):
        if (self.combo_price_mode.currentData() or "auto") == "auto":
            self._price_fetch_timer.start()

    def _auto_fetch_price_for_current_model(self):
        if (self.combo_price_mode.currentData() or "auto") != "auto":
            return
        self._on_price_mode_changed()
        self._fetch_online_price_async(silent=True)

    def _fetch_online_price_async(self, silent: bool = False):
        model_name = self.combo_model.currentText().strip()
        if not model_name:
            return
        provider = self.combo_provider.currentData() or "gemini"
        if provider == "antigravity":
            self.input_price_in.setText("0.0")
            self.input_price_out.setText("0.0")
            self.lbl_price_hint.setText("Antigravity 订阅通道免额外 Token 计费 ($0 / $0)")
            return
        self.btn_fetch_price.setEnabled(False)
        self.btn_fetch_price.setText("查价中...")
        if silent:
            self.lbl_price_hint.setText(f"正在联网搜索 {model_name} 参考单价...")
        import threading

        def worker():
            try:
                from brain.token_tracker import fetch_online_unit_price
                pin, pout, matched = fetch_online_unit_price(model_name)
                self._token_price_fetched.emit(pin, pout, matched, "", silent)
            except Exception as e:
                self._token_price_fetched.emit(0.0, 0.0, "", str(e), silent)

        threading.Thread(target=worker, daemon=True).start()

    def _check_balance_async(self):
        self.btn_check_balance.setEnabled(False)
        self.btn_check_balance.setText("查询中...")
        self.lbl_api_balance.setText("正在向接口查询剩余额度...")
        provider = self.combo_provider.currentData() or "gemini"
        key = self.input_key.text().strip()
        if not self.input_key.isEnabled():
            key = self.config_mgr.get("api_key", "")
        custom_url = self.input_api_url.text().strip()
        import threading

        def worker():
            try:
                from brain.token_tracker import fetch_provider_balance
                res = fetch_provider_balance(provider, key, custom_url)
                self._balance_fetched.emit(bool(res.get("supported")), str(res.get("message", "")))
            except Exception as e:
                self._balance_fetched.emit(False, f"查询失败：{e}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_balance_fetched(self, supported: bool, message: str):
        self.btn_check_balance.setEnabled(True)
        self.btn_check_balance.setText("查询余额")
        self.lbl_api_balance.setText(message)
        self.lbl_api_balance.setStyleSheet("color: #50fa7b; font-size: 12px;" if supported else "color: #a49cb8; font-size: 12px;")

    def _on_token_price_fetched(self, pin: float, pout: float, matched: str, err: str, silent: bool):
        self.btn_fetch_price.setEnabled(True)
        self.btn_fetch_price.setText("联网查价")
        if err:
            if not silent:
                QMessageBox.warning(self, "联网查价失败", f"未能获取在线价格：{err}")
            else:
                self._on_price_mode_changed()
            return
        cur = self.combo_price_currency.currentData() or "USD"
        sym = "¥" if cur == "CNY" else "$"
        d_in = round(pin * 7.25, 4) if cur == "CNY" else pin
        d_out = round(pout * 7.25, 4) if cur == "CNY" else pout
        self.input_price_in.setText(f"{d_in:g}")
        self.input_price_out.setText(f"{d_out:g}")
        self.lbl_price_hint.setText(f"联网参考价 ({matched}): {sym}{d_in:g} / {sym}{d_out:g} (每百万 tokens)")

    def _toggle_key_visibility(self):
        if self.input_key.echoMode() == QLineEdit.EchoMode.Password:
            self.input_key.setEchoMode(QLineEdit.EchoMode.Normal)
            self.btn_show_key.setText("隐藏")
        else:
            self.input_key.setEchoMode(QLineEdit.EchoMode.Password)
            self.btn_show_key.setText("显示")

    def _test_api_connection(self):
        prov = self.combo_provider.currentData()
        key = self.input_key.text().strip()
        if not self.input_key.isEnabled():
            key = self.config_mgr.get("api_key", "")
        model = self.combo_model.currentText().strip()
        custom_url = self.input_api_url.text().strip()
        vertex_loc = self.combo_vertex_loc.currentText().strip() or "global"
        vertex_proj = self.input_vertex_project.text().strip()
        vertex_creds = self.input_vertex_creds.text().strip()

        if prov == "antigravity":
            # Antigravity uses local credentials
            pass
        elif prov != "vertex" and not key:
            QMessageBox.warning(self, "提示", "请先填入 API Key！")
            return
        elif prov == "vertex" and not key and not vertex_creds:
            reply = QMessageBox.question(
                self,
                "提示",
                "未填写服务账号 JSON 密钥文件路径或 API Key。\n是否尝试使用本地 gcloud / ADC 自动凭据进行测试？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        from brain.gemini_client import GeminiCritiqueEngine, is_valid_gemini_key
        # 若为 Gemini 官方端点且格式不符合常见特征 (兼容 AIzaSy 与 AQ 前缀)，做温和提示但允许用户继续
        if prov == "gemini" and not is_valid_gemini_key(key):
            reply = QMessageBox.question(
                self,
                "提示",
                "检测到输入的 API Key 格式可能不属于标准的 Gemini 官方 Key (通常为 AIzaSy... 或 AQ... 开头)。\n是否仍要继续测试？",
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
            timeout=self.spin_timeout.value()
        )
        if ok:
            QMessageBox.information(self, "连接成功", msg)
        elif "暂时繁忙" in msg:
            QMessageBox.warning(self, "模型繁忙", msg)   # Google-side overload, nothing wrong here
        else:
            QMessageBox.critical(self, "连接失败", msg)

    def _open_region_selector(self):
        from .region_selector import RegionSelectorOverlay
        self._region_overlay = RegionSelectorOverlay()
        def on_selected(x, y, w, h):
            self._custom_capture_rect = [x, y, w, h]
            self.lbl_custom_region.setText(f"当前框选区域: X={x}, Y={y}, {w}x{h}")
            idx = self.combo_capture_mode.findData("custom_region")
            if idx >= 0:
                self.combo_capture_mode.setCurrentIndex(idx)
        self._region_overlay.region_selected.connect(on_selected)
        self._region_overlay.show()

    def _test_voice(self):
        engine_type = self.combo_tts_engine.currentData() or "edge_tts"
        voice = self.combo_voice.currentData()
        if voice == "custom":
            voice = self.input_custom_voice.text().strip() or "zh-CN-XiaoyiNeural"

        rate_val = self.slider_rate.value()
        rate_str = f"{rate_val:+d}%"
        pitch_val = self.slider_pitch.value()
        pitch_str = f"{pitch_val:+d}Hz"
        api_url = self.input_tts_url.text().strip()
        api_key = self.input_tts_key.text().strip()
        model = self.input_tts_model.text().strip()

        gemini_key = self.input_key.text().strip()
        if not self.input_key.isEnabled():
            gemini_key = self.config_mgr.get("api_key", "")
        if not gemini_key:
            gemini_key = self.config_mgr.get("api_key", "")

        gemini_model = self.combo_gemini_model.currentData() or "gemini-3.8-flash-tts"
        gemini_voice = voice if engine_type == "gemini_tts" else getattr(self, "_saved_gemini_voice", "Aoede")
        hachimic_url = self.input_hachimic_url.text().strip() or "http://127.0.0.1:8794"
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
        name = self.input_name.text().strip() or "哈Gemi"
        if engine_type == "gemini_tts":
            speaker.speak_async(f"主人你好呀！我是{name}，这是Google官方Gemini 3.8 Flash TTS拟真少女音色哦，听起来怎么样喵~")
        elif engine_type == "hachimic":
            speaker.speak_async(f"主人你好呀！我是{name}，正在用 HachiMic 哈基麦本地音色和你说话哦~")
        else:
            speaker.speak_async(f"主人你好呀！我是你的桌面专属猫娘{name}喵~")

    def _open_log_file(self):
        log_f = getattr(self.logger, "log_file", "")
        if log_f and os.path.exists(log_f):
            try:
                from PyQt6.QtGui import QDesktopServices
                from PyQt6.QtCore import QUrl
                QDesktopServices.openUrl(QUrl.fromLocalFile(log_f))
            except Exception as e:
                QMessageBox.warning(self, "错误", f"无法打开日志文件: {e}")
        else:
            QMessageBox.information(self, "提示", "日志文件尚未生成或暂无记录。")

    def _refresh_log_display(self):
        self.log_browser.clear()
        for item in self.logger.get_all_logs():
            self._append_log(item["time"], item["level"], item["message"])
        self.log_browser.moveCursor(QTextCursor.MoveOperation.End)

    def _clear_logs(self):
        self.logger.clear()
        self.log_browser.clear()

    def _on_memory_all(self, on: bool):
        """Switched on by the user: only after reading what it keeps and where it goes."""
        if not on:
            return
        msg = QMessageBox(self)
        msg.setWindowTitle("什么都记 · 说明与免责声明")
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setText(EVERYTHING_CONSENT)
        ok = msg.addButton("我已知晓并同意", QMessageBox.ButtonRole.AcceptRole)
        msg.setDefaultButton(msg.addButton("取消", QMessageBox.ButtonRole.RejectRole))
        msg.exec()
        if msg.clickedButton() != ok:
            self.chk_memory_all.setChecked(False)

    def _show_long_memory(self):
        from ui.memory_dialog import MemoryDialog
        MemoryDialog(self).exec()

    def _view_memory_details(self):
        from brain.context_memory import ContextMemoryManager
        memories = ContextMemoryManager().get_all_memories()
        self.log_browser.append("<br><span style='color:#f1fa8c; font-weight:bold;'>=== 长期上下文记忆明细库 (memory.json) ===</span>")
        if not memories:
            self.log_browser.append("<span style='color:#6272a4;'>[提示] 暂无持久化记忆记录，和哈Gemi一起看视频或吐槽互动后会自动生成喵~</span>")
        else:
            self.log_browser.append(f"<span style='color:#50fa7b;'>共记录 {len(memories)} 条跨会话前情回忆：</span>")
            for idx, m in enumerate(memories):
                dt = m.get("datetime", "近期")
                scene = m.get("scene", "general")
                title = m.get("title", "桌面互动")
                text = m.get("text", "")
                self.log_browser.append(
                    f"<span style='color:#bd93f9;'>#{idx+1} [{dt}] [{scene}]</span> "
                    f"<span style='color:#8be9fd;'>{title[:25]}...</span><br>"
                    f"&nbsp;&nbsp;<span style='color:#f8f8f2;'>{text}</span>"
                )
        self.log_browser.moveCursor(QTextCursor.MoveOperation.End)

    def _open_memory_file(self):
        from app_paths import MEMORY_FILE
        if os.path.exists(MEMORY_FILE):
            try:
                from PyQt6.QtGui import QDesktopServices
                from PyQt6.QtCore import QUrl
                QDesktopServices.openUrl(QUrl.fromLocalFile(MEMORY_FILE))
            except Exception as e:
                QMessageBox.warning(self, "错误", f"无法打开记忆文件: {e}")
        else:
            QMessageBox.information(self, "提示", "记忆文件尚未生成（和哈Gemi产生互动后会自动写入本地 memory.json 喵）。")

    def _clear_memory(self):
        ret = QMessageBox.question(
            self, "清空长期记忆",
            "确定要清空所有的记忆吗？\n清空后哈Gemi将忘掉之前所有的视频/游戏吐槽，还有你告诉她的事，回到最初的初见状态喵！",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if ret == QMessageBox.StandardButton.Yes:
            from brain.context_memory import ContextMemoryManager
            from brain.long_memory import LongMemory
            ContextMemoryManager().clear()
            LongMemory.instance().clear()
            self.logger.info("用户在控制台清空了全部前情上下文记忆！")
            self.log_browser.append("<br><span style='color:#ff5555; font-weight:bold;'>[MEMORY] 长期上下文记忆已全部清空归零。</span>")
            QMessageBox.information(self, "已清空", "长期记忆已全部清空归零喵！")

    def _append_log(self, t_str: str, level: str, text: str):
        color_map = {
            "INFO": "#8ce99a",
            "CRITIQUE": "#ff79c6",
            "SCENE": "#8be9fd",
            "MEMORY": "#f1fa8c",
            "ERROR": "#ff5555"
        }
        color = color_map.get(level, "#ffffff")
        html = f"<span style='color:#6272a4;'>[{t_str}]</span> <span style='color:{color}; font-weight:bold;'>[{level}]</span> <span style='color:#f8f8f2;'>{text}</span>"
        self.log_browser.append(html)
        self.log_browser.moveCursor(QTextCursor.MoveOperation.End)

    def save_and_apply(self):
        # Gather all values
        api_provider = self.combo_provider.currentData()
        custom_api_url = self.input_api_url.text().strip() or "https://openrouter.ai/api/v1"
        key = self.input_key.text().strip()
        if not self.input_key.isEnabled():
            key = self.config_mgr.get("api_key", "")
        model = self.combo_model.currentText().strip()
        vertex_project_id = self.input_vertex_project.text().strip()
        vertex_location = self.combo_vertex_loc.currentText().strip() or "global"
        vertex_credentials_file = self.input_vertex_creds.text().strip()
        auto_mode = self.chk_auto.isChecked()
        cooldown = self.slider_cooldown.value()
        bubble_duration = self.slider_bubble.value()
        comment_games = self.chk_game.isChecked()
        comment_videos = self.chk_video.isChecked()
        comment_work = self.chk_work.isChecked()
        enable_persistent_memory = self.chk_memory.isChecked()
        auto_check_update = self.chk_auto_update.isChecked()

        antigravity_cli_path = self.input_agy_path.text().strip()

        enable_tts = self.chk_tts.isChecked()
        enable_bubble = self.chk_enable_bubble.isChecked()
        enable_pet_sprite = self.chk_enable_sprite.isChecked()
        tts_engine = self.combo_tts_engine.currentData() or "edge_tts"
        if tts_engine == "gemini_tts":
            gemini_tts_voice = self.combo_voice.currentData() or "Aoede"
            gemini_tts_model = self.combo_gemini_model.currentData() or "gemini-3.8-flash-tts"
            tts_voice = getattr(self, "_saved_edge_voice", "zh-CN-XiaoyiNeural")
        elif tts_engine == "hachimic":
            hachimic_voice = self.combo_voice.currentData() or getattr(self, "_saved_hachimic_voice", "kimi")
            tts_voice = getattr(self, "_saved_edge_voice", "zh-CN-XiaoyiNeural")
            gemini_tts_voice = getattr(self, "_saved_gemini_voice", "Aoede")
            gemini_tts_model = self.combo_gemini_model.currentData() or "gemini-3.8-flash-tts"
        elif tts_engine == "edge_tts":
            tts_voice = self.combo_voice.currentData()
            if tts_voice == "custom":
                tts_voice = self.input_custom_voice.text().strip() or "zh-CN-XiaoyiNeural"
            gemini_tts_voice = getattr(self, "_saved_gemini_voice", "Aoede")
            gemini_tts_model = self.combo_gemini_model.currentData() or "gemini-3.8-flash-tts"
            hachimic_voice = getattr(self, "_saved_hachimic_voice", "kimi")
        else:
            tts_voice = self.combo_voice.currentData() or "default"
            gemini_tts_voice = getattr(self, "_saved_gemini_voice", "Aoede")
            gemini_tts_model = self.combo_gemini_model.currentData() or "gemini-3.8-flash-tts"
            hachimic_voice = getattr(self, "_saved_hachimic_voice", "kimi")

        hachimic_url = self.input_hachimic_url.text().strip() or "http://127.0.0.1:8794"

        tts_rate = f"{self.slider_rate.value():+d}%"
        tts_pitch = f"{self.slider_pitch.value():+d}Hz"
        tts_volume = self.slider_volume.value()
        tts_api_url = self.input_tts_url.text().strip()
        tts_api_key = self.input_tts_key.text().strip()
        tts_model = self.input_tts_model.text().strip()

        target_height = self.slider_height.value()
        api_timeout = self.spin_timeout.value()
        tencent_secret_id = self.input_tencent_secret_id.text().strip()
        tencent_secret_key = self.input_tencent_secret_key.text().strip()

        pet_name = self.input_name.text().strip() or "哈Gemi"
        c_raw = self.input_catchphrases.text().replace("，", ",")
        catchphrases = [c.strip() for c in c_raw.split(",") if c.strip()]
        if not catchphrases:
            catchphrases = ["喵~", "喵？！", "哼~", "盯——"]

        persona_style = self.combo_persona.currentText()
        custom_prompt = self.txt_custom_prompt.toPlainText().strip()

        outfits = {emo: card["filename"] for emo, card in self.outfit_cards.items()} if self.outfit_cards else self.config_mgr.get("outfits", {})

        try:
            in_p = max(0.0, float(self.input_price_in.text().strip() or 0.15))
        except Exception:
            in_p = 0.15
        try:
            out_p = max(0.0, float(self.input_price_out.text().strip() or 0.60))
        except Exception:
            out_p = 0.60

        # Save to config
        new_cfg = {
            "api_provider": api_provider,
            "token_price_mode": self.combo_price_mode.currentData() or "auto",
            "token_price_currency": self.combo_price_currency.currentData() or "USD",
            "token_custom_input_price": in_p,
            "token_custom_output_price": out_p,
            "token_budget_rmb": self._get_budget_rmb(),
            "custom_api_url": custom_api_url,
            "api_key": key,
            "vertex_project_id": vertex_project_id,
            "vertex_location": vertex_location,
            "vertex_credentials_file": vertex_credentials_file,
            "model": model,
            "api_timeout": api_timeout,
            "tencent_secret_id": tencent_secret_id,
            "tencent_secret_key": tencent_secret_key,
            "asr_provider": self.combo_asr_provider.currentData() or "tencent",
            "voice_hotkey": self.key_voice_hotkey.keySequence().toString(QKeySequence.SequenceFormat.PortableText) or "Ctrl+F1",
            "capture_mode": self.combo_capture_mode.currentData() or "primary",
            "custom_capture_rect": getattr(self, "_custom_capture_rect", []),
            "pet_mode": self.combo_pet_mode.currentData() if hasattr(self, "combo_pet_mode") else self.config_mgr.get("pet_mode", "dynamic"),
            "walk_enabled": self.chk_walk_enabled.isChecked(),
            "jetpack_fly_enabled": self.chk_jetpack_enabled.isChecked(),
            "gravity_mode": self.combo_gravity.currentData() or "normal",
            "ai_intent_enabled": self.chk_ai_intent.isChecked(),
            "ai_idle_think_enabled": self.chk_ai_idle_think.isChecked(),
            "ai_idle_think_minutes": self.spin_ai_idle_minutes.value(),
            "dev_desktop_agent_enabled": self.chk_dev_agent_enabled.isChecked() and bool(getattr(self, "_dev_disclaimer_accepted", False)),
            "dev_agent_disclaimer_accepted": bool(getattr(self, "_dev_disclaimer_accepted", False)),
            "dev_agent_permission_level": self.combo_dev_permission.currentData() or "observe_only",
            "window_interaction_enabled": self.chk_window_interaction.isChecked(),
            "window_carry_enabled": self.chk_window_carry.isChecked(),
            "wandering_enabled": bool(self.chk_walk_enabled.isChecked() or self.chk_jetpack_enabled.isChecked()),
            "auto_mode": auto_mode,
            "cooldown_seconds": cooldown,
            "bubble_duration": bubble_duration,
            "comment_on_games": comment_games,
            "comment_on_videos": comment_videos,
            "comment_on_work": comment_work,
            "enable_persistent_memory": enable_persistent_memory,
            "memory_everything_enabled": self.chk_memory_all.isChecked(),
            "smart_talk_enabled": self.chk_smart_talk.isChecked(),
            "auto_check_update": auto_check_update,
            "auto_update_mode": self.combo_auto_update_mode.currentData() or "download_prompt",
            "antigravity_cli_path": antigravity_cli_path,
            "antigravity_quick": self.chk_agy_quick.isChecked(),
            "enable_tts": enable_tts,
            "enable_bubble": enable_bubble,
            "quick_replies_enabled": self.chk_quick_replies.isChecked(),
            "enable_pet_sprite": enable_pet_sprite,
            "tts_engine": tts_engine,
            "tts_voice": tts_voice,
            "gemini_tts_voice": gemini_tts_voice,
            "gemini_tts_model": gemini_tts_model,
            "hachimic_url": hachimic_url,
            "hachimic_voice": hachimic_voice,
            "hachimic_dir": self.input_hachimic_dir.text().strip() if hasattr(self, "input_hachimic_dir") else self.config_mgr.get("hachimic_dir", ""),
            "ronova_tts_dir": self.input_ronova_dir.text().strip() if hasattr(self, "input_ronova_dir") else self.config_mgr.get("ronova_tts_dir", ""),
            "tts_rate": tts_rate,
            "tts_pitch": tts_pitch,
            "tts_volume": tts_volume,
            "tts_api_url": tts_api_url,
            "tts_api_key": tts_api_key,
            "tts_model": tts_model,
            "target_height": target_height,
            "bubble_scale": self.slider_bubble_scale.value(),
            "bubble_font_size": self.slider_bubble_font.value(),
            "dynamic_fps": self.slider_fps.value() if hasattr(self, 'slider_fps') else int(self.config_mgr.get("dynamic_fps", 15)),
            "dynamic_low_memory_mode": self.chk_low_mem.isChecked() if hasattr(self, 'chk_low_mem') else bool(self.config_mgr.get("dynamic_low_memory_mode", True)),
            "dynamic_idle_style": self.combo_idle_style.currentData() if hasattr(self, 'combo_idle_style') else self.config_mgr.get("dynamic_idle_style", "classic"),
            "pet_name": pet_name,
            "catchphrases": catchphrases,
            "persona_style": persona_style,
            "custom_system_prompt": custom_prompt,
            "outfits": outfits
        }
        self.config_mgr.save(new_cfg)

        # Autostart
        self.config_mgr.set_autostart(self.chk_autostart.isChecked())
        if sys.platform == "win32":
            antigravity_watch.set_enabled(self.chk_with_antigravity.isChecked())

        # Notify running app
        self._refresh_token_stats_label()
        self.settings_applied.emit()
        self.logger.info("用户保存并应用了新的控制台设置！")

        QMessageBox.information(self, "已保存", "设置已成功保存并立即同步至桌面桌宠！")

    def sync_move_settings(self):
        """Walking and flying as they are now: the pet's menu switches them too."""
        walk, fly = self.config_mgr.move_settings()
        self.chk_walk_enabled.setChecked(walk)
        self.chk_jetpack_enabled.setChecked(fly)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh_token_stats_label()
        self._refresh_log_display()
        self._sync_agy_models()
