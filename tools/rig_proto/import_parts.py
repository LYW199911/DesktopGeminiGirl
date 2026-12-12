"""
Build the v2 哈Gemi rig pack from newly generated parts plus the v1 pack.

New parts (864x1152 full-canvas RGBA, see docs/live2d_rig/parts_spec.md) are cropped to their
alpha box, fully transparent pixels get their colour zeroed (smaller files), and joints between
chained parts (shoulder / elbow / wrist, tail segments, hips, waist) are placed at the centroid of
the overlap between neighbouring parts. Parts that are missing or rejected are taken from the v1
pack, so the result always renders.

    python tools/rig_proto/import_parts.py                       # docs/live2d_rig/parts_out -> assets/live2d_rig/hagemi_v2
    python tools/rig_proto/import_parts.py --src <dir> --out <dir>

Writes <out>/rig.json (same layout as v1: parts with bounds / pivot / zIndex, plus "parent").
"""
import argparse
import json
import os
import shutil

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC_DEFAULT = os.path.join(ROOT, "docs", "live2d_rig", "parts_out")
V1 = os.path.join(ROOT, "assets", "live2d_rig", "hagemi")
OUT_DEFAULT = os.path.join(ROOT, "assets", "live2d_rig", "hagemi_v2")

# Draw order (back to front). "new" = from the generated set, "v1" = reused from the v1 pack,
# "bun" = the hair buns cut out of the v1 bangs (no generated bun part yet: hair_bun_L / _R).
# A "new" part whose file is missing falls back to v1 when v1 has a part of that name.
LAYERS = [
    ("tail_1", "new"), ("tail_2", "new"), ("tail_3", "new"),
    ("back_hair_center", "new"), ("back_hair_R", "new"), ("back_hair_L", "new"),
    ("skirt_back", "new"), ("leg_R", "new"), ("leg_L", "new"), ("charm_thigh", "new"),
    ("arm_R_upper", "new"), ("arm_R_lower", "new"), ("hand_R_open", "new"),
    ("arm_L_upper", "new"), ("arm_L_lower", "new"), ("hand_L_open", "new"),
    ("neck", "new"), ("torso", "new"), ("skirt_front", "new"),
    ("charm_skirt_R", "new"), ("charm_skirt_L", "new"),
    ("head_fin_R", "v1"), ("head_fin_L", "v1"),
    ("hair_bun_R", "new"), ("hair_bun_L", "new"),
    ("face_base", "new"),
    ("eye_R_sclera", "new"), ("eye_L_sclera", "new"), ("eye_R_iris", "new"), ("eye_L_iris", "new"),
    ("iris_R_small", "new"), ("iris_L_small", "new"),
    ("eye_R_lashes_upper", "new"), ("eye_L_lashes_upper", "new"),
    ("eye_R_closed", "new"), ("eye_L_closed", "new"),
    ("eye_R_half", "new"), ("eye_L_half", "new"),
    ("eye_R_happy", "new"), ("eye_L_happy", "new"),
    ("eye_R_shock", "new"), ("eye_L_shock", "new"),
    ("mouth_closed", "new"),
    ("mouth_a", "new"), ("mouth_i", "new"), ("mouth_u", "new"), ("mouth_e", "new"), ("mouth_o", "new"),
    ("mouth_smile_open", "new"), ("mouth_shock", "new"), ("mouth_pout", "new"),
    ("brow_R_up", "new"), ("brow_L_up", "new"), ("brow_R_worry", "new"), ("brow_L_worry", "new"),
    ("brow_R_angry", "new"), ("brow_L_angry", "new"),
    ("blush", "new"), ("sweat", "new"),
    ("hair_side_R", "new"), ("hair_side_L", "new"), ("bangs_front", "new"),
    ("ahoge", "new"), ("hair_clip_star", "new"),
]
# Parts the renderer shows only for an expression / state (not part of the resting draw)
OVERLAYS = {
    "iris_R_small", "iris_L_small",
    "eye_R_half", "eye_L_half", "eye_R_happy", "eye_L_happy", "eye_R_shock", "eye_L_shock",
    "mouth_a", "mouth_i", "mouth_u", "mouth_e", "mouth_o", "mouth_smile_open", "mouth_shock", "mouth_pout",
    "brow_R_up", "brow_L_up", "brow_R_worry", "brow_L_worry", "brow_R_angry", "brow_L_angry",
    "blush", "sweat",
}
HAIR_COVER = ("bangs_front", "hair_side_L", "hair_side_R", "hair_clip_star", "ahoge",
              "back_hair_center", "back_hair_L", "back_hair_R")

