# 哈Gemi · 会看屏幕、会吐槽的 Gemini 桌宠

![哈Gemi 背着喷气背包飞过桌面，落地后挥手吐槽](docs/media/hero.webp)

**哈Gemi（Desktop Gemini Girl）是一款免费的 Gemini 桌宠**：一只住在 Windows / macOS 桌面上的猫耳少女。她能看懂你屏幕上的游戏、视频和代码，用语音和气泡吐槽你、陪你聊天，还会自己走路、飞行、坐下和睡觉。

**[下载最新版](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest)** ｜ [快速上手](#快速上手) ｜ [常见问题](#常见问题) ｜ [English](#english)

| 你的电脑 | 下载哪个文件 |
| :--- | :--- |
| Windows 10 / 11 | `Ha-Gemi_…_Windows_x64.zip` |
| Mac（M 系列芯片） | `Ha-Gemi_…_macOS_AppleSilicon.zip` |
| Mac（Intel 芯片） | `Ha-Gemi_…_macOS_Intel.zip` |

> 哈Gemi 是爱好者制作的非官方项目，与 Google 没有关联。

---

## 她会做什么

- **看屏幕吐槽**：识别你正在玩的游戏、看的视频、写的代码，主动点评；也可以按 `Ctrl + F9` 随时叫她。
- **聊天和语音**：打字或说话都行，她会用语音回答，音色、语速和人设都能改。
- **陪看模式**（默认关闭）：她坐在旁边和你一起看片、看直播、打游戏，实时看画面、听声音，用语音跟你聊，随时可以插话。要用 Google 官方的 Gemini Key，费用跟看的时间走，一次和一天各有时间上限；说明和费用在设置中心「陪看模式」里。听电脑播放的声音只有 Windows 可以。
- **自己决定做什么**：看哪里、去哪里、做什么动作，可以由 AI 自己选。
- **点开她好奇的东西**（Windows，实验性，默认关闭）：看到想看的视频她会说出来，你回一句「那你看看」，她圈出位置、倒数 3 秒再点开，之后接着和你聊这个视频。随时可以拒绝；也可以让她「点下暂停」「点旁边的标签页」。付款、登录、删除这类按钮一律先问你，游戏里只动嘴不动手。
- **面部捕捉**（实验功能，需要「Live2D 实时」）：右键 →「互动」→「面部捕捉」→「开始」。用手机拍你的脸，她跟着你转头、眨眼、张嘴、鼓腮、挑眉。iPhone 用 VTube Studio（设置里打开「3rd Party PC Clients」），安卓用 MeowFace；手机和电脑要在同一个 Wi-Fi，手机只发表情数值，不传画面。连不上就看同一个菜单里的「使用教程」；
- **全屏游戏时退到后台**（Windows）：右键 →「快捷开关」里勾选。全屏打游戏时不显示立绘和气泡，语音和快捷键照常，退出全屏自动回来；看全屏视频不受影响；
- **鼠标穿透**：在右键菜单里点一下，点她会点到后面的窗口。要关掉，右键右下角的托盘图标。重启后总是关着的；
- **打开桌面上的东西**（同上，实验性）：说「打开桌面上的…」，她圈出图标、倒数 3 秒再打开；说「桌面上随便挑一个玩」，她自己挑；问「我桌面上有什么」，她会吐槽放了很久没动的东西。只会打开，不会移动或删除；脚本和安装程序总是先问你。这时会把桌面上的文件名发给你选的 AI 服务，像隐私的名字不发。
- **帮你操作电脑**（同上，实验性）：说「音量调到 30」「声音切到耳机」「屏幕暗一点」「打开蓝牙」「打开开始菜单」「把窗口放左边」「帮我截图」「打开任务管理器」，她替你做；夜间模式、壁纸这类没有开关可用的，她会打开对应的设置页面。能马上改回来的直接做，关蓝牙、锁屏、关窗口先倒数 3 秒，断开 Wi-Fi 一定先问你。她只会做一张固定清单里的事，关机、重启、睡眠、注销、删除和卸载都不在里面。
- **气泡不挡事**：她说话时，气泡会避开你正在用的窗口，挪到她旁边、脚下或头顶的空处；实在没地方（比如全屏）就照常在她左上角。
- **帮你发弹幕**（同上，实验性）：说「帮我发个弹幕」，可以自己给原话，也可以让她看着画面想一句。弹幕用你登录的账号公开发送，所以每一条都先给你看原文，你点「发送」才会发，不满意可以「换一句」。
- **喷气背包、散步、睡觉**：在桌面上走动、飞行、打瞌睡，摸头会开心，拎起来会挣扎。
- **重力和反重力**：正常重力下拎起来松手会掉回任务栏；反重力下拖到哪里就站在哪里，她自己要去别处时才背上喷气背包飞过去。右键「快捷开关」里打开「反重力」，「互动」里起飞、降落。你把视频或游戏切到全屏、任务栏不见了，她会保持原来的姿势落到屏幕底边，退出全屏再升回任务栏上面。
- **躲在边上**：把她拖到屏幕左右两边、窗口侧面松手，她躲在后面只露半张脸；拖到屏幕最顶上，她倒挂着只露出耳朵和呆毛（只有屏幕的上沿才这样，普通窗口的顶端不算）。鼠标放上去，她会多探出来一点（在侧面偶尔还会招手、甩尾巴），移开就缩回去。她会一直待在那里，直到你拖走她、点一下，或叫她做别的；躲在窗口边时窗口切到全屏，她先出来，退出全屏再躲回去。
- **几块屏幕**：右键「互动」里点「去右边的屏幕」，她就过去，地面一样高时走过去，差一点就跳，差得多就飞；拖到哪块屏幕就落在哪块屏幕上。拔掉屏幕后她会回到看得见的地方。
- **第二只桌宠**（默认关闭）：设置中心「外观」里打开，给她找个伴。可以是换了颜色的同款立绘，也可以是你自己的一张图片，名字、大小、性格随你定（天然呆、专拆台、高冷，或自己写），呼吸和动作的节奏也跟着性格走。主桌宠说话时她会接着往下说：主桌宠损你，她替你反驳，主桌宠再回嘴。叫她的名字，就由她来回你；跟她说「悄悄话」，小心被主桌宠听见。两只碰面会打招呼、聊几句、并排坐着，站到一起了会让开。接话和主桌宠的话一起写出来，几乎不多花额度；也可以选「只说本地台词」，完全不用 AI。你专注、陪看或开着面捕时，她们不聊天。
- **和别家的桌宠做邻居**（Windows）：桌面上有别的软件的桌宠（比如 Coopanion）时，她会打招呼、走过去说几句，站到一起了会让开，气泡也不挡着它。只有她这边在动，对方不会回应；台词都在本地，不用 AI。认不出来时在设置中心「外观」→「别家的桌宠」里选，也可以关掉。为了知道 Coopanion 这类铺满屏幕的桌宠站在哪，她会看那一个窗口的画面，只在内存里用一下，不保存也不上传。
- **会记事**：记得你说过的事，也会按你的喜好慢慢修正自己的性格；看过说明并同意后，也会记住你的游戏队伍、看过的视频。记忆只存在本机，但说话时会发给你自己选的 AI 服务。
- **提醒你照顾自己**：喝水、坐太久、歇歇眼睛、该睡觉了，各有开关和间隔，在设置中心「陪伴」里。只有「坐太久」默认打开（在电脑前坐满 90 分钟说一次，离开 5 分钟以上就重新算）。玩游戏、全屏看视频或者你不在时她会等着，不会攒一堆一起说。
- **上网帮你查**：跟她说「搜一下…」「帮我查查…」，或者直接问天气、新闻、比分，她上网查了再回答，约十几秒。平常聊天里拿不准的，她先照常回你，背后去查，查到再补一句；「这场比赛什么比分」会先看屏幕认出是哪场。她每天还会自己学一次最近的新梗和新鲜事。遇到没听过的梗，她会自己去查；没反应过来就告诉她「这是个梗」，她会去查你上一句。查过的梗会记在本地，下次提起就能直接接。气泡下面的按钮能打开来源网页。发出去的是你的问题、要查的名字和她的人设，不带截图和记忆。目前要用 Antigravity，开关在设置中心「AI 模型」里。
- **帮你打开网站**：「打开B站」「在B站上搜原神」「用谷歌搜显卡」「网易云搜周杰伦」「打开 github.com」，直接在你的浏览器里开一个新标签，不经过 AI。
- **帮你打字**（Windows，要先打开「帮你动手」）：点好输入框，说「输入 我晚点到」，她就打在光标那里；也可以说「帮我在 QQ 上输入 我晚点到」。只打字，发送由你自己按；内容不发给 AI，也不写进日志。
- **定时提醒**：打字或语音直接跟她说「20分钟后叫我关火」「明天早上8点叫我起床」「每天早上8点提醒我吃药」，到点准时叫你，玩游戏时也叫。「有哪些提醒」「取消提醒」也听得懂，语音听错一两个字也没关系。都在本地，不花额度；她没开着时错过的，下次启动会补上。
- **陪你专注**：右键她 →「专注模式」，选 25、45 分钟或自己定。她坐在旁边敲电脑，不出声；你跑去看视频、打游戏满 3 分钟，她最多轻轻说三次。结束时有一句小结，再陪你休息几分钟。
- **听你安排**：直接说「安静一会儿」「少说点话」「去睡觉」「专注25分钟」「开始陪看」，她马上照做，不经过 AI；说「可以说话了」「醒醒」「结束专注」就恢复。「安静一会儿」是 30 分钟，也可以说「安静两小时」；你定的提醒照常来。
- **随时能打断**：你一按语音键或发出文字，她正在念的和排队的话马上停，她自己在看屏幕、想话也会让路。连着发两句，她合在一起回，不会漏掉前一句。
- **定住画面问她**：按 `Ctrl+Alt+S`（设置里可改），屏幕立刻定住。平时用鼠标框出想问的地方，再打字、说话或直接回车；全屏的游戏或视频里她会站到画面上，不框就能直接问整屏，想看细也可以框。问题一发出就回到原来的窗口或游戏，她先用文字和语音回答。需要指位置时，她会在图上画圈、图钉、方框和箭头（黄色虚线是猜的），点气泡上的「看图」或在右键菜单里打开，能接着问、复制和另存。也能让她改图：说「四周加个绿色滤镜」「把背景换成雪地」，是标记还是改图由她自己判断；改一张大约半分钟，改好会提醒你，能和原图对比，接着说「再深一点」就在改好的上面改。只留最近一张，只在内存里，最多一小时。
- **电脑小命令**（Windows）：「音量调到30」「声音小一点」「静音」「下一首」「暂停」「截图」说了就做，不经过 AI。要先在设置里打开「帮你动手」。
- **陪着编程助手干活**（默认关闭）：Claude Code、Codex 或 Antigravity 忙的时候，她也坐下敲电脑；做完了（干了一分钟以上的）或者有话问你时告诉你。她会把做到第几步、结果和它问你的话写在气泡里；只在本机读，不念出来，不上传，也不发给 AI。
- **跟着音乐摇摆**（默认关闭，Windows）：电脑放歌时跟着节拍晃。声音只在本机算节拍，不保存。这两个开关都在设置中心「陪伴」里。
- **每周总结**：时间花在工作、视频还是游戏上，最长专注了多久，最常用什么软件，比上周多还是少，都在你电脑上算。要先打开「我的标签」里的记录（默认关闭）。想听她用 AI 点评时再点按钮，只发几个总时长。
- **你们的关系**：朋友、家人、恋人、主人与猫娘或者自己写，还能定她怎么叫你，在设置中心「人设」里。
- **换色和装扮**：头发、眼睛、衣服随意换色，支持 RGB 炫彩，还有帽子、耳机和围巾。
- **随 Antigravity 启动**（Windows，可选）：打开 Antigravity，她就自己出来。

**调色盘**

![四种配色：原版、樱花、黑猫、RGB 炫彩](docs/media/palette.webp)

**动作和小道具**

![比心、石头剪刀布、打游戏、吃爆米花](docs/media/gestures.webp)

**装扮**

![猫耳耳机、圣诞帽和围巾、生日帽、星星睡帽](docs/media/outfits.webp)

> 上面动图里的换色、装扮和新动作需要先开启实时立绘：设置中心 →「外观」→「立绘」→ **Live2D 实时**。默认是动态 WebP 立绘，也可以换成经典静态立绘。

---

## 常见问题

### 有没有 Gemini 桌宠？
有，哈Gemi 就是。它直接接入 Google Gemini，能看屏幕、聊天和语音吐槽，支持 Windows 和 macOS，可以在 [Releases](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest) 免费下载。

### 一定要有 Gemini API Key 吗？
不一定。有 Google Antigravity 的话，可以直接使用本机已登录的账号，不用填 Key。否则可以用 Google AI Studio 的 API Key、Vertex AI，或者 OpenRouter 等兼容 OpenAI 格式的接口。

### 要花钱吗？
软件本身免费。AI 调用按你选择的服务商规则计算，会消耗对应账号的额度或产生费用。

### 陪看模式要花多少钱？
用付费的 Gemini Key，按默认设置大约每小时 0.8～2.4 美元，价格以 [Google 的价格页](https://ai.google.dev/gemini-api/docs/pricing#gemini-live-1)为准。免费的 Key 不收钱，但 Google 会用你发过去的内容改进产品，也可能有人工查看，而且一天只有 20 次免费额度，以 [Google 的额度说明](https://ai.google.dev/gemini-api/docs/rate-limits)为准。默认一次最多 20 分钟、一天最多 60 分钟，设置里可以改。陪看结束时说的金额是按 Google 报回的用量乘官方单价算的，不是实际账单。

### 陪看时她听不到我说话？
看屏幕上的陪看提示：听到了会显示「听到你说：……」，日志里也有。没有显示就靠近麦克风一点，或者按住语音键再说。她靠设置里的「语音识别」分清你和影片里的人，所以那里要能用。

### 她会上传我的屏幕吗？
需要看屏幕时，截图会发给你自己选择的 AI 服务商，用来生成点评，不会发给本项目的作者。登录、密码、银行、邮箱这类窗口她不看，截图里露出来的部分也会涂掉。不想让她主动看屏幕，可以在右键菜单的「快捷开关」里关掉自动感知，只在按 `Ctrl + F9` 时才让她看。打开了「Dev 桌面互动」时，你的话提到屏幕上的东西，也会随这句话发送一张当前窗口的截图。用「定住画面问她」时，只发你框住的那一块；全屏时没框就发整块屏幕。都是问题发出后才发；让她改图时，同一张图会再发给同一家的画图服务。里面的隐私窗口先涂掉，要不要给她看由你点；开着 `config.json` 的窗口一律涂掉。API Key 只保存在你的电脑上。

### 让她改图要花钱吗？
看你用哪家 AI，每次只画一张，失败了也不会自动重试：

- **Antigravity**：用你的订阅额度，不另外收费。
- **Google AI Studio（Gemini）、Vertex AI**：画图没有免费额度，要付费的 Key，按 Google 的价格一张几美分。
- **OpenAI 官方、OpenRouter**：按它们的画图价格另外收费。
- **其他兼容接口、本机模型**：不支持改图，她会直接告诉你。在图上标记照样能用。

### 系统盘越来越小，是她占的吗？
用 Antigravity 时有可能：它的命令行会把每次对话和截图都存在系统盘的用户文件夹里，和桌宠装在哪个盘无关，也不会自己清。在设置中心 →「AI 模型」→「缓存」里能看到占了多少，也能手动清理，或者打开「自动清理」（默认关闭），她空闲时每半小时删一次。她不会再读这些旧记录，删掉不影响她的记忆，但找不回来。

清理只管她的对话，你自己用 Antigravity 的对话不动。用别家的 AI 没有这种缓存。

### Mac 提示「已损坏，无法打开」怎么办？
应用没有经过 Apple 签名公证。把它放进「应用程序」后，在终端执行 `xattr -cr /Applications/Ha-Gemi.app` 再打开。

### 遇到问题去哪里反馈？
可以提交 [Issue](https://github.com/LYW199911/DesktopGeminiGirl/issues)，或加 QQ 群 1135775083。

---

## English

**Ha-Gemi (Desktop Gemini Girl) is a free AI desktop pet powered by Google Gemini, for Windows and macOS.** She is a cat-eared girl who lives on your desktop, looks at your screen (games, videos, code), teases you about it with voice and speech bubbles, and chats with you. She also walks, flies with a jetpack, sits down and falls asleep on her own.

- Works with Google Antigravity (no API key needed), Google AI Studio, Vertex AI, and OpenAI-compatible APIs such as OpenRouter
- Real-time Live2D-style avatar (experimental): recolouring with RGB mode, outfits, gestures and props
- Download for Windows, Apple Silicon and Intel Macs: [latest release](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest)

The interface is available in Chinese, English and Japanese. This is an unofficial fan project, not affiliated with Google.

---

## 详细功能

- **三种立绘**：
  - **动态 WebP 立绘**（默认）：120 帧动作序列，支持 8 ~ 24 FPS 调节；
  - **Live2D 实时立绘**（实验性）：分层实时绘制，支持换色、装扮、视线跟随、摸头和口型；
  - **经典静态立绘**：低功耗，支持 4 表情立绘工坊与本地一键去白底换装。
- **全局屏幕多模态感知**：
  - 跨平台支持 Windows 与 macOS：自动识别当前前台活跃窗口（应用名与窗口标题，支持 macOS 原生 System Events 智能提取），针对不同场景智能唤醒多模态视觉推理：
    - **游戏战况锐评**：识别逆风劣势、逆天死法与下饭操作，毒舌不留情！
    - **视频与直播接梗**：深度参与 UP 主台词与弹幕互动，弹幕接梗妙语连珠！
    - **码字与工作摸鱼抓包**：报错抓现行、代码发呆吐槽、摸鱼立刻警告！
- **多模型与多服务商全渠道支持**：
  - **Google Antigravity 订阅通道 (免Key/烧会员额度)**：
    - 针对有 Antigravity 会员订阅的开发者量身打造，**无需申请或配置任何 API Key**；
    - 自动复用本机已登录的 Google Antigravity 会员凭证（支持 `google-antigravity` Python SDK 与 `agy` 原生 CLI 双通道桥接）；
    - 模型列表直接向 `agy` 读取，你的订阅里有什么就能选什么（如 `gemini-4-hydrogen`、`claude-sonnet-5-5`）；
    - 彻底远离 AI Studio 429 免费池排队限流，也无需担心 Vertex AI 产生意外账单扣费，真正实现“桌宠整天挂机随心烧会员算力”。
  - **Google Cloud Vertex AI (GCP 算力/赠金通道)**：
    - 针对 AI Studio 高峰期频繁忙碌 (429 / Resource Exhausted) 的高可用解决方案；
    - 完整支持 **`gemini-4-argon`**（Google 最新旗舰推理与 Agent 思考大模型）、`gemini-2.5-flash`、`gemini-2.5-pro` 等；
    - 默认采用 `global` 全球调度区域（自动跨地区负载均衡，超高可用与抗并发）；
    - 支持三种免折腾认证方式：**GCP 服务账号 JSON 密钥文件**、**本地 gcloud CLI / ADC 自动免密读取**、或 **Vertex API Key / Bearer Token**；
    - 自动过滤思考模型的思维链路（Thought/Reasoning），保证桌宠气泡播报纯净灵动。
  - **Google Gemini 原生 (AI Studio)**：内置 gemini-2.5-flash、gemini-2.0-flash、gemini-1.5-pro 等标准 API 接口，全面兼容新版 AQ 开头授权密钥与传统 AIzaSy 密钥；
  - **OpenRouter / OpenAI 兼容接口**：支持自定义 API URL（如 OpenRouter、OneAPI、第三方中转站），自由填入 `anthropic/claude-3.5-sonnet`、`openai/gpt-4o`、`deepseek/deepseek-chat` 等视觉大模型。
- **跨平台原生语音与音效引擎**：
  - **Windows**：底层基于 Windows MCI 多媒体引擎，毫秒级即时播报与插话打断；
  - **macOS**：原生基于系统级 `afplay` 音频引擎，零外置依赖，极速响应并支持随时切断打断。
- **表情工坊与立绘差分**：
  - 内置 4 套情绪立绘差分（自信傲娇、呆萌疑惑、抱头震惊、无语擦汗）；
  - AI 给每句话选一种情绪（开心、喜欢、兴奋、感动、得意、坏笑、好奇、灵光一闪、震惊、无奈、嫌弃、害羞、生气、难过、犯困、心虚、嘴馋、晕乎乎），动态立绘会带着对应的表情把话说完；静态立绘切换到最接近的一张；
  - **支持本地上传任意立绘**：内置智能去白底抠图算法，任意白底 JPG/PNG 自动秒转透明背景立绘。
- **自适应漫画气泡框**：
  - 纯白可爱圆角漫画气泡框配系统自适应黑体字体（macOS 完美匹配苹方 PingFang SC / 华文黑体，Windows 完美匹配微软雅黑），自带萌系小尾巴；
  - 动态预计算尺寸，根据长短句自动缩放，逐字打字机动效，支持右上角一键关闭与自由拖拽。
- **高品质神经语音与自定义语音模型 (TTS)**：
  - 内置丰富 Edge-TTS 拟真音色（新增超自然台湾软萌甜妹「晓臻」、经典傲娇「晓伊」、知性「晓晓」、二次元萌系「七海 Nanami」、东北/陕西方言妹等，彻底告别生硬机械音）；
  - 支持语速（Rate）与语调音高（Pitch）自由滑块微调；
  - **支持自定义语音模型 / 本地克隆 API**：支持接入 OpenAI 兼容的 `/v1/audio/speech` 语音合成接口（如本地 **GPT-SoVITS**、**CosyVoice**、**Fish Audio** 等声音克隆项目），随心为桌宠赋予你的专属角色音色！
  - 支持随时快捷键一键静音。
- **现代化独立 GUI 控制台与系统托盘**：
  - 精简的设置中心：页面上只放常用的选项，不常用的在「通用」→「更多选项」里；
  - 跨平台开机自启（Windows 注册表 `Run` 项 / macOS `LaunchAgent` 用户守护项）；
  - 随 Antigravity 启动（Windows，设置中心 →「通用」→「跟着 Antigravity 启动」）；
  - 托盘小图标双击唤出、桌宠右键菜单。
- **应用内检查更新与版本公告中心 (In-App Updates & Releases)**：
  - **开机自动感知**：应用启动时在后台静默异步查询 GitHub Releases，发现新版本时哈Gemi会主动通过动作、气泡与语音撒娇提醒主人更新；
  - **可视化更新公告阅读器**：设置中心「通用」页一键唤出“检查更新与公告”，在应用内直接阅读富文本排版的最新版本特性、开源致谢与更新日志；
  - **一键极速直连下载**：内置多线程流式下载器，进度条直观显示，一键自动保存至系统【下载】文件夹并弹出定位。
- **安全与隐私保护**：
  - 密钥只保存在本机的 `config.json`（macOS 打包后保存在 `~/Library/Application Support/HaGemi/`），只用于请求你选择的服务商；
  - 拥有专属“桌宠自免盾”，永远不会检索或锐评自己与控制台窗口。

---

## 常用快捷键

| 快捷键 (Windows) | 快捷键 (macOS) | 鼠标交互 | 功能说明 |
| :--- | :--- | :--- | :--- |
| **`Ctrl + F9`** | **`Cmd + F9`** 或 **`Ctrl + F9`** | **双击桌宠** | 立即召唤哈Gemi对当前屏幕/前台窗口进行视觉锐评 |
| **`Ctrl + Alt + S`** | **`Ctrl + Alt + S`** | 右键菜单「互动」→「定住画面问她」 | 定住画面，框一块问她（全屏时不框就问整屏）；她回答，需要时在图上标出来 |
| **`Ctrl + F10`** | **`Cmd + F10`** 或 **`Ctrl + F10`** | - | 切换语音播报（开启 / 静音） |
| **`Ctrl + F1`** | **`Cmd + F1`** 或 **`Ctrl + F1`** | - | 开始录音；再次按下后停止并通过语音识别，文字发送给桌宠 |
| **`Ctrl + F11`** | **`Cmd + F11`** 或 **`Ctrl + F11`** | **滚轮滑动立绘 / 鼠标中键** | 瞬间循环切换下一个立绘姿态/表情差分 |
| - | - | **右键桌宠 / 双击托盘图标** | 打开【设置中心】 |
| - | - | **点击气泡右上角 `×`** | 快速关闭当前说话气泡 |

---

## 快速上手

### 方式一：下载安装包（推荐）

1. 到 [Releases](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest) 下载对应系统的 zip，解压；
2. Windows 双击 `Ha-Gemi.exe`，Mac 打开 `Ha-Gemi.app`；
3. 右键桌宠打开设置中心，在「AI 模型」里选择 AI 接口，点【测试连接】后保存。

### 方式二：源码运行（Windows / macOS）

1. **克隆仓库并安装依赖**：
   ```bash
   git clone https://github.com/LYW199911/DesktopGeminiGirl.git
   cd DesktopGeminiGirl
   pip install -r requirements.txt
   ```

2. **配置与启动**：
   - **Windows**：
     ```bash
     start_pet.bat
     # 或者 python main.py
     ```
   - **macOS**：
     ```bash
     chmod +x start_pet.sh
     ./start_pet.sh
     # 或者 python3 main.py
     ```

3. **macOS 首次运行系统权限授权**：
   macOS 的安全隐私机制要求应用在使用系统能力时获得授权。请在 macOS **「系统设置」 -> 「隐私与安全性」** 中为当前运行的终端（如 Terminal、iTerm2、VSCode）或打出的 `Ha-Gemi.app` 开启以下权限：
   - **辅助功能 (Accessibility)**：用于全局快捷键（`Cmd+F1`、`Cmd+F9` 等）监听；
   - **屏幕录制 (Screen Recording)**：用于桌宠截取前台窗口进行视觉理解；
   - **麦克风 (Microphone)**：用于语音对线录音输入。

4. **配置 API 渠道**：
   - 启动后右键桌宠或点击托盘图标，在【AI 模型】中选择你的接口类型：
     - **Google Antigravity 订阅通道 (推荐)**：
       1. 零配置，无需填任何 Key；
       2. 在模型下拉框里选一个；列表会自动读取，也可以点「刷新」；
       3. 点击【测试连接】即可直接使用本机 Antigravity 会员配额！
     - **Google Cloud Vertex AI (GCP 算力/赠金)**：
       1. 区域推荐 `global`，模型推荐 `gemini-4-argon`（体验最新思考推理大模型）或 `gemini-2.5-flash`；
       2. 填入 GCP 项目 ID；
       3. 认证方式任选其一：点击【选择…】选择 GCP 服务账号 JSON 密钥文件，或若本地已登录 gcloud 则直接留空凭据即可自动识别！
     - **Google Gemini 官方原生接口 (AI Studio)**：填入 AI Studio API Key（兼容 `AQ` 与 `AIzaSy` 前缀）。
     - **OpenRouter / OpenAI 兼容接口**：填入 URL 与 Key。用 OpenAI 自己的 Key 时点「OpenAI 官方」。用本机的模型时点「本机 LM Studio」或「本机 Ollama」，不用填 Key；LM Studio 可以直接在这一页启动、加载和卸载模型，也可以设成开桌宠时自动加载。
   - 点击【测试连接】并保存即可！

### 更多选项

这些不常用的选项在 设置中心 →「通用」→「更多选项」里直接改；只跟某个功能有关的（比如陪看、HachiMic），打开那个功能后才出现。也可以改 `config.json`，名字如下：

| 名字 | 默认 | 作用 |
| - | - | - |
| `api_timeout` | `35` | AI 最多等多少秒 |
| `token_budget_rmb` | `50` | 每月预算（元），只用来显示进度 |
| `token_price_currency` | `"USD"` | 自己填单价时的货币：USD 或 CNY |
| `comment_on_games` | `true` | 玩游戏时主动点评 |
| `comment_on_videos` | `true` | 看视频和直播时主动点评 |
| `comment_on_work` | `true` | 工作、写代码时主动点评 |
| `smart_talk_enabled` | `true` | 看情况说话：没有新鲜事就少说，你离开电脑就先不说 |
| `bubble_duration` | `8` | 气泡停留几秒 |
| `gravity_mode` | `"normal"` | 重力：normal 或 anti（右键菜单也能改） |
| `roam_screens` | `false` | 接了几块屏幕时，她偶尔自己去别的屏幕（有全屏内容的不去） |
| `ai_intent_enabled` | `true` | 让 AI 决定她看哪里、做什么动作 |
| `ai_idle_think_minutes` | `8` | 没人理她时，隔几分钟想一次 |
| `window_interaction_enabled` | `false` | 站在窗口上、贴边偷看 |
| `window_carry_enabled` | `false` | 扛着窗口跑、推窗口 |
| `auto_update_mode` | `"download_prompt"` | 有新版本时：download_prompt、notify_only 或 download_and_install |
| `dynamic_fps` | `15` | 动态立绘的帧率，8 到 24 |
| `dynamic_low_memory_mode` | `true` | 省内存（12 帧）；关掉更顺滑 |
| `live_watch_frame_seconds` | `5` | 陪看时隔几秒看一眼画面 |
| `live_watch_away_minutes` | `15` | 陪看时多少分钟没有动静就停 |
| `live_watch_model` | `"gemini-live-1"` | 陪看用的实时模型 |
| `gemini_tts_model` | `"gemini-3.8-flash-tts"` | Gemini 语音的模型 |
| `hachimic_url` | `"http://127.0.0.1:8794"` | HachiMic 的地址 |

---

### 方式三：打包为独立分发程序

- **Windows 打包 (.exe)**：
  ```bash
  build_exe.bat
  ```
  打包生成于 `dist\Ha-Gemi\`，直接双击 `Ha-Gemi.exe` 即可运行。

- **macOS 打包 (.app & .zip)**：
  ```bash
  chmod +x build_mac.sh
  ./build_mac.sh
  ```
  打包生成于 `dist/Ha-Gemi.app` 与 `dist/Ha-Gemi-macOS.zip`。  
  > **macOS 提示“已损坏，无法打开”解决办法**：  
  > 因未经 Apple 开发者签名公证，在另一台 Mac 解压打开时若提示损坏，在终端执行以下命令清除隔离属性即可正常运行：
  > ```bash
  > xattr -cr /Applications/Ha-Gemi.app
  > ```

---

## 目录结构

```text
DesktopGeminiGirl/
├── assets/                     # 桌宠立绘、图标与表情差分
│   ├── app_icon.ico            # Windows 托盘与窗口图标
│   ├── app_icon.icns           # macOS 高清视网膜应用图标
│   ├── avatar_standing.png     # 傲娇自信立绘
│   ├── avatar_bust.png         # 疑惑Q版立绘
│   ├── avatar_shocked.png      # 震惊表情
│   └── avatar_relieved.png     # 害羞擦汗表情
├── brain/                      # AI 推理大脑
│   ├── gemini_client.py        # Gemini 原生 / Vertex AI / Antigravity 订阅 / OpenRouter 调度引擎
│   ├── prompts.py              # 元气毒舌人设与多场景提示词构建
│   ├── live_session.py         # 陪看：Gemini Live API 实时连接
│   ├── live_watch.py           # 陪看：提示词、价格与时长上限
│   ├── context_memory.py       # 上下文记忆管理
│   ├── relationship.py         # 她和你的关系、她怎么叫你
│   ├── reminders.py            # 喝水、久坐、眼睛、睡觉提醒的规则（本地）
│   ├── timers.py               # 听懂「20分钟后叫我」并记住（本地）
│   ├── focus.py                # 专注计时的规则（本地）
│   ├── self_orders.py          # 听懂「安静一会儿」「去睡觉」（本地）
│   ├── computer_orders.py      # 听懂「音量调到30」「下一首」「截图」（本地）
│   ├── agy_cache.py            # Antigravity 留下的对话和截图：统计、清理
│   ├── picture_talk.py         # 定住画面问她：问法、她画的标记怎么读
│   ├── picture_edit.py         # 让她改图：各家的画图接口和模型名
│   ├── weekly.py               # 每周总结的统计（本地）
│   ├── companion_lines.py      # 上面几样用到的台词
│   └── rate_limiter.py         # 智能感知冷却与场景限流器
├── perception/                 # 屏幕与桌面环境感知
│   ├── window_tracker.py       # 跨平台 (Win32/macOS System Events) 前台活跃窗口与场景分类
│   ├── screen_capture.py       # 高性能局部/全屏屏幕截图与多模态图像压缩
│   ├── live_eyes.py            # 陪看：前台窗口画面与私密窗口检查
│   ├── live_ears.py            # 陪看：麦克风里主人说话的检测
│   ├── system_audio.py         # 陪看：电脑正在播放的声音 (Windows WASAPI)
│   ├── local_asr.py            # 本机语音识别 (SenseVoice) 与 Gemini 听写
│   ├── voice_model.py          # 下载本机语音识别的模型
│   ├── voice_finder.py         # 判断录音里有没有人说话
│   ├── tencent_asr.py          # 腾讯云一句话语音识别
│   ├── front_window.py         # 前台是哪个窗口，让它退到后台、再切回来
│   ├── hotkey_listener.py      # 全局键盘快捷键监听 (支持 Win/Mac 跨平台修饰键)
│   └── system_hotkey.py        # 由 Windows 自己登记的快捷键（定住画面问她）
├── tts/                        # 语音播报模块
│   ├── live_voice.py           # 陪看：边收边播她的声音
│   └── edge_speaker.py         # 微软 Edge-TTS 异步语音生成与播放 (Win32 MCI / macOS afplay)
├── ui/                         # 界面与交互设计
│   ├── bubble_widget.py        # 自适应防塌陷漫画白气泡框 (PingFang SC / 微软雅黑 字体兼容)
│   ├── pet_widget.py           # 悬浮桌宠挂件（支持拖拽、右键菜单、悬浮晃动）
│   ├── settings_window.py      # 全功能 GUI 设置中心 (含 Vertex AI、Antigravity 会员与各渠道配置)
│   ├── neighbour.py            # 和别家的桌宠打招呼、让路
│   ├── companion.py            # 提醒、专注和每周总结与桌宠之间的连接
│   ├── self_orders.py          # 「安静一会儿」「去睡觉」「专注25分钟」说了就做
│   ├── weekly_dialog.py        # 每周总结窗口
│   ├── live_watch.py           # 陪看模式的总控（另有 live_badge.py 屏幕提示、live_watch_tab.py 设置页）
│   ├── ask_picture.py          # 定住画面问她：从按键到回答（snip.py 定格、提问和框选，picture_window.py 看标记的小窗口）
│   ├── cache_rows.py           # 设置里的「缓存」
│   ├── tray_icon.py            # 系统托盘菜单
│   ├── interaction_dialog.py   # 吐槽交互对话框
│   └── img_utils.py            # 智能白色背景抠图转换工具
├── config_manager.py           # 配置管理与跨平台开机自启 (Win 注册表 / macOS LaunchAgent)
├── log_manager.py              # Qt 线程安全日志系统
├── app_paths.py                # 跨平台与 PyInstaller 冻结路径解析 (macOS Application Support 适配)
├── main.py                     # 程序入口、跨平台单实例锁与生命周期管理
├── config.example.json         # 配置文件示例（不含敏感 API Key）
├── requirements.txt            # Python 运行环境依赖
├── HaGemi.spec                 # 跨平台 PyInstaller 打包描述文件
├── build_exe.bat               # Windows 一键编译脚本
├── start_pet.bat               # Windows 一键启动脚本
├── build_mac.sh                # macOS 一键打包脚本 (.app & .zip)
└── start_pet.sh                # macOS 一键启动脚本
```

---

## 隐私与安全性

- **本地保存**：配置、记忆、立绘和音频缓存都保存在你的电脑上；
- **截图和聊天内容**：只发送给你选择的 AI 服务商，用来生成回复；语音合成和语音识别会把对应的文字或录音发给所选的语音服务。语音识别选「本机识别」时录音不出电脑，要先在设置中心「对她说话」里下载约 240 MB 的模型；
- **陪看模式**：只有你点了「开始陪看」才会发送，期间屏幕上一直有提示。发送的是最前面窗口的画面、电脑播放的声音（可关）和你说的话（可关），都只发给 Google。密码、网银、邮箱、无痕窗口和你在「我的标签」里屏蔽的窗口在前面时，画面和电脑的声音都不发；
- **代码公开**：全部源代码都在本仓库，没有遥测或统计服务器。

---

## 鸣谢与版权致谢 (Credits & Acknowledgments)

- **本机语音识别**：模型是阿里 FunAudioLLM 的 [SenseVoiceSmall](https://github.com/FunAudioLLM/SenseVoice)，运行库是 [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)，判断有没有人说话用的是 [Silero VAD](https://github.com/snakers4/silero-vad)。
- **开源生态与动作资源致谢**：
  - **[hunmer/aboutme-pets](https://github.com/hunmer/aboutme-pets)**：提供了 100 款 120 帧连贯 WebP 动作序列图集与高质量配套音频，为动态版动作呈现提供了核心资产支持；
  - **[KCFindstr/hagemi-pet-agy](https://github.com/KCFindstr/hagemi-pet-agy)**：探索了基于 Google Antigravity 原生 Sidecar 桌面萌宠与转录会话感知联动的优秀方案；
  - **[lokicorvus/crosspet](https://github.com/lokicorvus/crosspet)**：为多姿态状态机、60 FPS 悬空挣扎物理反馈与边缘交互提供了极具价值的实现参考；
  - **[Monokumakuki/Antigravity-Star-Suite](https://github.com/Monokumakuki/Antigravity-Star-Suite)**：为桌面部件与感知监控设计提供了宝贵的工程参考。
- **桌宠立绘与表情差分出处**：感谢 B 站 UP 主 **[@Xx勿忘xX](https://space.bilibili.com/25914748)** 制作并分享的 Gemini 表情包与立绘差分（动态专栏原帖：[⭐Gemini⭐分享几个Gemini的表情包和立绘无耳差分](https://www.bilibili.com/opus/1264669110489317411)）。
- **原立绘人设原创**：原版 Gemini 娘人设与主立绘出处为画师大佬 **@zipzip**。
- **开源生态**：感谢 PyQt6、Edge-TTS 与 Google Gemini 提供的强大生态支持。
