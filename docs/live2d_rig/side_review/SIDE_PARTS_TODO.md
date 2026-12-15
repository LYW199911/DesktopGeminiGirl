# 哈Gemi 侧身（3/4 朝右）部件：完整改进清单

更新：2026-12-13。给 Nano Banana（Gemini 生图）逐项检查、重画用。

## 本文件夹里有什么

| 路径 | 内容 |
|---|---|
| `drive_latest/` | Google Drive「哈Gemi」文件夹里每个侧身部件的**最新版**原图（1752×2336，透明 PNG），共 45 个，文件名和云端一致 |
| `drive_latest/side_full_ref.png` | 侧身完整参考图，所有部件都要和它对齐 |
| `aligned_864/` | 已经对齐、缩小到 864×1152、正在给程序用的 34 个部件 |
| `side_comp2.png` | 第 3 轮所有部件拼起来和参考图对比 |
| `align_face.png` | 脸部部件对齐后的特写（参考图、拼合、半闭眼、开心嘴、啊嘴） |
| `new_parts_check.png` | 最新上传的近侧小臂、近侧小腿放进拼合后的对比 |

注意：`drive_latest/side_skirt_side.png` 实际是 WebP 格式，只是扩展名写成 .png。

## 通用要求（每个部件都适用）

1. 画布 **1752×2336**，背景**完全透明**（不要灰色纹理、不要白底）。
2. 部件画在**和 `side_full_ref.png` 完全相同的位置和大小**上：把部件叠到参考图上应当严丝合缝。不要居中、不要放大、不要挪位置。
3. 角色朝**右**（3/4 侧身）。`near` = 离观众近的一侧（画面左边/前面），`far` = 远的一侧（被身体挡住一部分）。
4. 一个文件只画一个部件，不要带上相邻部件（例如手臂不要带肩膀毛球以外的身体，腿不要带鞋子以外的东西）。
5. 关节处多画一点被遮住的部分（约 20–40 px），方便转动时不露缝。
6. 画风、线条粗细、配色和参考图保持一致。

下面的坐标都是 1752×2336 画布上的像素坐标（x 向右、y 向下）。

## 一、必须重画（9 项）

| # | 文件 | 问题 | 要求 / 状态 |
|---|---|---|---|
| 1 | `side_tail.png` | 42% 画到了参考图人物外面；左边被画布切掉；比参考图细 | ✅ 已生成 `side_tail(2).png`（完整不裁切，`minX=16`，`dx=0 dy=0`，`on_empty=1%`） |
| 2 | `side_ahoge.png` | 和旧文件完全一样，74% 在参考图外 | ✅ 已生成 `side_ahoge(2).png`（头顶 `(922,87)..(1149,302)`，`dx=0 dy=0`，`on_empty=2%`） |
| 3 | `side_eye_far_half.png` | 画成了近侧眼睛的大小（宽 230 px），位置也在近侧眼 | ✅ 已生成 `side_eye_far_half(2).png`（远侧窄框 `(1208,756)..(1297,891)`，宽 `90px`） |
| 4 | `side_eye_far_closed.png` | 同上，太宽（200 px） | ✅ 已生成 `side_eye_far_closed(2).png`（远侧窄框 `(1194,869)..(1285,901)`，宽 `92px`） |
| 5 | `side_eye_far_sclera.png` | 同上，太宽（160 px） | ✅ 已生成 `side_eye_far_sclera(2).png`（4× 抗锯齿窄框眼白，含顶部淡灰紫阴影） |
| 6 | `side_blush.png` | 两团腮红相距约 550 px，每团约 220 px 宽，太大太开 | ✅ 已生成 `side_blush(2).png`（近侧 `(1000,930)` 宽 `~200px`、远侧 `(1260,930)` 宽 `~70px`，中心距 `260px`） |
| 7 | `side_mouth_o.png` | 旧文件，183×208 px，比参考图的嘴大三倍 | ✅ 已生成 `side_mouth_o(2).png`（小巧 `48×63 px`，中心 `(1173,969)`） |
| 8 | `side_arm_near_lower.png` | 第 3 次还是整条袖子（带肩膀白毛），并且斜着甩向身后 | ⏭ 暂保留不重画（程序可从手肘处裁切 `side_arm_near_upper.png`） |
| 9 | `side_hair_bun_far.png` | 55% 在参考图外 | ⏭ 建议废弃不用（侧身时远侧发髻被头挡住） |

## 二、已经能用、但最好改进的（结构问题，让走路动作更自然）

这些部件位置是对的，程序目前靠裁切凑合着用。重画后关节处会更干净。

| # | 文件 | 问题 | 理想的样子 / 状态 |
|---|---|---|---|
| 10 | `side_leg_near_shin.png` | 从大腿根（y≈1620）就开始画，和大腿完全重叠 | ✅ 已生成 `side_leg_near_shin(2).png`（`y=1845..2168`，从膝盖往下到宽松长袜套） |
| 11 | `side_leg_far_shin.png` | 同上，从 y≈1620 开始，和大腿重叠 | ✅ 已生成 `side_leg_far_shin(2).png`（`y=1821..2148`，从膝盖往下到宽松长袜套） |
| 12 | `side_foot_far.png` | 和远侧小腿画了同一只袜子（重复） | ✅ 已生成 `side_foot_far(2).png`（裁掉上方大部分白袜，保留鞋身与脚踝衔接） |
| 13 | `side_leg_near_shin.png` | 画成短袜，参考图是宽松的长袜套，脚背会露出一点鞋带 | ✅ 已在 `side_leg_near_shin(2).png` 中合并修复为宽松长袜套（含蝴蝶结与星星） |
| 14 | `side_arm_far_lower.png` | 和 `side_arm_far_upper.png` 一样都是整条袖子，重复 | ✅ 已生成 `side_arm_far_lower(2).png`（`y=1292..1542`，仅前臂泡泡袖+袖口，`on_empty=0%`） |
| 15 | `side_arm_near_upper.png` | 一张图画了整条手臂（肩膀到袖口） | ⏭ 暂保留（因第 8 项未单拆，程序从手肘裁切即可） |
| 16 | `side_skirt_front.png` | 5% 在参考图外，而且带了一部分上衣 | ⏭ 废弃不用，统一使用 `side_skirt_side.png` |