# Chains: child -> (parent, how the pivot is found)
#   ("overlap", other)  centroid of the alpha overlap between this part and `other`
#   ("top",)            centre of the top 6% of the part
#   ("v1", id)          the v1 pivot of that part
JOINTS = {
    "arm_R_upper": ("body", ("v1", "arm_R")),
    "arm_R_lower": ("arm_R_upper", ("overlap", "arm_R_upper")),
    "hand_R_open": ("arm_R_lower", ("overlap", "arm_R_lower")),
    "arm_L_upper": ("body", ("v1", "arm_L")),
    "arm_L_lower": ("arm_L_upper", ("overlap", "arm_L_upper")),
    "hand_L_open": ("arm_L_lower", ("overlap", "arm_L_lower")),
    "tail_1": ("body", ("v1", "whale_tail")),
    "tail_2": ("tail_1", ("overlap", "tail_1")),
    "tail_3": ("tail_2", ("overlap", "tail_2")),
    "leg_L": ("body", ("top",)),
    "leg_R": ("body", ("top",)),
    "skirt_front": ("body", ("waist",)),
    "skirt_back": ("body", ("waist",)),
    "back_hair_center": ("head", ("v1", "back_hair")),
    "back_hair_L": ("head", ("top",)),
    "back_hair_R": ("head", ("top",)),
    "torso": ("body", ("v1", "body_inner")),
    "neck": ("body", ("top",)),
    "blush": ("head", ("v1", "face_base")),
    "charm_thigh": ("body", ("top",)),
    "charm_skirt_L": ("body", ("top",)),
    "charm_skirt_R": ("body", ("top",)),
    "hair_side_L": ("head", ("top",)),
    "hair_side_R": ("head", ("top",)),
    "bangs_front": ("head", ("v1", "hair_bangs")),
    "ahoge": ("head", ("bottom",)),
}


def load_new(src, pid):
    path = os.path.join(src, pid + ".png")
    if not os.path.exists(path):
        return None
    a = np.asarray(Image.open(path).convert("RGBA")).copy()
    # The generated files carry faint alpha noise (1-8) all over the transparent area and keep
    # colour under it: zero both so the crop box is tight and the files stay small.
    a[a[..., 3] <= 8] = 0
    return a


def v1_full(v1parts, pid):
    p = v1parts[pid]
    im = Image.new("RGBA", (864, 1152), (0, 0, 0, 0))
    im.alpha_composite(Image.open(os.path.join(V1, "parts", pid + ".png")).convert("RGBA"),
                       (p["bounds"]["x"], p["bounds"]["y"]))
    return np.asarray(im).copy()


