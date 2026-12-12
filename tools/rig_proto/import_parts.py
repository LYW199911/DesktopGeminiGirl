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

# Draw order (back to front). "new" = from the generated set, "v1" = reused from the v1 pack.
# Parts flagged in QA (neck shape, face residue, charms with background, clip with hair bun,
# flat-style eyes / mouths / brows, missing bangs) stay on v1 until a fixed file arrives;
# list a part under ACCEPT_NEW to switch it over.
LAYERS = [
    ("tail_1", "new"), ("tail_2", "new"), ("tail_3", "new"),
    ("back_hair_center", "new"), ("back_hair_R", "new"), ("back_hair_L", "new"),
    ("skirt_back", "new"), ("leg_R", "new"), ("leg_L", "new"),
    ("arm_R_upper", "new"), ("arm_R_lower", "new"), ("hand_R_open", "new"),
    ("arm_L_upper", "new"), ("arm_L_lower", "new"), ("hand_L_open", "new"),
    ("neck", "new"), ("torso", "new"), ("skirt_front", "new"),
    ("head_fin_R", "v1"), ("head_fin_L", "v1"),
    ("face_base", "v1"),
    ("eye_R_sclera", "v1"), ("eye_L_sclera", "v1"), ("eye_R_iris", "v1"), ("eye_L_iris", "v1"),
    ("eye_R_highlight_main", "v1"), ("eye_L_highlight_main", "v1"),
    ("eye_R_lashes_upper", "v1"), ("eye_L_lashes_upper", "v1"),
    ("eye_R_closed", "v1"), ("eye_L_closed", "v1"),
    ("mouth_cavity", "v1"), ("mouth_tongue", "v1"), ("mouth_closed", "v1"),
    ("brow_R", "v1"), ("brow_L", "v1"),
    ("blush", "new"),
    ("hair_bangs", "v1"),
]
# Overlay-only parts (not in the default draw, toggled by the renderer)
OVERLAYS = {"blush"}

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
        if origin == "new":
            a = load_new(args.src, pid)
            if a is None:
                print("  missing new part, skipped:", pid)
                continue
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
                pid.startswith(("eye_", "mouth_", "brow_")) else "body"
            continue
        parent, rule = JOINTS[pid]
        e["parent"] = parent
        b = e["bounds"]
        if rule[0] == "v1":
            e["pivot"] = list(v1parts[rule[1]]["pivot"])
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
    for e in entries:
        print(f"  {e['zIndex']:2d} {e['id']:22s} {e['origin']:3s} parent={e['parent']:12s} pivot={e['pivot']}")
    size = sum(os.path.getsize(os.path.join(out_parts, f)) for f in os.listdir(out_parts))
    print("pack: %d parts, %.2f MB -> %s" % (len(entries), size / 2**20, args.out))


if __name__ == "__main__":
    main()
