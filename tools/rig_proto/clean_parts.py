"""
Clean split artefacts in the 哈Gemi part textures so the eyes can move freely.

1. face_base.png: the layer split left a pink (left) / yellow (right) lower-eyelid tint
   just under each eye white. It shows once the eye moves or blinks. Pixels in a band
   around the lower half of each eye white that differ from the surrounding skin are
   replaced by a skin estimate (normalised Gaussian blur that ignores the band).
2. eye_*_lashes_upper.png: the iris' upper rim and some iris detail were baked into the
   lashes. They stay put when the iris moves (a dark half-ring). Inside the resting iris
   outline, everything below the lash band is removed.
3. The same rim in the lashes of the v2 pack (hagemi_v2), whose drawing is the one of the first
   pack: they are cut along the lower edge of its cleaned lashes.

    python tools/rig_proto/clean_parts.py              # cleans assets/live2d_rig/hagemi
    python tools/rig_proto/clean_parts.py --v2         # only the lashes of hagemi_v2 (after import_parts.py)
    python tools/rig_proto/clean_parts.py --preview out_dir

Originals are kept in tools/rig_proto/orig_parts/<name>.orig.png (outside assets/, so they
are not bundled into the exe); the script always starts from them.
"""
import argparse
import json
import os
import shutil

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACK = os.path.join(ROOT, "assets", "live2d_rig", "hagemi")
ORIG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "orig_parts")
LASH_BAND_MAX = 13  # px: thickest part of the upper lash line at canvas resolution


def blur(a, r):
    """Separable Gaussian blur of a float array (sigma = r)."""
    k = np.arange(-int(3 * r), int(3 * r) + 1, dtype=np.float32)
    k = np.exp(-0.5 * (k / r) ** 2)
    k /= k.sum()
    a = a.astype(np.float32)
    a = np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 0, a)
    return np.apply_along_axis(lambda v: np.convolve(v, k, mode="same"), 1, a)


def load_orig(pack, name):
    path = os.path.join(pack, "parts", name + ".png")
    orig = os.path.join(ORIG_DIR, name + ".orig.png")
    os.makedirs(ORIG_DIR, exist_ok=True)
    if not os.path.exists(orig):
        shutil.copy2(path, orig)
    return path, np.asarray(Image.open(orig).convert("RGBA")).astype(np.float32)


def placed_alpha(pack, parts, pid, target_bounds, shape):
    """Alpha of part `pid` placed in the pixel grid of a part with `target_bounds`."""
    b = parts[pid]["bounds"]
    orig = os.path.join(ORIG_DIR, pid + ".orig.png")
    a = np.asarray(Image.open(orig if os.path.exists(orig) else os.path.join(pack, "parts", pid + ".png"))
                   .convert("RGBA"))[..., 3]
    out = np.zeros(shape, np.uint8)
    x0, y0 = b["x"] - target_bounds["x"], b["y"] - target_bounds["y"]
    ys, xs = max(0, y0), max(0, x0)
    ye, xe = min(shape[0], y0 + a.shape[0]), min(shape[1], x0 + a.shape[1])
    if ye > ys and xe > xs:
        out[ys:ye, xs:xe] = a[ys - y0:ye - y0, xs - x0:xe - x0]
    return out


