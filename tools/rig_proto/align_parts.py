"""
Move generated rig parts back onto the reference picture they were cut from.

Image models often draw a part with the right shape and size but in the wrong place on the
canvas. This finds, for each part, the shift (dx, dy) at which the part best matches the pixels
of the reference picture, and writes the part moved by that shift. Only moves, never scales.

The match is a masked sum of squared differences over RGBA, computed with FFTs at a reduced
scale, then refined at full scale around the best coarse hit. Transparent reference pixels count
as a mismatch, so a part is not parked over empty canvas.

    python tools/rig_proto/align_parts.py --ref side_full_ref.png --out aligned/ part1.png part2.png ...
    python tools/rig_proto/align_parts.py ... --max-shift 450 --near side_eye_far_half=1250,850:120

--anchor NAME=X,Y  skip matching and put the part's alpha-box centre at (X, Y); for parts that do
                   not appear in the reference at all (an open mouth, a closed eye), anchor them on
                   the matched position of their counterpart.
--near NAME=X,Y:R  only accept positions whose part centre lies within R px of (X, Y)
                   (full-scale reference pixels); use it when a part could match two places
                   (e.g. the white of either eye).

Writes the moved parts under --out with the same file names, and <out>/align_report.json with
each part's shift, its score and the share of its pixels that land on transparent reference.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image


def load_rgba(path, size=None):
    im = Image.open(path).convert("RGBA")
    if size is not None and im.size != size:
        im = im.resize(size, Image.LANCZOS)
    return np.asarray(im, dtype=np.float32) / 255.0


def premul(a):
    """Premultiplied RGBA, so colour under transparent pixels does not count."""
    out = a.copy()
    out[..., :3] *= out[..., 3:4]
    return out


def corr(big, small):
    """Cross-correlation of big with small for every top-left position where small fits."""
    H, W = big.shape
    h, w = small.shape
    fh, fw = H + h, W + w
    F = np.fft.rfft2(big, (fh, fw))
    G = np.fft.rfft2(small[::-1, ::-1], (fh, fw))
    full = np.fft.irfft2(F * G, (fh, fw))
    return full[h - 1:H, w - 1:W]


def ssd_map(ref, tpl, mask):
    """Masked SSD of tpl against every position of ref (both premultiplied RGBA)."""
    out = np.full((ref.shape[0] - tpl.shape[0] + 1, ref.shape[1] - tpl.shape[1] + 1),
                  float((mask[..., None] * tpl ** 2).sum()), dtype=np.float64)
    for c in range(4):
        out += corr(ref[..., c] ** 2, mask)
        out -= 2.0 * corr(ref[..., c], mask * tpl[..., c])
    return out


def best_shift(ref, part, max_shift, near=None, scale=4):
    ys, xs = np.where(part[..., 3] > 0.06)
    if len(xs) == 0:
        return None
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    H, W = ref.shape[:2]

    def allowed(x, y):
        """x, y: candidate top-left of the bbox at full scale."""
        if abs(x - x0) > max_shift or abs(y - y0) > max_shift:
            return False
        if near is not None:
            cx, cy, r = near
            mx, my = x + (x1 - x0) / 2, y + (y1 - y0) / 2
            if (mx - cx) ** 2 + (my - cy) ** 2 > r * r:
                return False
        return True

    # coarse pass on the whole canvas at 1/scale
    small = lambda a: np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize(
        (a.shape[1] // scale, a.shape[0] // scale), Image.BOX), dtype=np.float32) / 255.0
    ref_s = premul(small(ref))
    crop = part[y0:y1, x0:x1]
    cs = small(np.pad(crop, ((0, (-crop.shape[0]) % scale), (0, (-crop.shape[1]) % scale), (0, 0))))
    tpl_s = premul(cs)
    mask_s = (cs[..., 3] > 0.06).astype(np.float32)
    m = ssd_map(ref_s, tpl_s, mask_s)
    order = np.argsort(m, axis=None)
    cand = None
    for idx in order[:20000]:
        yy, xx = np.unravel_index(idx, m.shape)
        if allowed(xx * scale, yy * scale):
            cand = (xx * scale, yy * scale)
            break
    if cand is None:
        return None

    # fine pass at full scale around the coarse hit
    r = scale * 2
    tpl = premul(crop)
    mask = (crop[..., 3] > 0.06).astype(np.float32)
    best = None
    for y in range(cand[1] - r, cand[1] + r + 1):
        for x in range(cand[0] - r, cand[0] + r + 1):
            if x < 0 or y < 0 or x + crop.shape[1] > W or y + crop.shape[0] > H or not allowed(x, y):
                continue
            win = premul(ref[y:y + crop.shape[0], x:x + crop.shape[1]])
            s = float((mask[..., None] * (win - tpl) ** 2).sum())
            if best is None or s < best[0]:
                best = (s, x, y)
    if best is None:
        return None
    s, x, y = best
    on_empty = float((mask * (ref[y:y + crop.shape[0], x:x + crop.shape[1], 3] < 0.06)).sum() / mask.sum())
    return {"dx": int(x - x0), "dy": int(y - y0), "score": round(float(s / mask.sum()), 5), "on_empty": round(on_empty, 3)}


def shift_image(path, dx, dy, out_path):
    im = Image.open(path).convert("RGBA")
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im, (dx, dy), im)
    out.save(out_path)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-shift", type=int, default=450)
    ap.add_argument("--near", action="append", default=[], help="NAME=X,Y:R")
    ap.add_argument("--anchor", action="append", default=[], help="NAME=X,Y")
    ap.add_argument("parts", nargs="+")
    a = ap.parse_args()

    near = {}
    for spec in a.near:
        name, rest = spec.split("=")
        xy, r = rest.split(":")
        x, y = xy.split(",")
        near[name] = (float(x), float(y), float(r))

    anchor = {}
    for spec in a.anchor:
        name, xy = spec.split("=")
        x, y = xy.split(",")
        anchor[name] = (float(x), float(y))

    os.makedirs(a.out, exist_ok=True)
    ref = load_rgba(a.ref)
    size = (ref.shape[1], ref.shape[0])
    report = {}
    for p in a.parts:
        name = os.path.splitext(os.path.basename(p))[0]
        part = load_rgba(p, size)
        if name in anchor:
            ys, xs = np.where(part[..., 3] > 0.06)
            cx, cy = (xs.min() + xs.max() + 1) / 2, (ys.min() + ys.max() + 1) / 2
            res = {"dx": int(round(anchor[name][0] - cx)), "dy": int(round(anchor[name][1] - cy)),
                   "score": None, "on_empty": None, "anchored": True}
        else:
            res = best_shift(ref, part, a.max_shift, near.get(name))
        if res is None:
            print(f"{name}: no match")
            continue
        report[name] = res
        tmp = p
        if Image.open(p).size != size:  # bring odd-sized parts to the reference canvas first
            tmp = os.path.join(a.out, name + "__resized.png")
            Image.open(p).convert("RGBA").resize(size, Image.LANCZOS).save(tmp)
        shift_image(tmp, res["dx"], res["dy"], os.path.join(a.out, name + ".png"))
        if tmp != p:
            os.remove(tmp)
        how = "anchored" if res.get("anchored") else f"score={res['score']:.4f} on_empty={res['on_empty']:.0%}"
        print(f"{name}: dx={res['dx']:+d} dy={res['dy']:+d} {how}")
    with open(os.path.join(a.out, "align_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)


if __name__ == "__main__":
    main()
