"""Interactive Skye-style smooth desktop control & guidance overlay demo for Ha-Gemi (dev).

Run: python tools/skye_demo.py
"""
from __future__ import annotations

import os
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from perception.smooth_input import HumanStopGuard, glide_to, type_unicode
from perception.ui_element import control_at
from ui.guide_overlay import GuideOverlay


class SkyeDemoWindow(QWidget):
    status_sig = pyqtSignal(str)
    trail_sig = pyqtSignal(int, int)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("哈Gemi × Skye 丝滑控屏 Demo (dev)")
        self.setFixedWidth(400)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        self.overlay = GuideOverlay()
        self.guard = HumanStopGuard(tolerance_px=18)
        self._busy = False

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(16, 16, 16, 16)

        self.lbl_status = QLabel("准备就绪喵~ 滑行/打字途中动鼠标或按 Esc 会立刻急停！")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: #f4d8ff; font-size: 13px;")
        layout.addWidget(self.lbl_status)

        self.btn_glide = QPushButton("✨ 1. 贝塞尔丝滑滑行 + 星光尾迹（动鼠标即停）")
        self.btn_guide = QPushButton("🎯 2. 不动手只指路（透明高亮框 + 箭头 + 标号）")
        self.btn_som = QPushButton("🔍 3. UIA 控件标号预览（Set-of-Mark）")
        self.btn_type = QPushButton("⌨️ 4. 无损 Unicode 打字演示（无视中英文输入法）")
        self.btn_clear = QPushButton("🧹 5. 清空引导层")

        self.input_box = QLineEdit()
        self.input_box.setPlaceholderText("点按钮 4 会在我这里无损输入文字喵...")

        for w in (self.btn_glide, self.btn_guide, self.btn_som, self.btn_type, self.input_box, self.btn_clear):
            layout.addWidget(w)

        self.setStyleSheet("""
            QWidget { background: #1a1628; color: #f4efff; font-family: "Microsoft YaHei"; }
            QPushButton {
                background: #2b2344; border: 1px solid #6b4fa8; border-radius: 8px;
                padding: 9px 12px; text-align: left; font-size: 13px;
            }
            QPushButton:hover { background: #3b2f5e; border-color: #ff5ca8; }
            QLineEdit {
                background: #120f1c; border: 1px solid #59448a; border-radius: 8px;
                padding: 8px 10px; font-size: 13px;
            }
        """)

        self.status_sig.connect(self.lbl_status.setText)
        self.trail_sig.connect(self.overlay.push_trail)

        self.btn_glide.clicked.connect(self._demo_glide)
        self.btn_guide.clicked.connect(self._demo_guide)
        self.btn_som.clicked.connect(self._demo_som)
        self.btn_type.clicked.connect(self._demo_type)
        self.btn_clear.clicked.connect(self.overlay.clear)

    def closeEvent(self, event):
        self.overlay.clear()
        self.overlay.close()
        super().closeEvent(event)

    def _demo_glide(self):
        if self._busy:
            return
        self._busy = True
        self.guard.reset()
        self.status_sig.emit("✨ 正在按贝塞尔曲线丝滑移动鼠标（现在动一下鼠标或按 Esc 试试急停！）")
        g = self.geometry()
        waypoints = [
            (g.right() + 180, g.top() + 30),
            (g.right() + 260, g.bottom() + 40),
            (max(80, g.left() - 140), g.bottom() + 20),
            (g.center().x(), g.center().y()),
        ]

        def worker():
            try:
                for wx, wy in waypoints:
                    ok = glide_to(
                        wx, wy, duration=0.65, arc=0.22,
                        on_point=lambda px, py: self.trail_sig.emit(px, py),
                        guard=self.guard,
                    )
                    if not ok:
                        why = "按下了 Esc" if self.guard.reason == "esc" else "真人动了鼠标"
                        self.status_sig.emit(f"🛑 已触发急停（{why}），动作立刻中止喵！")
                        return
                self.status_sig.emit("✅ 贝塞尔丝滑滑行完成喵！")
            finally:
                self._busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _demo_guide(self):
        self.overlay.clear()
        b_rect = self.btn_type.geometry()
        top_left = self.mapToGlobal(b_rect.topLeft())
        self.overlay.highlight_box(
            (top_left.x() - 4, top_left.y() - 4, b_rect.width() + 8, b_rect.height() + 8),
            label="点这里试试 Unicode 打字",
            tone="accent",
            duration_ms=5000,
        )
        i_rect = self.input_box.geometry()
        i_tl = self.mapToGlobal(i_rect.topLeft())
        self.overlay.arrow(
            (top_left.x() + b_rect.width() + 20, top_left.y() + 10),
            (i_tl.x() + i_rect.width() - 20, i_tl.y() + 18),
            label="文字会写到这里",
            tone="mint",
            duration_ms=5000,
        )
        self.overlay.callout((i_tl.x() - 18, i_tl.y() + 18), 1, "不抢焦点也能指路", tone="amber", duration_ms=5000)
        self.lbl_status.setText("🎯 已显示透明指路层（鼠标穿透，完全不抢焦点）喵~")

    def _demo_som(self):
        self.overlay.clear()
        targets = [self.btn_glide, self.btn_guide, self.btn_som, self.btn_type, self.input_box, self.btn_clear]
        found = 0
        for idx, w in enumerate(targets, start=1):
            r = w.geometry()
            pt = self.mapToGlobal(r.center())
            info = control_at(pt.x(), pt.y())
            name = (info.get("name") or w.text() if hasattr(w, "text") else "输入框")[:14]
            self.overlay.callout((self.mapToGlobal(r.topLeft()).x() + 12, pt.y()), idx, name, tone="mint", duration_ms=5000)
            found += 1
        self.lbl_status.setText(f"🔍 已用 UIA 标出 {found} 个控件编号（Set-of-Mark 预览）喵~")

    def _demo_type(self):
        if self._busy:
            return
        self._busy = True
        self.guard.reset()
        self.input_box.clear()
        self.input_box.setFocus()
        self.lbl_status.setText("⌨️ 正在用 KEYEVENTF_UNICODE 无损输入中英文 + Emoji...")

        def worker():
            try:
                time.sleep(0.12)
                ok = type_unicode("你好喵~ Ha-Gemi + Skye 丝滑控制 Demo ✨ (IME immune!)", interval=0.018, guard=self.guard)
                if ok:
                    self.status_sig.emit("✅ Unicode 无损打字完成，中英文输入法下都不会乱码喵！")
                else:
                    self.status_sig.emit("🛑 打字被 Esc 中断喵！")
            finally:
                self._busy = False

        threading.Thread(target=worker, daemon=True).start()


def main():
    app = QApplication(sys.argv)
    win = SkyeDemoWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
