import os
from PyQt6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFrame, QCheckBox
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from app_paths import ASSETS_DIR
from config_manager import ConfigManager

QQ_GROUP = "1135775083"
DEV_EMAIL = "linyuwei199911@gmail.com"


class QQGroupPopupDialog(QDialog):
    """启动时弹出的官方 QQ 交流群与反馈指引弹窗，支持勾选不再提示。"""

    def __init__(self, config_mgr: ConfigManager = None, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr or ConfigManager()
        self.setWindowTitle("哈Gemi · 欢迎加入官方交流反馈群")
        self.setFixedWidth(450)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet("""
            QDialog {
                background-color: #161224;
                color: #f4f1fa;
                font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;
            }
            QFrame#Card {
                background-color: #1f1a30;
                border: 1px solid #352c52;
                border-radius: 10px;
            }
            QLabel {
                color: #e6e1f2;
                font-size: 13px;
            }
            QLabel#TitleLbl {
                color: #ff6ea1;
                font-size: 16px;
                font-weight: bold;
            }
            QLabel#HighlightLbl {
                color: #8be9fd;
                font-size: 15px;
                font-weight: bold;
            }
            QCheckBox {
                color: #c8c0dc;
                font-size: 12px;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid #4e4273;
                background-color: #141020;
            }
            QCheckBox::indicator:checked {
                background-color: #ff4e88;
                border-color: #ff4e88;
            }
            QPushButton {
                background-color: #ff4e88;
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #ff699b;
            }
            QPushButton#SecondaryBtn {
                background-color: #2b2442;
                color: #e4dff0;
                border: 1px solid #443966;
                font-weight: normal;
                padding: 5px 12px;
            }
            QPushButton#SecondaryBtn:hover {
                background-color: #393057;
                border: 1px solid #ff4e88;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(12)

        lbl_title = QLabel("欢迎使用哈Gemi！加入官方 QQ 交流反馈群")
        lbl_title.setObjectName("TitleLbl")
        lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(lbl_title)

        lbl_desc = QLabel("遇到 Bug、更新异常、想分享自定义立绘/语音包或提功能建议，欢迎扫码入群交流。")
        lbl_desc.setWordWrap(True)
        lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_desc.setStyleSheet("color: #b7afc9; font-size: 12px;")
        layout.addWidget(lbl_desc)

        card = QFrame()
        card.setObjectName("Card")
        card_l = QVBoxLayout(card)
        card_l.setContentsMargins(14, 14, 14, 14)
        card_l.setSpacing(10)

        qr_path = os.path.join(ASSETS_DIR, "qq_group_qr.png")
        if os.path.exists(qr_path):
            qr_lbl = QLabel()
            qr_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pm = QPixmap(qr_path).scaled(
                190, 190,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            )
            qr_lbl.setPixmap(pm)
            card_l.addWidget(qr_lbl)

        row_qq = QHBoxLayout()
        row_qq.addStretch()
        row_qq.addWidget(QLabel("QQ 群号:"))
        lbl_qq = QLabel(QQ_GROUP)
        lbl_qq.setObjectName("HighlightLbl")
        lbl_qq.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row_qq.addWidget(lbl_qq)
        btn_copy_qq = QPushButton("复制群号")
        btn_copy_qq.setObjectName("SecondaryBtn")
        btn_copy_qq.clicked.connect(lambda: QApplication.clipboard().setText(QQ_GROUP))
        row_qq.addWidget(btn_copy_qq)
        row_qq.addStretch()
        card_l.addLayout(row_qq)

        row_mail = QHBoxLayout()
        row_mail.addStretch()
        row_mail.addWidget(QLabel("作者 Gmail:"))
        lbl_mail = QLabel(DEV_EMAIL)
        lbl_mail.setStyleSheet("color: #e4dff0; font-size: 12px;")
        lbl_mail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row_mail.addWidget(lbl_mail)
        btn_copy_mail = QPushButton("复制邮箱")
        btn_copy_mail.setObjectName("SecondaryBtn")
        btn_copy_mail.clicked.connect(lambda: QApplication.clipboard().setText(DEV_EMAIL))
        row_mail.addWidget(btn_copy_mail)
        row_mail.addStretch()
        card_l.addLayout(row_mail)

        layout.addWidget(card)

        bottom_h = QHBoxLayout()
        self.chk_dont_show = QCheckBox("不再弹出此提示（可在设置中随时查看）")
        bottom_h.addWidget(self.chk_dont_show)
        bottom_h.addStretch()
        btn_ok = QPushButton("知道了")
        btn_ok.setMinimumWidth(92)
        btn_ok.clicked.connect(self.accept)
        bottom_h.addWidget(btn_ok)
        layout.addLayout(bottom_h)

        self.finished.connect(self._save_preference)

    def _save_preference(self, _result=0):
        if self.chk_dont_show.isChecked():
            self.config_mgr.load()
            self.config_mgr.set("show_qq_group_popup", False)
