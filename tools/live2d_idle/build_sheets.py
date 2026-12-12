"""把 record_idle.mjs 录制的 24fps 透明 PNG 帧打包成桌宠用的 WebP 精灵图集（12fps + 24fps 双档）。

和现有动作包对齐的约定：
  * 逻辑画布仍是 640x360，角色水平居中于 x=320、脚底落在 y=323（与原版待机/走路一致，切换动作不跳位）；
  * 只存角色所在的裁剪区域（CropX/CropY/CropW/CropH，逻辑像素），省掉原版图集里大片透明边；
  * 以 RenderScale 倍逻辑分辨率存像素（默认 1.5x，150% 缩放屏也清晰）；
    低内存模式下 dynamic_pet_widget 会按实际显示尺寸缩小解码，内存反而比原版小。

用法：
  python tools/live2d_idle/build_sheets.py --frames <帧目录> --out assets/dynamic_actions
"""
import argparse
import glob
import json
import math
import os

from PIL import Image, ImageChops, ImageFilter

LOGICAL_W, LOGICAL_H = 640, 360
CENTER_X, FEET_Y = 320.0, 323.0          # 原版待机角色的中心线与脚底（逻辑像素）
CHAR_HEIGHT = 301.0                      # 原版待机角色高度（呆毛到鞋底，逻辑像素）
CROP = (196, 10, 248, 324)               # 逻辑裁剪区 x, y, w, h（覆盖头发/尾巴摆动范围并留边）
BASENAME = "待机呼吸休闲_live2d"


