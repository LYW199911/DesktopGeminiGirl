"""Clean cut-outs of the four classic still drawings.

They were cut from a white page with one hard threshold: the page was left between locks of hair, arms
and chain links, every outline kept a dotted white rim, and the soft light around the floating stars
ended in a torn edge. This clears those holes, turns the page's share of each rim pixel into
transparency, and lets the light fade out. Size and place of everything stay the same, and so does
every pixel that is not at such an edge. White that belongs to her is not touched: only the holes in
HOLES are opened. The drawings are read as they were in commit BASE, so running it again gives the same.

    python tools/rig_proto/clean_stills.py [--out <folder>]
"""
import argparse
import io
import os
import subprocess

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASE = "1eccf07"
PAGE = 236                       # a hole is this white, or whiter, in every channel
REACH = 4                        # how many pixels deep the page is mixed into an outline
CUT = 16                         # the light was cut off where it was this close to white
# a box around each hole; the largest white patch in it is opened
HOLES = {
    "bust": [(291, 570, 371, 879), (1097, 803, 1205, 974), (65, 1151, 150, 1218), (329, 801, 374, 890),
             (362, 629, 380, 717), (1134, 1223, 1158, 1289), (331, 320, 385, 349),
             (1239, 1028, 1245, 1035), (314, 327, 330, 338), (1127, 1209, 1135, 1219)],
    "relieved": [(1093, 779, 1204, 953), (298, 659, 378, 859), (60, 1122, 148, 1190), (331, 775, 379, 871),
                 (1090, 285, 1146, 347), (369, 606, 386, 693), (1128, 1185, 1157, 1265), (282, 326, 325, 390),
                 (331, 600, 349, 647), (1082, 504, 1111, 515)],
    "shocked": [(270, 686, 361, 856), (62, 1132, 184, 1225), (1060, 690, 1119, 787), (337, 623, 365, 732),
                (321, 801, 365, 882), (1073, 798, 1109, 848), (313, 552, 322, 582), (1041, 563, 1046, 577), (1221, 1182, 1228, 1191)],
    "standing": [(204, 756, 315, 885), (1174, 551, 1272, 622), (160, 978, 242, 1079), (1091, 469, 1176, 535),
                 (91, 898, 194, 980), (531, 247, 575, 383), (268, 809, 322, 891), (165, 706, 262, 775),
                 (852, 1346, 890, 1433), (311, 792, 352, 852), (68, 1032, 110, 1140), (1468, 870, 1502, 961),
                 (1455, 1024, 1495, 1105), (556, 382, 586, 457), (155, 1277, 195, 1334), (1268, 1234, 1295, 1318),
                 (1468, 1079, 1505, 1145), (1043, 389, 1095, 443), (1289, 1043, 1321, 1083), (233, 1116, 271, 1153),
                 (1320, 1261, 1339, 1333), (1056, 439, 1096, 481), (1131, 550, 1176, 574), (1259, 1327, 1301, 1374),
                 (1404, 993, 1421, 1047), (1304, 1081, 1333, 1113), (1400, 785, 1427, 821), (1360, 1110, 1394, 1149),
                 (1396, 1259, 1409, 1312), (260, 1082, 287, 1109), (1422, 856, 1445, 881), (1205, 615, 1238, 629),
                 (1249, 669, 1276, 691), (192, 1194, 209, 1222), (239, 1174, 257, 1187), (1327, 1323, 1341, 1357),
                 (572, 478, 592, 504), (572, 374, 585, 425), (1379, 954, 1390, 980), (939, 1439, 949, 1461),
                 (1086, 1137, 1095, 1153), (163, 819, 169, 839), (1184, 1259, 1188, 1277),
                 (1304, 1791, 1314, 1805), (144, 1727, 153, 1738)],
}
# boxes around soft light that was painted onto the page, and how far from white it is where it is solid
LIGHTS = {
    "bust": [(20, 390, 200, 605, 75), (1125, 570, 1265, 730, 75), (62, 1150, 152, 1312, 95)],
    "relieved": [(20, 385, 200, 590, 75), (1120, 555, 1265, 715, 75), (58, 1120, 150, 1284, 95)],
    "shocked": [(60, 1130, 186, 1322, 95)],
    "standing": [],
}


# boxes around the small round lights, which are drawn solid but were cut with a rough edge
ROUND = {
    "bust": [(1200, 725, 1275, 800), (0, 1145, 40, 1185), (15, 605, 72, 662)],
    "relieved": [(1200, 708, 1275, 780), (0, 1115, 40, 1160), (15, 590, 72, 645), (160, 262, 250, 352),
                 (1185, 442, 1245, 500)],
}
# here the first cut went into her own white cloth or a gem; left exactly as it is
KEEP = {"relieved": [(970, 1316, 1014, 1393)], "shocked": [(500, 1335, 600, 1422)]}
SOFT = 3


def near(m):
    out = m.copy()
    out[1:] |= m[:-1]
    out[:-1] |= m[1:]
    out[:, 1:] |= m[:, :-1]
    out[:, :-1] |= m[:, 1:]
    return out


def flood(seed, allowed):
    while True:
        new = near(seed) & (allowed | seed)
        if (new == seed).all():
            return seed
        seed = new


def largest(m):
    left, best = m.copy(), np.zeros_like(m)
    while left.any():
        one = np.zeros_like(m)
        one[tuple(np.argwhere(left)[0])] = True
        one = flood(one, left)
        left &= ~one
        if one.sum() > best.sum():
            best = one
    return best


