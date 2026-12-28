"""Clean front eyes: smooth lashes, clear irises, tapered resting brows.

The first cut of the front eyes had hard, stepped edges, a gap in each upper lash where a strand of
hair crosses it, flat outer ends and grey highlights. The accepted whole-figure drawings show the same
eyes with smooth lines, at the same place; this takes lines and colours from them. Every part keeps its
box in rig.json. The parts are read as they were in commit BASE, so running it again gives the same.

    python tools/rig_proto/clean_eyes.py --poses <docs/live2d_rig/new_parts/poses> [--out <assets/live2d_rig>]
"""
import argparse
import io
import json
import os
import subprocess

import numpy as np
from PIL import Image, ImageFilter

import thin_brows

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKS = "assets/live2d_rig"
BASE = "a87e9ac"
CANVAS = (620, 500)              # the part of the 864x1152 canvas with the eyes in it
POSES = ("hat_santa", "headphones_front", "scarf", "arm_hip", "tail_3_puff")     # her usual eyes, drawn smoothly
# columns in which a strand of hair hides the lash; how far right / left of them the lash is hollow
STRAND = {"R": (313, 320, 320), "L": (517, 528, 535)}
# the outer end tapers: its lower edge runs from (x, y) on the inner side to (x, y) at the tip; the rows
# from which it is filled up to that edge
TAIL = {"R": ((311, 423), (291, 437), 424), "L": ((556, 415), (567, 434), 412)}
# columns over the iris, where the lower edge is drawn anew as an even curve
OVER = {"R": (326, 371), "L": (490, 541)}
UP = 8
# other moods with bits of that strand left in the lash: the rows of the lash there
SLIVERS = {("L", "smirk"): (396, 418), ("L", "teary"): (386, 405)}
# drawn moods whose lashes are the resting ones, with the same gap: how much lower they sit
SAME_LASH = {"R": {"dizzy": 0, "guilty": 0, "heart": 0}, "L": {"dizzy": 0, "guilty": 0, "heart": 0, "teary": 5}}
FLAT_END = ("dizzy", "guilty")                            # and of those, the ones with the flat outer end


def git_image(path):
    raw = subprocess.run(["git", "show", f"{BASE}:{path}"], cwd=ROOT, capture_output=True, check=True).stdout
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def boxes(pack):
    with open(os.path.join(ROOT, PACKS, pack, "rig.json"), encoding="utf-8") as f:
        return {p["id"]: p["bounds"] for p in json.load(f)["parts"]}


def on_canvas(im, b):
    a = np.zeros((CANVAS[1], CANVAS[0], 4))
    a[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]] = np.asarray(im, float)
    return a


def crop(a, b):
    a = a[b["y"]:b["y"] + b["h"], b["x"]:b["x"] + b["w"]]
    return Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8), "RGBA")


def filtered(m, f):
    return np.asarray(Image.fromarray(np.clip(m * 255 + 0.5, 0, 255).astype(np.uint8)).filter(f), float) / 255


def smooth_outline(m, sigma):
    """Coverage of the shape `m` with its outline smoothed over `sigma` px."""
    ys, xs = np.nonzero(m > 0)
    part = (slice(ys.min() - 8, ys.max() + 9), slice(xs.min() - 8, xs.max() + 9))
    im = Image.fromarray(np.clip(m[part] * 255, 0, 255).astype(np.uint8))
    big = im.resize((im.width * UP, im.height * UP), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(sigma * UP))
    a = np.clip((np.asarray(big, float) / 255 - 0.5) * 6 + 0.5, 0, 1)
    out = np.zeros_like(m)
    out[part] = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize(im.size, Image.Resampling.BOX), float) / 255
    return out


def spread(colour, good, steps=14):
    """Colours of the good pixels carried on into their surroundings."""
    col, w = np.where(good[..., None], colour, 0.0), good.astype(float)
    for _ in range(steps):
        turns = [(1, 0), (-1, 0), (1, 1), (-1, 1)]
        c = sum(np.roll(col * w[..., None], s, ax) for s, ax in turns)
        n = sum(np.roll(w, s, ax) for s, ax in turns)
        new = (w == 0) & (n > 0)
        col[new], w[new] = c[new] / n[new][:, None], 1.0
    return col


