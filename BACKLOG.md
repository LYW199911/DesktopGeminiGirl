# 哈Gemi (DesktopGeminiGirl) Backlog

## 待办优化项

### 1. 高分屏 DPI 与自定义立绘清晰度适配（静态版 & 动态版）
- **背景**：部分 2K / 4K 或系统缩放比例为 125% / 150% / 200% 的用户反馈立绘偏模糊，且静态版替换横向/宽图时存在最大宽度 `220px` 硬性压缩。
- **计划方案**：
  - 将 `HighDpiScaleFactorRoundingPolicy` 调整为 `PassThrough`，减少非整数倍缩放插值模糊。
  - 静态版 (`ui/pet_widget.py`)：按 `target_height * devicePixelRatioF()` 进行高清重采样并设置 `setDevicePixelRatio(dpr)`，同时放宽或移除 `220px` 宽度硬限制，改为按视觉面积/长边自适应。
  - 动态版 (`ui/dynamic_pet_widget.py`)：当检测到屏幕 `dpr > 1.0` 或用户设置较大立绘高度时，自动优先加载全分辨率 `640×360` 图集，避免半分辨率降采样带来的锯齿与发虚。

### 2. 语音 / 文本指令控制电脑（Desktop Agent · 计划 v2.0 之后）
- **背景**：希望后续版本支持通过输入（文字或语音）让哈Gemi直接操作和控制电脑（如打开/切换应用、系统控制、执行本地任务或自动化工作流）。
- **规划方向（v2.0+）**：
  - 结合意图识别与工具调用（Function Calling / MCP / Computer Use），将自然语言指令拆解为安全的本地执行动作。
  - 引入权限分级与高危操作二次确认机制（如删除文件、执行终端命令、修改系统设置前弹窗或语音确认），避免误操作。
  - 配合可插拔动作沙盒与执行日志回溯，保证可控性与安全性。

### ~~3. 动态版与经典静态版合并为单一版本，支持自由切换~~ ✅ 已完成
- **背景**：当前同时维护静态版与动态版两个独立入口与发布包，更新、打包与用户选择成本较高。
- **已实现方案**：
  - 将 `main.py` 与 `main_dynamic.py` 合并为单一主程序入口（`main_dynamic.py` 保留兼容跳转），支持 `--mode dynamic|static` 与运行时热切换。
  - 在设置中心「语音与外观」新增 **桌宠立绘模式（动态立绘 / 经典静态立绘）**，保存即自动热切换桌宠组件并释放另一套贴图资源，同时保留「立绘与表情工坊」。
  - 统一 `UpdateDialog` 平台更新匹配逻辑，并在 `build_exe.bat` 中额外生成 `Ha-Gemi-Dynamic.exe` 别名，确保旧经典版与旧动态版自动更新后均无缝汇聚到同一套统一版本。

### 4. 桌宠物理互动、跨屏与多桌宠生态（参考经典 Shimeji 玩法 · 需开关可控）
- ~~**窗口碰撞与交互**：识别桌面活跃窗口边缘作为可站立/碰撞边界，支持半蹲爬行越过窗口、扒在屏幕或窗口边缘观察；并可独立开启「扛起窗口跑 / 带走窗口」等趣味互动（默认或可随时关闭，避免打扰办公）。~~ ✅ 已实现窗口顶部站立吸附跟随、贴窗边偷窥及可控「推走活跃窗口」趣味互动（[window_interaction.py](perception/window_interaction.py)）
- ~~**多屏幕与多桌宠互动**：支持从主屏跳跃/飞行跨入副屏；支持同时加载多个桌宠（如哈Gemi 与其他桌宠/鲸鱼）互相打招呼或交互。~~ ✅ 已实现：几块屏幕之间走、跳、飞（[screens.py](ui/screens.py)、[pet_travel.py](ui/pet_travel.py)），第二只桌宠与本地对话（[second_pet.py](ui/second_pet.py)、[pet_chat.py](brain/pet_chat.py)）

### 5. 陪伴向增强：健康提醒、本地知识库（省 Token）与内置小游戏
- **健康提示**：定时久坐、喝水、护眼与作息提醒，提升情绪价值与日常陪伴感。
- **本地知识库（Local RAG）**：支持导入个人学习资料/文档在本地构建向量或关键词检索库，问答时仅按需抽取相关片段，大幅减少 Token 消耗。
- **内置休闲小游戏**：增加轻量桌面互动小游戏。
- **自定义关系、称呼与持有者档案**：支持选择/自定义角色与用户的关系（朋友/家人/恋人/自定义）及专属称呼（不再硬编码“主人”），并可填写职业、作息与喜好卡片供对话参考。

#### 参考界面截图（本地留档，不随仓库公开）
- [1. 关系与称呼设置](docs/ref_inspiration/ref_1_relation_title.png)
- [2. 持有者信息与作息档案](docs/ref_inspiration/ref_2_holder_profile.png)
- [3. 个性化理解与分析视图](docs/ref_inspiration/ref_3_preference_analysis.png)
- [4. 细节偏好卡片](docs/ref_inspiration/ref_4_preference_cards.png)
- [5. 零 Token 健康提醒（喝水/活动 + 本地 227 条知识库）](docs/ref_inspiration/ref_5_health_reminders.png)
- [6. 轻量专注模式（仅本地操作频率信号）](docs/ref_inspiration/ref_6_focus_mode.png)
- [7. 内置小游戏示例（PPSSPP 掌机外嵌）](docs/ref_inspiration/ref_7_psp_minigame.png)

### 6. 修复动态版「移动期间触发动作变成平移」
- **背景**：在 `walk` / `walk_slow` / `jetpack_fly` 移动过程中若触发 `set_emotion`（如 `happy`、`shocked`、`thinking`），动画切走但坐标仍在推进，导致出现“播着站立动作在地上平移”的违和感。
- **计划方案**：引入 **动作与位移队列/互斥机制**——移动途中触发的情绪/反馈动作先进入待播队列，待到达目标点停稳后再顺序播放；或高优先级动作触发时先暂停位移。

### ~~7. 统一 macOS 打包产物并移除后续 Release 包名中的 `Dynamic_Classic`~~ ✅ 已完成
- **背景**：`v1.5.9` 为兼容旧版 `v1.5.8`（当同 Release 下存在 `Dynamic`/`Classic` macOS 包时，旧版更新器会忽略平台直接按版本关键词匹配），Windows 过渡包临时命名为 `Ha-Gemi_Dynamic_Classic_v1.5.9_Windows_x64.zip`。
- **已实现方案**：
  - 已将 `build_mac.sh` 与 `.github/workflows/build_mac.yml` 合并为单一统一 macOS 产物（`Ha-Gemi_vX.Y.Z_macOS_*.zip`）。
  - 自 `v1.5.10` 起，Windows 发布包恢复干净命名 `Ha-Gemi_vX.Y.Z_Windows_x64.zip`。