def clean_face(pack, parts):
    fpath, face = load_orig(pack, "face_base")
    fb = parts["face_base"]["bounds"]
    h, w = face.shape[:2]
    band = np.zeros((h, w), np.float32)
    for side in ("L", "R"):
        sid = "eye_%s_sclera" % side
        sc = placed_alpha(pack, parts, sid, fb, (h, w))
        grown = np.asarray(Image.fromarray(((sc > 20) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(13)))
        sb = parts[sid]["bounds"]
        x0, y0 = sb["x"] - fb["x"], sb["y"] - fb["y"]
        lower = np.zeros((h, w), bool)
        lower[y0 + sb["h"] // 2:, max(0, x0 - 4):x0 + sb["w"] + 4] = True
        band = np.maximum(band, ((grown > 0) & lower).astype(np.float32))

    rgb = face[..., :3]
    keep = (1.0 - band) * (face[..., 3] > 250)
    skin = np.stack([blur(rgb[..., c] * keep, 7) for c in range(3)], -1)
    skin /= np.maximum(blur(keep, 7)[..., None], 1e-3)
    dev = np.abs(rgb - skin).max(-1)
    repl = band * np.clip((dev - 6.0) / 10.0, 0, 1)
    repl = np.maximum(repl, blur(repl, 1.2)) * band
    out = rgb * (1 - repl[..., None]) + skin * repl[..., None]
    res = np.concatenate([out, face[..., 3:4]], -1).clip(0, 255).astype(np.uint8)
    Image.fromarray(res, "RGBA").save(fpath, optimize=True)
    print("face_base: cleaned %d px" % int((repl > 0.5).sum()))


def clean_lashes(pack, parts):
    for side in ("L", "R"):
        lid = "eye_%s_lashes_upper" % side
        path, lash = load_orig(pack, lid)
        lb = parts[lid]["bounds"]
        h, w = lash.shape[:2]
        iris = placed_alpha(pack, parts, "eye_%s_iris" % side, lb, (h, w)) > 8
        iris = np.asarray(Image.fromarray((iris * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9))) > 0
        alpha = lash[..., 3]
        kill = np.zeros((h, w), bool)
        for x in range(w):
            col = alpha[:, x] > 24
            if not col.any() or not iris[:, x].any():
                continue
            top = int(np.argmax(col))
            # end of the first opaque run (the lash band), capped at LASH_BAND_MAX
            end = top
            # (gaps of up to 2 px inside the band still count as band)
            while end < h and end - top < LASH_BAND_MAX and col[end:end + 3].any():
                end += 1
            kill[end:, x] = iris[end:, x]
        # soft 1px edge on the cut
        k = np.asarray(Image.fromarray((kill * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))) / 255.0
        k = np.maximum(k, kill)
        out = lash.copy()
        out[..., 3] = alpha * (1 - k)
        Image.fromarray(out.clip(0, 255).astype(np.uint8), "RGBA").save(path, optimize=True)
        print("%s: removed %d px of iris residue" % (lid, int((kill & (alpha > 24)).sum())))


def attached(on):
    """The largest connected piece of a mask, without the crumbs around it."""
    left, best = on.copy(), np.zeros_like(on)
    while left.any():
        piece = np.zeros_like(on)
        piece[tuple(np.argwhere(left)[0])] = True
        while True:
            grown = np.asarray(Image.fromarray(piece).convert("L").filter(ImageFilter.MaxFilter(3))) > 0
            grown &= left
            if (grown == piece).all():
                break
            piece = grown
        left &= ~piece
        if piece.sum() > best.sum():
            best = piece
    return best


def clean_lashes_v2(pack, clean_pack=PACK):
    """Cut the iris rim off the v2 lashes, along the lower edge of the clean ones of the first pack."""
    rig = json.load(open(os.path.join(pack, "rig.json"), encoding="utf-8"))
    parts = {p["id"]: p for p in rig["parts"]}
    for side in ("L", "R"):
        lid = "eye_%s_lashes_upper" % side
        path = os.path.join(pack, "parts", lid + ".png")
        orig = os.path.join(ORIG_DIR, "v2_" + lid + ".orig.png")
        os.makedirs(ORIG_DIR, exist_ok=True)
        if not os.path.exists(orig):
            shutil.copy2(path, orig)
        lash = np.asarray(Image.open(orig).convert("RGBA")).astype(np.float32)
        h, w = lash.shape[:2]
        on = lash[..., 3] > 100
        ref = np.asarray(Image.open(os.path.join(clean_pack, "parts", lid + ".png")).convert("RGBA"))[..., 3] > 100
        # where the clean drawing lies on this one: the shift with the largest overlap
        big = np.pad(ref, 60)
        _, dx, dy = max((int((on & big[60 + b:60 + b + h, 60 + a:60 + a + w]).sum()), a, b)
                        for a in range(-25, 26) for b in range(-25, 26)
                        if big[60 + b:60 + b + h, 60 + a:60 + a + w].shape == (h, w))
        ref = big[60 + dy:60 + dy + h, 60 + dx:60 + dx + w]
        low = np.where(ref.any(0), h - 1 - ref[::-1].argmax(0), -1).astype(np.float32)
        low = np.array([np.median(low[max(0, x - 6):x + 7]) for x in range(w)])     # (without a leftover blob)
        ib, lb = parts["eye_%s_iris" % side]["bounds"], parts[lid]["bounds"]
        x0, x1 = ib["x"] - lb["x"] - 4, ib["x"] + ib["w"] - lb["x"] + 4
        xs, yy = np.arange(w), np.arange(h, dtype=np.float32)[:, None]
        keep = np.where((xs >= x0) & (xs <= x1) & (low >= 0), np.clip(low + 1.5 - yy, 0.0, 1.0), 1.0)
        if side == "R":         # the fine red tips at the inner end reach below the edge; the rim ends before them
            red = (lash[..., 0] > 95) & (lash[..., 2] < 0.62 * lash[..., 0]) & (xs > 0.8 * w)
            keep = np.where(red, 1.0, keep)
        out = lash.copy()
        out[..., 3] *= keep
        out[..., 3] *= attached(out[..., 3] > 24)
        Image.fromarray(out.clip(0, 255).astype(np.uint8), "RGBA").save(path, optimize=True)
        print("v2 %s: removed %d px of iris rim (shift %d, %d)" % (lid, int((on & (keep < 0.5)).sum()), dx, dy))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--v2", action="store_true", help="only cut the iris rim off the lashes of hagemi_v2")
    ap.add_argument("--pack", default=PACK)
    ap.add_argument("--preview", help="folder for before/after crops")
    args = ap.parse_args()
    if args.v2:
        clean_lashes_v2(os.path.join(os.path.dirname(PACK), "hagemi_v2"))
        return
    rig = json.load(open(os.path.join(args.pack, "rig.json"), encoding="utf-8"))
    parts = {p["id"]: p for p in rig["parts"]}
    clean_face(args.pack, parts)
    clean_lashes(args.pack, parts)

    if args.preview:
        os.makedirs(args.preview, exist_ok=True)
        for name in ("eye_R_lashes_upper", "eye_L_lashes_upper", "face_base"):
            a = Image.open(os.path.join(ORIG_DIR, name + ".orig.png")).convert("RGBA")
            b = Image.open(os.path.join(args.pack, "parts", name + ".png")).convert("RGBA")
            if name == "face_base":
                a, b = a.crop((20, 210, 330, 330)), b.crop((20, 210, 330, 330))
            s = Image.new("RGBA", (a.width * 2 + 6, a.height), (90, 200, 90, 255))
            s.alpha_composite(a, (0, 0))
            s.alpha_composite(b, (a.width + 6, 0))
            s.resize((s.width * 3, s.height * 3), Image.NEAREST).save(os.path.join(args.preview, name + ".png"))


if __name__ == "__main__":
    main()