def tail_line(side):
    """Per column, the row at which the tapering outer end stops (everywhere else: far below)."""
    (x0, y0), (x1, y1), _ = TAIL[side]
    xs = np.arange(CANVAS[0], dtype=float)
    line = y0 + (y1 - y0) * np.clip((xs - x0) / (x1 - x0), 0, 1) ** (0.95 if side == "R" else 0.75)
    inward = (xs - x0) * (1 if x0 > x1 else -1)
    return np.where(inward > 8, 9999.0, line)


def below(line):
    """0 below the line (rows per column), 1 above it."""
    return np.clip(line[None, :] - np.arange(CANVAS[1])[:, None] + 0.5, 0, 1)


def lash(side, old, iris, drawing):
    luma = drawing @ np.array([0.3, 0.59, 0.11])
    was = old[..., 3] / 255
    over_iris = filtered((iris[..., 3] > 128).astype(float), ImageFilter.MaxFilter(3)) > 0.5
    near = filtered((was > 0.3).astype(float), ImageFilter.MaxFilter(5)) > 0.5
    hair = (drawing[..., 2] > drawing[..., 0] + 16) & (drawing[..., 2] > 90)
    hair = (filtered(hair.astype(float), ImageFilter.MaxFilter(3)) > 0.5) & near
    dark = np.clip((190 - luma) / 95, 0, 1) * near             # a dark stroke on skin or on the eye white
    a = np.where(over_iris | hair, was, dark)                  # the iris is as dark as the lash: old line there
    good = (a > 0.9) & ~hair & (luma < 110)
    # Across the strand of hair the outlines go on straight from the columns beside it
    x0, x1, x2 = STRAND[side]

    def edge(x):
        ys = np.flatnonzero(a[:, x] > 0.5)
        return ys[0], ys[-1]
    (t0, b0), (t1, b1), (_, b2) = edge(x0), edge(x1), edge(x2)
    for x in range(x0 + 1, x2):
        top = t0 + (t1 - t0) * (x - x0) / (x1 - x0) if x < x1 else edge(x)[0]
        bottom = b0 + (b2 - b0) * (x - x0) / (x2 - x0)
        ys = np.arange(CANVAS[1])
        fill = np.clip(ys - top + 0.5, 0, 1) * np.clip(bottom - ys + 0.5, 0, 1)
        new = fill > a[:, x]
        a[new, x] = fill[new]
    good[:, x0 - 1:x2 + 3] = False
    good[405:] &= drawing[405:, :, 0] > drawing[405:, :, 2] + 4     # reddish there, not the hair beside it
    # Over the iris the first cut left steps and bits of its rim: an even lower edge instead
    xs = np.arange(*OVER[side])
    low = np.array([edge(x)[1] for x in xs], float)
    curve = np.polyfit(xs, low, 3)
    for _ in range(3):
        off = np.abs(np.polyval(curve, xs) - low)
        curve = np.polyfit(xs[off <= max(0.8, np.median(off) * 2)], low[off <= max(0.8, np.median(off) * 2)], 3)
    ys = np.arange(CANVAS[1])
    for x in xs:
        end, first = np.polyval(curve, x), edge(x)[0]
        a[:, x] = np.minimum(np.where(ys > first + 2, 1.0, a[:, x]), np.clip(end - ys + 0.5, 0, 1))
    # The outer end
    line, (xa, _), (xb, _), row = tail_line(side), *TAIL[side]
    for x in range(min(xa, xb), max(xa, xb)):
        a[row:, x] = np.maximum(a[row:, x], (ys[row:] <= line[x]).astype(float))
    a = a * below(line)
    thin = a * (filtered(filtered(a, ImageFilter.MinFilter(3)), ImageFilter.MaxFilter(3)) < 0.5)      # single hairs
    a = np.maximum(smooth_outline(a, 0.5), np.clip(filtered(thin, ImageFilter.GaussianBlur(0.45)) * 1.3, 0, 1))
    colour = spread(drawing, good)
    return np.dstack([colour, a * 255])