def soft(m, radius):
    """0 outside, rising to 1 inside, from the edge inwards; .5 is lost at the edge itself."""
    return np.asarray(Image.fromarray(m.astype(np.uint8) * 255).filter(ImageFilter.GaussianBlur(radius))) / 255


def rims(edge, clear):
    """The page's share: from the clear part inwards, as long as it gets darker."""
    layer, rim = clear.copy(), np.zeros_like(clear)
    for _ in range(REACH):
        darker = np.zeros_like(clear)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            a = tuple(slice(max(d, 0), n + min(d, 0)) for d, n in zip((dy, dx), clear.shape))
            b = tuple(slice(max(-d, 0), n + min(-d, 0)) for d, n in zip((dy, dx), clear.shape))
            darker[a] |= layer[b] & (edge[a] > edge[b] + 6)
        layer = darker & ~clear & ~rim
        rim |= layer
    return rim


def clean(px, holes, lights, round_, keep):
    rgb = px[..., :3].astype(float)
    ink = 255 - rgb.min(2)                          # 0 on the page, large on an outline
    clear = px[..., 3] == 0
    glowing = np.zeros_like(clear)
    for x0, y0, x1, y1, _ in lights:
        glowing[y0:y1, x0:x1] = True
    for x0, y0, x1, y1 in holes:
        box = np.s_[y0 - 6:y1 + 6, x0 - 6:x1 + 6]
        hole = largest((ink[box] <= 255 - PAGE) & ~clear[box])
        # the last white pixels in the sharp corners of the hole
        for _ in range(3):
            around = near(near(near(hole)))
            hole |= around & (ink[box] < 45) & ~glowing[box] & ~rims(np.where(hole, 0, ink[box]), hole)
        clear[box] |= hole
    alpha = np.where(clear, 0.0, 1.0)
    edge = np.where(clear, 0, ink)

    # light: everything pale that can be reached from the clear part, as thin as it is pale. The small
    # stars themselves are yellow, their light is pink
    lit, start = np.zeros_like(clear), clear.copy()
    colour = rgb.copy()
    yellow = rgb[..., 1] - rgb[..., 2] > 25
    for x0, y0, x1, y1, solid in lights:
        box = np.s_[y0:y1, x0:x1]
        pale = (ink[box] < solid) & ~(yellow[box] & (solid > 80))
        found = flood(clear[box].copy(), pale) & ~clear[box]
        lit[box] |= found
        share = ink[box] / solid
        if solid > 80:                              # an even edge where the light meets the small star
            share = np.maximum(share, np.clip(soft(yellow[box] & (ink[box] > 60), 1.2) * 2, 0, 1) * (ink[box] > CUT))
        else:
            start[box] |= found
        colour[box][found] = (255 - (255 - rgb[box]) / np.maximum(share, .01)[..., None])[found]
        alpha[box][found] = np.clip((share * solid - CUT) / (solid - CUT), 0, 1)[found]

    # the drawing itself ends at the lower and the right border: a clear pixel there is no rim to start from
    start[-3:] &= start[-4]
    start[:, -3:] &= start[:, -4:-3]
    rim = rims(edge, start)
    for x0, y0, x1, y1 in keep:
        rim[y0:y1, x0:x1] = False
    full = np.where(rim, edge, 0)                   # the darkest pixel close by is the bare ink
    for _ in range(3):
        big = full.copy()
        for ax in (0, 1):
            for s in (1, -1):
                big = np.maximum(big, np.roll(full, s, ax))
        full = big
    for x0, y0, x1, y1 in round_:
        box = np.s_[y0:y1, x0:x1]
        lit[box] |= ~clear[box]
        alpha[box] = np.where(clear[box], 0, np.clip(soft(~clear[box], SOFT) * 2 - 1, 0, 1))
    rim &= ~lit
    alpha[rim] = np.clip(edge[rim] / np.maximum(full[rim] * .92, 1), 0, 1)

    part = rim & (alpha > 0)
    bare = 255 - (255 - rgb[part]) / alpha[part][:, None]
    colour[part] = bare
    alpha[rim & near(near(near(near(start & ~clear)))) & (alpha > .3)] = 1        # next to light: bare ink, solid
    # the outermost line of the picture is half page where the drawing runs out of it
    for line, inner in ((np.s_[0, :], np.s_[1, :]), (np.s_[-1, :], np.s_[-2, :]),
                        (np.s_[:, 0], np.s_[:, 1]), (np.s_[:, -1], np.s_[:, -2])):
        share = ink[line] / np.maximum(ink[inner], 1)
        half = (share < .8) & (alpha[line] > 0)
        colour[line] = np.where(half[:, None], colour[inner], colour[line])
        alpha[line] = np.where(half, np.minimum(alpha[line], share * alpha[inner]), alpha[line])
    colour[alpha == 0] = 0
    return np.dstack([np.clip(colour, 0, 255), alpha * 255]).round().astype(np.uint8)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "assets"))
    out = ap.parse_args().out
    for name, holes in HOLES.items():
        file = f"avatar_{name}.png"
        old = subprocess.run(["git", "show", f"{BASE}:assets/{file}"], cwd=ROOT, capture_output=True, check=True)
        px = np.array(Image.open(io.BytesIO(old.stdout)).convert("RGBA"))
        new = clean(px, holes, LIGHTS[name], ROUND.get(name, ()), KEEP.get(name, ()))
        Image.fromarray(new, "RGBA").save(os.path.join(out, file), optimize=True)
        print(file, "opened", int(((px[..., 3] > 0) & (new[..., 3] == 0)).sum()), "softened",
              int(((new[..., 3] > 0) & (new[..., 3] < 255)).sum()))


if __name__ == "__main__":
    main()