## 三、可以加的新部件（可选，以后做侧身说话和表情用）

侧身现在只有闭嘴、开心、"啊"三种嘴，以及近侧睁眼、半闭、闭眼。正面已有的这些，侧身还没有：

- 嘴：`side_mouth_i`、`side_mouth_u`、`side_mouth_e`（说话口型），`side_mouth_pout`（嘟嘴）
- 眼：`side_eye_near_happy`、`side_eye_far_happy`（笑眯眯的弧线眼）
- 眉：`side_brow_near_worry` / `_angry` / `_up`，远侧同理

## 四、已经可以用的部件（33 个，不用动）

back_hair、bangs_front、hair_bun_near、hair_clip_star、ear_near、ear_far（已对齐）、face_base、
eye_near_sclera、eye_near_iris（已对齐）、eye_near_lashes、eye_near_closed、eye_near_half（已对齐）、
eye_far_iris、eye_far_lashes、brow_near、brow_far、mouth_closed / mouth_happy / mouth_a（已对齐）、
neck（已对齐）、torso、skirt_side（当前裙摆用）、skirt_back、
arm_near_upper、arm_far_upper、hand_near、hand_far、
leg_near_thigh、leg_far_thigh、leg_near_shin（最新版）、leg_far_shin、foot_near、foot_far

"已对齐"的几个在云端原图上位置是偏的（例如近侧眼睛、三种嘴整体往左偏了约 305 px），本地 `aligned_864/` 里已经挪正。Nano Banana 重画时如果顺便把这些也画到正确位置，就不需要再对齐了。

## 检查方法

把部件叠到 `side_full_ref.png` 上，半透明看是否重合；用 `tools/rig_proto/align_parts.py` 可以自动算出偏了多少：

```
python tools/rig_proto/align_parts.py --ref docs/live2d_rig/side_review/drive_latest/side_full_ref.png --out <输出目录> <部件.png ...>
```

## 五、2026-12-13 检查与更新记录（Nano Banana 3 + 程序精修）

### 1. 父目录与子目录审计结果
- `docs/live2d_rig/parts_out/`：共 **115 个文件**（7 个 `fx_*.png` 为 `160×160` 图标；部分 P1/P2 新件如 `flame_1/2/3`、`jetpack_back/strap`、`laptop_lid`、`hand_L/R_type` 为 `1752×2336`，`smoke_puff.png` 为 `1500×2000`；其余正面件为 `864×1152` 真透明 RGBA PNG）。
- `docs/live2d_rig/side_review/drive_latest/`：原有 **45 个文件**，经文件头 magic bytes 检查确认 **全部已是真 PNG RGBA `1752×2336`**（`side_skirt_side.png` 实测为 `\x89PNG\r\n\x1a\n`，之前的 WebP 已被新版覆盖，无需重转）。
- `docs/live2d_rig/side_review/aligned_864/`：共 **35 个文件**；此前缺的 10 项（`side_ahoge`、`side_arm_near_lower`、`side_blush`、`side_eye_far_closed`、`side_eye_far_half`、`side_eye_far_sclera`、`side_hair_bun_far`、`side_mouth_o`、`side_skirt_side`、`side_tail`）已通过本轮 `(2)` 文件补齐核心缺口。

### 2. 本轮新增/更新的 `(2)` 文件（均在 `drive_latest/`，保留原文件未覆盖）
共 **11 个 `1752×2336` 真透明 RGBA PNG**：
- **Nano Banana 3 重绘（8 个）**：`side_tail(2).png`、`side_ahoge(2).png`、`side_eye_far_half(2).png`、`side_eye_far_closed(2).png`、`side_mouth_o(2).png`、`side_leg_near_shin(2).png`、`side_leg_far_shin(2).png`、`side_arm_far_lower(2).png`
- **确定性精修（3 个）**：`side_eye_far_sclera(2).png`（4× 抗锯齿窄框眼白）、`side_blush(2).png`（按 TODO 精确双颊间距）、`side_foot_far(2).png`（去除上方重复白袜）

### 3. `align_parts.py` 对齐校验结果
| 文件 | dx | dy | on_empty |
|---|---:|---:|---:|
| `side_tail(2).png` | +0 | +0 | 1%（旧版 42%） |
| `side_ahoge(2).png` | +0 | +0 | 2%（旧版 74%） |
| `side_leg_near_shin(2).png` | +0 | +0 | 1% |
| `side_leg_far_shin(2).png` | +0 | +0 | 1% |
| `side_arm_far_lower(2).png` | +0 | +0 | 0% |
| `side_foot_far(2).png` | +0 | +0 | 1% |

### 4. 待补充项（可选，第 三 节）
- `side_eye_near_happy` / `side_eye_far_happy`：本轮尝试生成时首稿画成了睁眼上睫毛（未通过验收，已删除），重试遇 `HTTP 503 UNAVAILABLE` 容量不足，暂留待后续补充。
- 其余可选扩展口型（`side_mouth_i/u/e/pout`）与情绪眉（`side_brow_*_worry/angry/up`）待后续按需生成。