def clean_highlight(rgb, cx, cy, reach, shift=(0, 0)):
    """The round highlight within `reach` px of (cx, cy) in plain white, at its own size, moved by `shift`."""
    yy, xx = np.mgrid[0:rgb.shape[0], 0:rgb.shape[1]]
    pale = (rgb.min(-1) > 145) & (np.hypot(xx - cx, yy - cy) < reach)
    if pale.sum() < 20:
        return rgb
    x, y, r = xx[pale].mean(), yy[pale].mean(), np.sqrt(pale.sum() / np.pi)
    if shift != (0, 0):
        spot = np.hypot(xx - x, yy - y) < r + 3                 # the colours around it close over the old place
        under = spread(rgb, ~spot & (np.hypot(xx - x, yy - y) < r + 9) & (rgb.max(-1) > 90))
        k = filtered(spot.astype(float), ImageFilter.GaussianBlur(0.8))[..., None]
        soft = np.dstack([filtered(under[..., c] / 255, ImageFilter.GaussianBlur(1.5)) * 255 for c in range(3)])
        rgb = rgb * (1 - k) + soft * k
        x, y = x + shift[0], y + shift[1]
    k = np.clip(r + 1.2 - np.hypot(xx - x, yy - y), 0, 1)[..., None]
    return rgb * (1 - k) + np.array([255.0, 253, 254]) * k


HIGHLIGHT = {"R": (359, 417), "L": (501, 411)}
CLEAR_OF_LASH = {"R": (0, 0), "L": (4, 4)}                # mirrored, the gold iris sits under the other lash
GUILTY = {"R": (371, 420), "L": (519, 412)}              # the same in the eyes that look away


def iris(side, old, lashes, drawing):
    a = old[..., 3] / 255
    ys, xs = np.nonzero(a > 0.5)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    rx, ry = (np.ptp(xs) + 1) / 2, (np.ptp(ys) + 1) / 2
    yy, xx = np.mgrid[0:CANVAS[1], 0:CANVAS[0]]
    q = np.hypot((xx - cx) / rx, (yy - cy) / ry)
    seen = filtered(((q < 0.95) & (lashes[..., 3] < 5)).astype(float), ImageFilter.MinFilter(5))
    seen = filtered(seen, ImageFilter.GaussianBlur(1.2))[..., None]
    rgb = old[..., :3] * (1 - seen) + drawing * seen
    # Smears of eye white and skin in the upper rim, and the outermost ring, take the colour beside them
    smear = (q >= 0.76) & (yy < cy + 6) & (rgb.min(-1) > 88)
    smear = ((filtered(smear.astype(float), ImageFilter.MaxFilter(3)) > 0.5) & (q >= 0.76)) | (q >= 0.95)
    rgb = np.where(smear[..., None], spread(rgb, ~smear & ((q < 0.86) | (rgb.max(-1) < 150)), 10), rgb)
    rgb = clean_highlight(rgb, *HIGHLIGHT[side], 10, CLEAR_OF_LASH[side])
    return np.dstack([rgb, np.clip((1 - q) * min(rx, ry) + 0.5, 0, 1) * 255])


