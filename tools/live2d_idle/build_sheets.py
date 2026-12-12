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

from PIL import Image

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

    files = sorted(glob.glob(os.path.join(args.frames, "f*.png")))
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


if __name__ == "__main__":
    main()
