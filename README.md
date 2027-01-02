# 哈Gemi · 会看屏幕、会吐槽的 Gemini 桌宠

![哈Gemi 背着喷气背包飞过桌面，落地后挥手吐槽](docs/media/hero.webp)

**哈Gemi（Desktop Gemini Girl）是一款免费的 Gemini 桌宠**：一只住在 Windows / macOS 桌面上的猫耳少女。她能看懂你屏幕上的游戏、视频和代码，用语音和气泡吐槽你、陪你聊天，还会自己走路、飞行、坐下和睡觉。

**[下载最新版](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest)** ｜ [快速上手](#快速上手) ｜ [她会做什么](#她会做什么) ｜ [常见问题](#常见问题) ｜ [隐私](#隐私与安全性) ｜ [致谢](#鸣谢与版权致谢-credits--acknowledgments) ｜ [English](#english)

| 你的电脑 | 下载哪个文件 |
| :--- | :--- |
| Windows 10 / 11 | `Ha-Gemi_…_Windows_x64.zip` |
| Mac（M 系列芯片） | `Ha-Gemi_…_macOS_AppleSilicon.zip` |
| Mac（Intel 芯片） | `Ha-Gemi_…_macOS_Intel.zip` |

> 哈Gemi 是爱好者制作的非官方项目，与 Google 没有关联。

---

## 第一次打开

下载、解压、双击打开以后，做两步就够了：

1. **接上 AI**：右键她打开设置中心，在「AI 模型」里选一家，点「测试连接」，保存。装了 Google Antigravity 并登录过的，不用填 Key；也可以用 Gemini Key、Vertex AI 或 OpenRouter。
2. **想用说话的方式聊**：按 `Ctrl + F1`，第一次会带你去下载本机语音识别（约 240 MB，免费，录音不出电脑）。

然后试试：双击她，让她点评你的屏幕；按 `Ctrl + Alt + S`，框一块问她；对她说「20分钟后叫我关火」。

---

## 她会做什么

没有特别注明的都是默认打开或随时可用的。

### 看屏幕、聊天

- **看屏幕吐槽**：认出你在玩的游戏、看的视频、写的代码，主动点评；也可以双击她或按 `Ctrl + F9` 随时叫。
- **聊天和语音**：打字或说话都行，她用语音回答。气泡下面有几句现成的回话，点一下就能接着聊。你一开口或发出文字，她正在念的话马上停。
- **定住画面问她**：按 `Ctrl + Alt + S`，屏幕定住，框出想问的地方，打字、说话或直接回车；全屏游戏里不框就问整屏。需要时她会在图上画圈、画箭头。截图只留最近一张，只在内存里，最多一小时。
- **让她改图**：定住画面后说「把背景换成雪地」「四周加个绿色滤镜」，能和原图对比，也能接着改。除 Antigravity 外要付费的 Key。
- **上网帮你查**（要用 Antigravity）：「搜一下…」，或者直接问天气、新闻、比分。没听过的梗她会自己去查，查过就记住；也可以告诉她「这是个梗」。只发你的问题、要查的名字和她的人设，不带截图和记忆。
- **会记事**：记得你说过的事。看过说明并同意后，还会记你的游戏队伍、看过的视频。记忆只存在本机，说话时会发给你自己选的 AI。
- **陪看模式**（默认关闭）：她坐在旁边和你一起看片、看直播、打游戏，实时看画面、听声音，用语音跟你聊。要用 Google 官方的 Gemini Key，[费用看这里](#陪看模式要花多少钱)。听电脑的声音只有 Windows 可以。

### 在桌面上生活

- **自己活动**：走来走去、坐下、打瞌睡，看哪里、做什么动作可以由 AI 自己选。摸头会开心，摸不同的地方反应不一样，拎起来会挣扎。喷气背包飞行默认关闭，在「说话与互动」里打开。
- **跟着音乐摇摆**（Windows）：电脑放歌时跟着节拍晃。只在本机听节拍，不录音、不保存，在「陪伴」里可以关。
- **躲在边上**：拖到屏幕左右两边松手，她躲在后面只露半张脸；拖到屏幕最顶上，她倒挂下来。鼠标放上去会多探出来一点。
- **重力和反重力**：正常重力下松手会掉回任务栏；右键「快捷开关」打开「反重力」，拖到哪里就停在哪里。
- **几块屏幕**：右键「互动」里点「去右边的屏幕」，她就过去；拖到哪块屏幕就落在哪块。
- **不挡事**：说话时气泡会避开你正在用的窗口。右键还能打开「鼠标穿透」和「全屏游戏时退到后台」（Windows）。
- **第二只桌宠**（默认关闭）：在「外观」里打开。可以是换了颜色的同款，也可以是你自己的图片，名字、大小、性格随你定。两只会接话、拌嘴、并排坐着，几乎不多花额度。
- **和别家的桌宠做邻居**（Windows）：桌面上有别的软件的桌宠时，她会过去打招呼，台词都在本地。
- **面部捕捉**（实验性）：用手机拍你的脸，她跟着你转头、眨眼、张嘴、鼓腮、挑眉。iPhone 用 VTube Studio，安卓用 MeowFace；手机只发表情数值，不传画面。右键 →「互动」→「面部捕捉」，里面有教程。

### 陪你做事

- **定时提醒**：「20分钟后叫我关火」「每天早上8点提醒我吃药」，到点准时叫你，都在本地，不花额度。错过的下次启动会补上。
- **陪你专注**：右键 →「专注模式」，选 25、45 分钟或自己定。她坐在旁边敲电脑不出声，你跑去玩满 3 分钟才轻轻提醒。
- **照顾自己**：坐满 90 分钟会提醒你起来走走；喝水、护眼、睡觉提醒默认关闭，在「陪伴」里打开。
- **听你安排**：「安静一会儿」「去睡觉」「专注25分钟」「可以说话了」，说了就做，不经过 AI。
- **打开网站**：「打开B站」「在B站上搜原神」「用谷歌搜显卡」，直接在浏览器里打开，不经过 AI。
- **陪着编程助手干活**（默认关闭）：Claude Code、Codex 或 Antigravity 做完了、有话问你时，她来叫你，把进度和问题写在气泡里。只在本机读，不念出来，也不发给 AI。
- **每周总结**（默认关闭）：时间花在哪、最长专注了多久，都在你电脑上算。要先打开「我的标签」里的记录。

### 帮你操作电脑（实验性，默认关闭，Windows）

在设置中心 →「说话与互动」→「帮你动手」里打开。

- **说一声就做**：「音量调到30」「声音切到耳机」「下一首」「把窗口放左边」「帮我截图」「打开桌面上的…」。也能在光标处替你打字，发送由你自己按。
- **点开她好奇的东西、发弹幕**：她先圈出位置、倒数 3 秒再点；弹幕每一条都先给你看原文，你点了才发。
- **全程操控**：打开控制条，**按住右 Alt 说话，松开就做**，例如「回到 QQ」「打开 B 站搜周杰伦」。可以选引擎：Hydrogen（经 Antigravity，更稳）、Gemini Live API（更快）或你平时用的模型，也可以选要不要带上记忆。按键能改。
- **随时能停**：动一下鼠标、按 `Esc` 或点「立即停止」。
- **用之前请知道**：付款、转账、关机、重启、彻底删除这类操作，她会拦下或先问你，但这是靠识别文字判断的，不能保证每次都认得出，别拿重要的文件和账号来试。全程操控时屏幕截图会发给你选的 AI，不想让它看到的窗口请先关掉。

### 打扮和人设

- **三种立绘**：Live2D 实时（默认）、动态 WebP、经典静态。Live2D 支持换色、RGB 炫彩、帽子、耳机和围巾。
- **你们的关系**：朋友、家人、恋人、主人与猫娘或者自己写，还能定她怎么叫你。音色、语速和性格也能改。
- **界面语言**：中文、英语、日语。

**调色盘**

![四种配色：原版、樱花、黑猫、RGB 炫彩](docs/media/palette.webp)

**动作和小道具**

![比心、石头剪刀布、打游戏、吃爆米花](docs/media/gestures.webp)

**装扮**

![猫耳耳机、圣诞帽和围巾、生日帽、星星睡帽](docs/media/outfits.webp)

> 上面动图里的换色、装扮和新动作要用「Live2D 实时」立绘，新安装默认就是它。从旧版升级会保留原来的选择，想换就到设置中心 →「外观」→「立绘」；也可以换成动态 WebP 立绘或经典静态立绘。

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

**Ha-Gemi (Desktop Gemini Girl) is a free, open-source AI desktop pet powered by Google Gemini, for Windows and macOS.** She is a cat-eared girl who lives on your desktop, looks at your screen (games, videos, code), teases you about it with voice and speech bubbles, and chats with you. She also walks, sits down, sways to your music and falls asleep on her own.

- Works with Google Antigravity (no API key needed), Google AI Studio, Vertex AI, and OpenAI-compatible APIs such as OpenRouter
- Real-time Live2D-style avatar (default): recolouring with RGB mode, outfits, gestures and props
- Freeze the screen with `Ctrl+Alt+S`, mark an area and ask her about it
- Offline speech recognition (one free download)
- Experimental, off by default, Windows only: hold right Alt and tell her what to do on your computer
- Download for Windows, Apple Silicon and Intel Macs: [latest release](https://github.com/LYW199911/DesktopGeminiGirl/releases/latest)

The interface is available in Chinese, English and Japanese. This is an unofficial fan project, not affiliated with Google.

---

## 支持的 AI 和语音

| AI | 要准备什么 | 说明 |
| :--- | :--- | :--- |
| **Google Antigravity** | 本机装好并登录 | 不用 Key，用你的订阅额度。能选哪些模型由你的订阅决定；联网搜索要用它 |
| **Google Gemini（AI Studio）** | API Key | 陪看模式和 Live 操控只能用它 |
| **Google Cloud Vertex AI** | GCP 项目 | 支持服务账号密钥、本机 gcloud 登录或 Token，区域推荐 `global` |
| **OpenRouter 等兼容 OpenAI 的接口** | 地址、Key、模型名 | 模型要能看图，才能看屏幕 |
| **本机模型** | LM Studio 或 Ollama | 不用 Key。LM Studio 可以直接在设置里启动、加载和卸载模型 |

- **她的声音**：默认用免费的 Edge-TTS，音色、语速、音高都能调；也可以用 Gemini 语音，或接入兼容 `/v1/audio/speech` 的接口（GPT-SoVITS、CosyVoice 等）。
- **听你说话**：本机识别（默认，要下载一次模型）、Gemini 听写或腾讯云。
- **自定义静态立绘**：可以上传自己的图片，白底会自动去掉。
- **更新**：有新版本时她会告诉你，在应用里看公告、下载更新。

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

<details>
<summary>展开看主要文件</summary>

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
│   ├── full_control.py         # 全程操控：安全检查、本地指令、常规模型
│   ├── acp_control.py          # 全程操控：经 Antigravity 的 Hydrogen
│   ├── live_control.py         # 全程操控：Gemini Live API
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
│   ├── uia_som.py              # 全程操控：读出窗口里的控件并编号
│   ├── smooth_input.py         # 全程操控：鼠标、键盘和随时停下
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
├── THIRD_PARTY_NOTICES.md      # 第三方代码的版权声明
├── requirements.txt            # Python 运行环境依赖
├── HaGemi.spec                 # 跨平台 PyInstaller 打包描述文件
├── build_exe.bat               # Windows 一键编译脚本
├── start_pet.bat               # Windows 一键启动脚本
├── build_mac.sh                # macOS 一键打包脚本 (.app & .zip)
└── start_pet.sh                # macOS 一键启动脚本
```

</details>

---

## 隐私与安全性

- **本地保存**：配置、记忆、立绘和音频缓存都保存在你的电脑上；
- **截图和聊天内容**：只发送给你选择的 AI 服务商，用来生成回复；语音合成和语音识别会把对应的文字或录音发给所选的语音服务。语音识别选「本机识别」时录音不出电脑，要先在设置中心「声音」→「对她说话」里下载约 240 MB 的模型；
- **全程操控**（默认关闭）：只在你下指令时截屏，发给你选的引擎。认出是登录、网银、密码这类窗口时不发它的画面和名字；
- **密钥**：只保存在本机的 `config.json`（macOS 在 `~/Library/Application Support/HaGemi/`），只用来请求你选的服务商；
- **陪看模式**：只有你点了「开始陪看」才会发送，期间屏幕上一直有提示。发送的是最前面窗口的画面、电脑播放的声音（可关）和你说的话（可关），都只发给 Google。密码、网银、邮箱、无痕窗口和你在「我的标签」里屏蔽的窗口在前面时，画面和电脑的声音都不发；
- **代码公开**：全部源代码都在本仓库，没有遥测或统计服务器。

---

## 鸣谢与版权致谢 (Credits & Acknowledgments)

### 角色和立绘

- **原版 Gemini 娘人设与主立绘**：画师 **[@ZipZipPipe](https://space.bilibili.com/4168597)**。
- **表情包与立绘差分**：B 站 UP 主 **[@Xx勿忘xX](https://space.bilibili.com/25914748)** 制作并分享（原帖：[⭐Gemini⭐分享几个Gemini的表情包和立绘无耳差分](https://www.bilibili.com/opus/1264669110489317411)）。
- **动作图集与音频**：[hunmer/aboutme-pets](https://github.com/hunmer/aboutme-pets) 提供了 120 帧的 WebP 动作序列和配套音频。

### 用到的开源项目

- **[Skye · 凌空](https://github.com/xiao346/skye)**（MIT）：「全程操控」的核心思路和部分实现移植自它，包括 Antigravity 热会话、读控件加编号标记（UIA + SoM）、平滑的鼠标动作、随时停下，以及按住右 Alt 说话。版权声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- **本机语音识别**：阿里 FunAudioLLM 的 [SenseVoiceSmall](https://github.com/FunAudioLLM/SenseVoice) 模型、[sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) 运行库、[Silero VAD](https://github.com/snakers4/silero-vad)。
- **界面和语音**：PyQt6、Edge-TTS。

### 参考过的项目

- [KCFindstr/hagemi-pet-agy](https://github.com/KCFindstr/hagemi-pet-agy)：桌宠与 Antigravity 会话联动；
- [lokicorvus/crosspet](https://github.com/lokicorvus/crosspet)：姿态切换、拎起来挣扎和边缘互动；
- [Monokumakuki/Antigravity-Star-Suite](https://github.com/Monokumakuki/Antigravity-Star-Suite)：桌面部件与状态监控。

---

## 许可证

本项目的代码以 [GNU GPL v3](LICENSE) 发布。第三方代码、模型、立绘和动作素材的权利归各自的作者，按它们自己的许可使用。