def alpha_bbox(img):
    return img.getchannel("A").getbbox()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--render-scale", type=float, default=1.5)
    ap.add_argument("--rig-center-x", type=float, default=432.0, help="rig.json 中角色中心线 (headPivot x)")
    ap.add_argument("--columns", type=int, default=8)
    ap.add_argument("--quality", type=int, default=76)
    ap.add_argument("--alpha-quality", type=int, default=80)
    ap.add_argument("--source-fps", type=int, default=24)
    args = ap.parse_args()

    base_dir = os.path.join(args.frames, "base")
    if not os.path.isdir(base_dir):
        base_dir = args.frames  # 兼容旧版录制输出（无眼神方向）
    files = sorted(glob.glob(os.path.join(base_dir, "f*.png")))
    if not files:
        raise SystemExit("no frames found")

    # 以第 0 帧（睁眼静止姿态）的头顶到鞋底高度确定缩放；脚底取所有帧最低点（脚不动）
    b0 = alpha_bbox(Image.open(files[0]))
    feet_r = max(alpha_bbox(Image.open(f))[3] for f in files[:: max(1, len(files) // 24)])
    char_h_r = feet_r - b0[1]
    s = CHAR_HEIGHT / char_h_r                       # 逻辑像素 / 渲染像素
    rs = args.render_scale
    k = s * rs                                       # 物理像素 / 渲染像素
    cx, cy, cw, ch = CROP
    cell_w, cell_h = int(round(cw * rs)), int(round(ch * rs))

    # 渲染坐标 (rig_center_x, feet_r) -> 逻辑 (CENTER_X, FEET_Y) -> 裁剪格子内的物理坐标
    anchor_px = ((CENTER_X - cx) * rs, (FEET_Y - cy) * rs)
    x0 = args.rig_center_x - anchor_px[0] / k
    y0 = feet_r - anchor_px[1] / k
    box = (x0, y0, x0 + cell_w / k, y0 + cell_h / k)
    print(f"[sheet] scale={s:.4f} logical/render, cell={cell_w}x{cell_h}, src box={tuple(round(v, 1) for v in box)}")

    cells = []
    for f in files:
        im = Image.open(f).convert("RGBA")
        bw, bh = im.size
        if box[0] < 0 or box[1] < 0 or box[2] > bw or box[3] > bh:
            raise SystemExit(f"crop box {box} exceeds render size {im.size}; lower --zoom when recording")
        # 预乘 alpha 空间重采样，避免半透明边缘出现黑边/白边
        cell = im.convert("RGBa").resize((cell_w, cell_h), Image.Resampling.LANCZOS, box=box).convert("RGBA")
        bb = alpha_bbox(cell)
        if bb and (bb[0] == 0 or bb[1] == 0 or bb[2] == cell_w or bb[3] == cell_h):
            print(f"[warn] {os.path.basename(f)} touches crop edge: {bb}")
        cells.append(cell)

    os.makedirs(args.out, exist_ok=True)
    packs = [("", 2, 12), ("_24fps", 1, args.source_fps)]
    for suffix, stride, fps in packs:
        seq = cells[::stride]
        cols = args.columns
        rows = math.ceil(len(seq) / cols)
        sheet = Image.new("RGBA", (cols * cell_w, rows * cell_h), (0, 0, 0, 0))
        for i, c in enumerate(seq):
            sheet.paste(c, ((i % cols) * cell_w, (i // cols) * cell_h))
        name = f"{BASENAME}{suffix}"
        wp = os.path.join(args.out, f"{name}.webp")
        sheet.save(wp, "WEBP", quality=args.quality, alpha_quality=args.alpha_quality, method=6)
        meta = {
            "Source": "langcore-live2d-studio hagemi rig (deterministic offline render)",
            "FrameWidth": cell_w,
            "FrameHeight": cell_h,
            "Columns": cols,
            "Rows": rows,
            "FrameCount": len(seq),
            "SampleFps": fps,
            "SourceDurationSeconds": round(len(seq) / fps, 3),
            "LogicalFrameWidth": LOGICAL_W,
            "LogicalFrameHeight": LOGICAL_H,
            "CropX": cx,
            "CropY": cy,
            "CropW": cw,
            "CropH": ch,
            "RenderScale": rs,
            "CanvasWidth": sheet.width,
            "CanvasHeight": sheet.height,
            "Alpha": "RGBA",
            "ImageFormat": "webp",
            "Lossless": False,
            "EncodingQuality": args.quality,
            "AlphaQuality": args.alpha_quality,
            "EncodedBytes": os.path.getsize(wp),
            "HasAudio": False,
        }
        with open(os.path.join(args.out, f"{name}.json"), "w", encoding="utf-8") as fp:
            json.dump(meta, fp, ensure_ascii=False, indent=2)
        print(f"[sheet] {name}.webp {sheet.width}x{sheet.height} {len(seq)}f@{fps}fps "
              f"{os.path.getsize(wp) / 1e6:.2f} MB (decoded {sheet.width * sheet.height * 4 / 1e6:.0f} MB)")

    gaze_meta_path = os.path.join(args.frames, "gaze_meta.json")
    if os.path.exists(gaze_meta_path):
        build_gaze_sheet(args, gaze_meta_path, cells, box, k, s, rs, feet_r)


def build_gaze_sheet(args, gaze_meta_path, cells, box, k, s, rs, feet_r):
    """鼠标眼神跟随：各视线方向的眼部小图（只保留与正视不同的像素，边缘羽化），按 12fps 与底图逐帧对应。"""
    with open(gaze_meta_path, "r", encoding="utf-8") as fp:
        gm = json.load(fp)
    crx, cry, crw, crh = gm["crop"]
    gx_list, gy_list, stride = gm["gazeX"], gm["gazeY"], int(gm.get("stride", 2))
    margin_r = 8  # 渲染像素：留给 Lanczos 采样核，保证裁剪图与整帧重采样结果一致
    ex0 = math.ceil((crx + margin_r - box[0]) * k)
    ey0 = math.ceil((cry + margin_r - box[1]) * k)
    ex1 = math.floor((crx + crw - margin_r - box[0]) * k)
    ey1 = math.floor((cry + crh - margin_r - box[1]) * k)
    ew, eh = ex1 - ex0, ey1 - ey0
    src_box = lambda: (box[0] + ex0 / k - crx, box[1] + ey0 / k - cry,
                       box[0] + ex1 / k - crx, box[1] + ey1 / k - cry)
    base_seq = cells[::stride]
    n = len(base_seq)

    dirs = []  # [(ix, iy, [eye crops per frame])]
    for iy in range(len(gy_list)):
        for ix in range(len(gx_list)):
            fdir = os.path.join(args.frames, f"gaze_{ix}_{iy}")
            fl = sorted(glob.glob(os.path.join(fdir, "f*.png")))[:n]
            if len(fl) != n:
                raise SystemExit(f"{fdir}: expected {n} frames, got {len(fl)}")
            crops = [Image.open(f).convert("RGBa").resize((ew, eh), Image.Resampling.LANCZOS, box=src_box()).convert("RGBA")
                     for f in fl]
            dirs.append((ix, iy, crops))

    # 正视方向应与底图逐像素一致（只差浮点误差），否则说明对齐出错
    cix, ciy = gx_list.index(0), gy_list.index(0)
    center = next(c for ix, iy, c in dirs if ix == cix and iy == ciy)
    base_regions = [b.crop((ex0, ey0, ex1, ey1)) for b in base_seq]
    worst = max(ImageChops.difference(a, b).getextrema()[0][1] for a, b in zip(center, base_regions))
    print(f"[gaze] center-vs-base max channel diff = {worst}")
    if worst > 24:
        raise SystemExit("gaze crops do not align with base frames")

    # 掩膜：所有方向/帧里与正视不同的像素（眼睛），膨胀 + 羽化
    mask = Image.new("L", (ew, eh), 0)
    for ix, iy, crops in dirs:
        for a, b in zip(crops, base_regions):
            d = ImageChops.difference(a, b).convert("RGB").split()
            m = ImageChops.lighter(ImageChops.lighter(d[0], d[1]), d[2]).point(lambda v: 255 if v > 10 else 0)
            mask = ImageChops.lighter(mask, m)
    mask = mask.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(2.5))
    mb = mask.getbbox()
    if not mb:
        raise SystemExit("gaze directions produced no visible difference")
    pad = 2
    mb = (max(0, mb[0] - pad), max(0, mb[1] - pad), min(ew, mb[2] + pad), min(eh, mb[3] + pad))
    # 宽高取偶数：低内存模式按 1/2 解码时格子仍是整数像素
    if (mb[2] - mb[0]) % 2:
        mb = (mb[0], mb[1], mb[2] + 1, mb[3]) if mb[2] < ew else (mb[0] - 1, mb[1], mb[2], mb[3])
    if (mb[3] - mb[1]) % 2:
        mb = (mb[0], mb[1], mb[2], mb[3] + 1) if mb[3] < eh else (mb[0], mb[1] - 1, mb[2], mb[3])
    mask = mask.crop(mb)
    cw2, ch2 = mask.size

    # 屏幕方向：比较两端方向的虹膜/睫毛暗像素重心，确定 +X/+Y 在画面上朝哪边
    def dark_centroid(im):
        g = im.convert("L"); a = im.getchannel("A")
        gp, ap = g.load(), a.load(); n_ = sx = sy = 0
        for yy in range(g.height):
            for xx in range(g.width):
                if gp[xx, yy] < 90 and ap[xx, yy] > 200:
                    n_ += 1; sx += xx; sy += yy
        return (sx / n_, sy / n_) if n_ else (0.0, 0.0)
    pick = lambda ix, iy: next(c for jx, jy, c in dirs if jx == ix and jy == iy)[0]
    sign_x = 1 if dark_centroid(pick(len(gx_list) - 1, ciy))[0] > dark_centroid(pick(0, ciy))[0] else -1
    # +ParamEyeBallY 向上看时，暗像素重心 y 更小
    sign_y_up = 1 if dark_centroid(pick(cix, len(gy_list) - 1))[1] < dark_centroid(pick(cix, 0))[1] else -1
    print(f"[gaze] +X looks screen-{'right' if sign_x > 0 else 'left'}, +Y looks {'up' if sign_y_up > 0 else 'down'}")

    cols = n
    rows = len(dirs)
    sheet = Image.new("RGBA", (cols * cw2, rows * ch2), (0, 0, 0, 0))
    for r, (ix, iy, crops) in enumerate(dirs):
        for j, c in enumerate(crops):
            c = c.crop(mb)
            a = ImageChops.multiply(c.getchannel("A"), mask)
            c.putalpha(a)
            sheet.paste(c, (j * cw2, r * ch2))
    name = f"{BASENAME}_gaze"
    wp = os.path.join(args.out, f"{name}.webp")
    sheet.save(wp, "WEBP", quality=args.quality, alpha_quality=args.alpha_quality, method=6)
    eye_cx_r, eye_cy_r = 432.0, 430.0  # rig.json 双眼中点
    meta = {
        "Source": "langcore-live2d-studio hagemi rig (gaze overlays)",
        "FrameWidth": cw2,
        "FrameHeight": ch2,
        "Columns": cols,
        "Rows": rows,
        "FrameCount": n,
        "SampleFps": 12,
        "RenderScale": rs,
        "LogicalX": round(CROP[0] + (ex0 + mb[0]) / rs, 3),
        "LogicalY": round(CROP[1] + (ey0 + mb[1]) / rs, 3),
        "LogicalW": round(cw2 / rs, 3),
        "LogicalH": round(ch2 / rs, 3),
        "EyeCenterLogical": [round(CENTER_X + (eye_cx_r - args.rig_center_x) * s, 2),
                             round(FEET_Y - (feet_r - eye_cy_r) * s, 2)],
        "GazeX": gx_list,
        "GazeY": gy_list,
        "ScreenSignX": sign_x,      # +1: +GazeX 看向画面右侧
        "ScreenSignYUp": sign_y_up, # +1: +GazeY 向上看
        "RowOrder": "row = iy * len(GazeX) + ix",
        "EncodedBytes": os.path.getsize(wp),
    }
    with open(os.path.join(args.out, f"{name}.json"), "w", encoding="utf-8") as fp:
        json.dump(meta, fp, ensure_ascii=False, indent=2)
    print(f"[gaze] {name}.webp {sheet.width}x{sheet.height} {rows} dirs x {n}f "
          f"{os.path.getsize(wp) / 1e6:.2f} MB (decoded {sheet.width * sheet.height * 4 / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
