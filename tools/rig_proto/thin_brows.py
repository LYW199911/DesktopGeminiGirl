"""Redraws the expression brows (up / worry / angry) as thin as the resting ones.

They were drawn 7 to 11 px thick, the resting brow about 4. Each keeps its own line, place and
length; only the stroke is new. Run it again after import_parts.py:

    python tools/rig_proto/thin_brows.py
"""
import os

import numpy as np
from PIL import Image, ImageDraw

PARTS = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "live2d_rig", "hagemi_v2", "parts")
THICK = 4.6                  # px at the middle of the stroke, tapering to the ends as the resting brow does
UP = 8                       # supersampling


def centre_line(alpha: np.ndarray) -> np.ndarray:
    """Points along the middle of a stroke, from one end to the other."""
    ys, xs = np.nonzero(alpha > 100)
    pts = np.stack([xs, ys], 1).astype(float)
    mid = pts.mean(0)
    axis = np.linalg.eigh(np.cov((pts - mid).T))[1][:, 1]
    across = np.array([-axis[1], axis[0]])
    u, v = (pts - mid) @ axis, (pts - mid) @ across
    line = np.polyfit(u, v, 3)
    pad = THICK / 2
    us = np.linspace(u.min() + pad, u.max() - pad, 80)
    return mid + 0.5 + np.outer(us, axis) + np.outer(np.polyval(line, us), across)


def thin(im: Image.Image, colour) -> Image.Image:
    line = centre_line(np.array(im)[..., 3]) * UP
    big = Image.new("L", (im.width * UP, im.height * UP), 0)
    d = ImageDraw.Draw(big)
    for i, (x, y) in enumerate(line):
        t = i / (len(line) - 1)
        r = THICK * UP / 2 * (0.35 + 0.65 * np.sin(np.pi * t) ** 0.6)
        d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    out = Image.new("RGBA", im.size, tuple(colour) + (0,))
    out.putalpha(big.resize(im.size, Image.Resampling.BOX))
    return out


def main():
    for side in "RL":
        rest = np.array(Image.open(os.path.join(PARTS, f"brow_{side}.png")).convert("RGBA"))
        colour = [int(c) for c in rest[rest[..., 3] > 200][:, :3].mean(0)]
        for kind in ("up", "worry", "angry"):
            path = os.path.join(PARTS, f"brow_{side}_{kind}.png")
            old = Image.open(path).convert("RGBA")
            solid = np.array(old)[..., 3] > 100
            ys, xs = np.nonzero(solid)
            if solid.sum() / np.hypot(np.ptp(xs), np.ptp(ys)) < 5:       # its mean thickness
                print("already thin:", os.path.basename(path))
                continue
            thin(old, colour).save(path)
            print("redrawn:", os.path.basename(path))


if __name__ == "__main__":
    main()