def bun_from_v1(src, v1parts, pid):
    """Cut one hair bun out of the v1 bangs: what the generated hair parts leave uncovered on
    that side. It reaches 4 px under the new hair so the seam stays hidden."""
    from PIL import ImageFilter
    cover = np.zeros((1152, 864), bool)
    for h in HAIR_COVER:
        a = load_new(src, h)
        if a is not None:
            cover |= a[..., 3] > 128
    if not cover.any():
        return None
    inner = np.asarray(Image.fromarray((cover * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(9))) > 0
    a = v1_full(v1parts, "hair_bangs")
    keep = ~inner
    xs = np.arange(864)[None, :]
    keep &= (xs >= 432) if pid.endswith("_L") else (xs < 432)  # _L = character's left = screen right
    a[~keep] = 0
    if (a[..., 3] > 128).sum() < 500:
        return None
    return a


def bbox(alpha, thr=0):
    ys, xs = np.nonzero(alpha > thr)
    if len(xs) == 0:
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC_DEFAULT)
    ap.add_argument("--out", default=OUT_DEFAULT)
    args = ap.parse_args()

    v1 = json.load(open(os.path.join(V1, "rig.json"), encoding="utf-8"))
    v1parts = {p["id"]: p for p in v1["parts"]}
    W, H = v1["canvasWidth"], v1["canvasHeight"]

    out_parts = os.path.join(args.out, "parts")
    if os.path.isdir(out_parts):
        shutil.rmtree(out_parts)
    os.makedirs(out_parts)

    full = {}      # pid -> full-canvas alpha (for joint search)
    entries = []
    for z, (pid, origin) in enumerate(LAYERS):
        a = None
        if origin == "new":
            a = load_new(args.src, pid)
            if a is None and pid.startswith("hair_bun"):
                a = bun_from_v1(args.src, v1parts, pid)
                origin = "bun"
            if a is None:
                if pid in v1parts:
                    print("  missing new part, using v1:", pid)
                    origin = "v1"
                else:
                    print("  missing new part, skipped:", pid)
                    continue
        elif origin == "bun":
            a = bun_from_v1(args.src, v1parts, pid)
            if a is None:
                continue
        if a is not None:
            bb = bbox(a[..., 3])
            x0, y0, x1, y1 = max(0, bb[0] - 2), max(0, bb[1] - 2), min(W, bb[2] + 2), min(H, bb[3] + 2)
            Image.fromarray(a[y0:y1, x0:x1], "RGBA").save(os.path.join(out_parts, pid + ".png"), optimize=True)
            full[pid] = a[..., 3]
            bounds = {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}
        else:
            p = v1parts[pid]
            shutil.copy2(os.path.join(V1, "parts", pid + ".png"), os.path.join(out_parts, pid + ".png"))
            bounds = dict(p["bounds"])
        entries.append({"id": pid, "zIndex": z, "bounds": bounds, "origin": origin,
                        "pivot": list(v1parts[pid]["pivot"]) if pid in v1parts else None,
                        "overlay": pid in OVERLAYS})

    by_id = {e["id"]: e for e in entries}
    waist_y = None
    if "torso" in full:
        tb = bbox(full["torso"])
        waist_y = tb[3] - 30  # skirts hang from just above the torso's lower edge
    for e in entries:
        pid = e["id"]
        if pid not in JOINTS:
            e["parent"] = "head" if pid in ("head_fin_L", "head_fin_R", "hair_bangs", "face_base") or \
                pid.startswith(("eye_", "iris_", "mouth_", "brow_", "hair_bun", "hair_clip", "sweat")) else "body"
            continue
        parent, rule = JOINTS[pid]
        e["parent"] = parent
        b = e["bounds"]
        if rule[0] == "v1":
            e["pivot"] = list(v1parts[rule[1]]["pivot"])
        elif rule[0] == "bottom":
            e["pivot"] = [b["x"] + b["w"] / 2.0, b["y"] + b["h"] * 0.94]
        elif rule[0] == "top":
            e["pivot"] = [b["x"] + b["w"] / 2.0, b["y"] + b["h"] * 0.06]
        elif rule[0] == "waist":
            e["pivot"] = [b["x"] + b["w"] / 2.0, float(waist_y if waist_y is not None else b["y"])]
        elif rule[0] == "overlap":
            other = rule[1]
            if pid in full and other in full:
                ov = (full[pid] > 128) & (full[other] > 128)
                ys, xs = np.nonzero(ov)
                if len(xs):
                    e["pivot"] = [float(xs.mean()), float(ys.mean())]
            if e.get("pivot") is None:
                e["pivot"] = [b["x"] + b["w"] / 2.0, b["y"] + b["h"] / 2.0]
        e["pivot"] = [round(v, 1) for v in e["pivot"]]
    for e in entries:
        if e.get("pivot") is None:
            b = e["bounds"]
            e["pivot"] = [b["x"] + b["w"] / 2.0, b["y"] + b["h"] / 2.0]

    rig = {k: v for k, v in v1.items() if k != "parts"}
    rig.update({"schema": "hagemi-rig-2", "modelName": "hagemi-rig-v2", "parts": entries})
    with open(os.path.join(args.out, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, ensure_ascii=False, indent=1)
    shutil.copy2(os.path.join(V1, "LICENSE.md"), os.path.join(args.out, "LICENSE.md"))
    # Effect icons (160x160) used by the rig's actions
    fx_out = os.path.join(args.out, "fx")
    if os.path.isdir(fx_out):
        shutil.rmtree(fx_out)
    os.makedirs(fx_out)
    for fn in sorted(os.listdir(args.src)):
        if fn.startswith("fx_") and fn.endswith(".png"):
            a = np.asarray(Image.open(os.path.join(args.src, fn)).convert("RGBA")).copy()
            a[a[..., 3] <= 8] = 0
            Image.fromarray(a, "RGBA").save(os.path.join(fx_out, fn), optimize=True)
    for e in entries:
        print(f"  {e['zIndex']:2d} {e['id']:22s} {e['origin']:3s} parent={e['parent']:12s} pivot={e['pivot']}")
    size = sum(os.path.getsize(os.path.join(out_parts, f)) for f in os.listdir(out_parts))
    print("pack: %d parts, %.2f MB -> %s" % (len(entries), size / 2**20, args.out))


if __name__ == "__main__":
    main()
