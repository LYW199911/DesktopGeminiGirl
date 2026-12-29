"""面部捕捉 → 使用教程: how to connect the phone, and what to do when it does not work."""
from __future__ import annotations

import socket
import sys

from PyQt6.QtWidgets import QApplication, QDialog, QHBoxLayout, QVBoxLayout

from lang import tr
from perception.face_track import PORT, valid_address
from .settings_kit import STYLE, Card, TitleBar, button, page

PHONE = (
    ("iPhone：装 VTube Studio", "打开它的设置，找到「3rd Party PC Clients」（第三方 PC 客户端），打开开关。旁边的「显示 IP」里就是手机的地址。"),
    ("安卓：装 MeowFace", "打开后画面上会显示手机的地址。这个应用已经很久没更新，新的安卓系统上可能用不了。"),
    ("手机放在正前方", "和眼睛差不多高，正对着脸，光线亮一点。用云台的话，关掉它的自动跟随。"),
)
PET = (
    ("先换成「Live2D 实时」", "设置中心 →「外观」→「立绘」。别的立绘用不了面部捕捉。"),
    ("右键她 →「互动」→「面部捕捉」→「开始」", "第一次会问手机的 IP 地址，填进去就行，以后会记住。她说「看到你啦喵」就是连上了。"),
    ("点一次「回正」", "正对手机，放松脸和嘴巴，再点「回正」。她会把你现在的样子当作没有表情，之后才跟得准。"),
)
TROUBLE = (
    ("手机显示的地址是 192.0.0.2", "那是手机流量的地址，不能用。到 iPhone 的 设置 → 无线局域网 → 点已连接的 Wi-Fi 右边的圆圈 i，填里面的「IP 地址」。"
                          "应用里没有显示地址时也这样找。"),
    ("手机和电脑要在同一个 Wi-Fi", "家里有两台路由器，或者用了访客网络，就可能不在一起。手机开着 VPN 的话先关掉。"),
    ("iPhone 不让应用连接电脑", "设置 → 隐私与安全性 → 本地网络，打开 VTube Studio，然后把它完全关掉再打开。"),
    ("应用要一直开在屏幕上", "切到别的应用或者锁屏，手机就不发数据了。"),
)
MOVES = (
    ("左右反了", "右键 →「互动」→「面部捕捉」，勾选或取消「镜像」。打开时像照镜子，你往左歪，她也往屏幕左边歪。"),
    ("她一直歪着，或者表情停不下来", "放松表情，正对手机，再点一次「回正」。"),
    ("只鼓一边的腮，她却两边都鼓", "手机只会说「在鼓腮」，不分左右，她是看嘴被挤向哪边来猜的。鼓的时候让嘴往另一边挤得明显一点。"),
    ("眨一只眼、挑一边眉毛没反应", "动作大一点试试，刘海和眼镜挡住时手机也看不准。"),
)


def own_address() -> str:
    """This computer's address in the home network, or ''. Nothing is sent."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return valid_address(s.getsockname()[0])
    except OSError:
        return ""


def firewall_command() -> str:
    """Lets this program hear the phone: UDP, from the home network only. Windows asks before it is done."""
    program = sys.executable.replace("'", "''")
    return ("Start-Process netsh -Verb RunAs -ArgumentList 'advfirewall firewall add rule name=\"Ha-Gemi face capture\" "
            f"dir=in action=allow protocol=UDP program=\"{program}\" remoteip=localsubnet profile=any'")


class FaceGuide(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("面部捕捉使用教程")
        self.setStyleSheet(STYLE)
        self.resize(720, 700)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        outside, cards = page("面部捕捉怎么用")
        lay.addWidget(outside)
        for title, rows in (("1. 手机上", PHONE), ("2. 桌宠这边", PET), ("连不上", TROUBLE), ("动作不对", MOVES)):
            c = Card(title)
            for name, words in rows:
                c.row(name, hint=words)
            if rows is TROUBLE:
                self._more_trouble(c)
            cards.addWidget(c)
        c = Card("隐私")
        c.note("手机只把表情的数值发给这台电脑，不传画面，也不经过网上。每次打开桌宠时，面部捕捉都是关着的。")
        cards.addWidget(c)
        cards.addStretch()
        buttons = QHBoxLayout()
        buttons.setContentsMargins(28, 0, 28, 18)
        buttons.addStretch()
        buttons.addWidget(button("知道了", self.accept, main=True))
        lay.addLayout(buttons)
        TitleBar(self)

    def _more_trouble(self, c: Card):
        mine = own_address()
        if mine:
            c.row("看看地址像不像", hint=tr("这台电脑的地址是 {mine}。手机的地址前三段一般和它一样，只有最后一段不同。", mine=mine))
        if sys.platform == "win32":
            self.btn_copy = button("复制命令", self.copy)
            c.row("手机上显示已连接，她却说收不到", self.btn_copy,
                  hint="多半是 Windows 防火墙挡住了。复制命令，在开始菜单里搜「PowerShell」打开，粘贴后按回车，系统询问时点「是」，"
                       "再重新点「开始」。它只允许这个程序接收同一个网络里的数据。装了别的安全软件的话，也要在里面放行。")
        elif sys.platform == "darwin":
            c.row("手机上显示已连接，她却说收不到", hint="到 系统设置 → 网络 → 防火墙 → 选项，允许桌宠接收连接。")
        c.note(tr("手机应用的端口是 {port}，不用改。", port=PORT))

    def copy(self):
        QApplication.clipboard().setText(firewall_command())
        self.btn_copy.setText("已复制")