def without_specks(a, least=40):
    """Small loose bits of other parts removed."""
    solid = a[..., 3] > 8
    seen = np.zeros(solid.shape, bool)
    for y, x in zip(*np.nonzero(solid)):
        if seen[y, x]:
            continue
        todo, blob = [(y, x)], []
        seen[y, x] = True
        while todo:
            p = todo.pop()
            blob.append(p)
            for q in ((p[0] + i, p[1] + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
                if 0 <= q[0] < solid.shape[0] and 0 <= q[1] < solid.shape[1] and solid[q] and not seen[q]:
                    seen[q] = True
                    todo.append(q)
        if len(blob) < least:
            a[tuple(np.array(blob).T)] = 0
    return a


def without_slivers(a, side, y0, y1):
    """Pale or bluish pixels with lash both above and below them, in the lash's own colours."""
    x0, x1 = STRAND[side][0] - 14, STRAND[side][2] + 22
    part = a[y0:y1, x0:x1]
    dark = (part[..., :3].max(-1) < 75) & (part[..., 3] > 200)
    above = np.maximum.accumulate(dark, 0)
    under = np.maximum.accumulate(dark[::-1], 0)[::-1]
    hole = above & under & ~dark
    wide = np.pad(hole, 1)
    wide = wide[1:-1, 1:-1] | wide[:-2, 1:-1] | wide[2:, 1:-1] | wide[1:-1, :-2] | wide[1:-1, 2:]
    fix = wide & above & under
    out = a.copy()
    out[y0:y1, x0:x1, :3][fix] = spread(part[..., :3], dark & ~fix)[fix]
    out[y0:y1, x0:x1, 3][fix] = 255
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poses", required=True)
    ap.add_argument("--out", default=os.path.join(ROOT, PACKS))
    args = ap.parse_args()
    drawing = np.median([np.asarray(Image.open(os.path.join(args.poses, n + ".png")).convert("RGB").crop((0, 0) + CANVAS), float) for n in POSES], 0)

    def save(im, pack, pid):
        path = os.path.join(args.out, pack, "parts", pid + ".png")
        im.save(path, optimize=True)
        print(os.path.relpath(path, args.out), im.size)

    box, mood = boxes("hagemi_v2"), boxes("hagemi_gesture")
    for side in "RL":
        def part(pid):
            return on_canvas(git_image(f"{PACKS}/hagemi_v2/parts/{pid}.png"), box[pid])
        lid, ball = f"eye_{side}_lashes_upper", f"eye_{side}_iris"
        lashes = lash(side, part(lid), part(ball), drawing)
        save(crop(lashes, box[lid]), "hagemi_v2", lid)
        save(crop(iris(side, part(ball), lashes, drawing), box[ball]), "hagemi_v2", ball)
        brow = git_image(f"{PACKS}/hagemi_v2/parts/brow_{side}.png")
        px = np.asarray(brow)
        save(thin_brows.thin(brow, [int(c) for c in px[px[..., 3] > 200][:, :3].mean(0)]), "hagemi_v2", f"brow_{side}")
        for name in ("disgust", "dizzy", "guilty", "heart", "smirk", "star", "teary"):
            pid = f"eye_{side}_{name}"
            old = on_canvas(git_image(f"{PACKS}/hagemi_gesture/parts/{pid}.png"), mood[pid])
            new = on_canvas(without_specks(np.asarray(crop(old, mood[pid]), float).copy()), mood[pid])
            if name in SAME_LASH[side]:
                there = np.roll(lashes, SAME_LASH[side][name], 0)
                k = there[..., 3:] / 255
                x0, x1, x2 = STRAND[side]
                if name == "teary":                             # only the notch: its lash bends otherwise
                    x0, x2 = x0 + 1, x1 - 3
                k = k * ((np.arange(CANVAS[0]) >= x0 - 1) & (np.arange(CANVAS[0]) <= x2 + 1))[None, :, None]
                new[..., :3] = new[..., :3] * (1 - k) + there[..., :3] * k
                new[..., 3:] = np.maximum(new[..., 3:], k * 255)
            if name in FLAT_END:
                xa, xb = sorted(TAIL[side][i][0] for i in (0, 1))
                cols = slice(xa - 2, xa + 20) if side == "R" else slice(xa - 1, xb + 3)
                new[:, cols, 3] *= below(tail_line(side))[:, cols]
                k = lashes[:, cols, 3:] / 255
                new[:, cols, :3] = new[:, cols, :3] * (1 - k) + lashes[:, cols, :3] * k
                new[:, cols, 3:] = np.maximum(new[:, cols, 3:], k * 255)
            if (side, name) in SLIVERS:
                new = without_slivers(new, side, *SLIVERS[side, name])
            if name == "guilty":
                new[..., :3] = clean_highlight(new[..., :3], *GUILTY[side], 9)
            if (new != old).any():
                save(crop(new, mood[pid]), "hagemi_gesture", pid)
        pid = f"eye_{side}_squeeze"                                     # bits of hair cut out with the lashes
        px = np.array(git_image(f"{PACKS}/hagemi_gesture/parts/{pid}.png"))
        hair = (px[..., 3] > 0) & (px[..., 2].astype(int) > px[..., 0].astype(int) + 12)
        if side == "R":                                                 # and the pale strands beside them
            hair[:9] |= (px[:9, :, 3] > 0) & (px[:9, :, :3].min(-1) > 60)
        if hair.any():
            px[hair] = 0
            save(Image.fromarray(px, "RGBA"), "hagemi_gesture", pid)


if __name__ == "__main__":
    main()
