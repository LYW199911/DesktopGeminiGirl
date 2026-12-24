"""Cut the mood faces (docs/live2d_rig/new_parts/poses/face_*.png) into eyes, mouths and cheeks and
add them to the gesture pack, leaving everything else in it alone. Run it again after
import_gesture_parts.py, which rebuilds the pack without them.

    python tools/rig_proto/import_face_parts.py [--preview out.png]
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from import_gesture_parts import GUIDES, OUT, POSES, blobs, fill_from, flood, grow, load, poly_mask, shrink, soften  # noqa: E402

EYES = ("star", "heart", "disgust", "smirk", "teary", "guilty", "dizzy")
# mouth id -> drawing, box
MOUTHS = {"mouth_disgust": ("face_disgust", (395, 470, 470, 512)), "mouth_smirk": ("face_smirk", (390, 468, 472, 512)),
          "mouth_teary": ("face_teary", (390, 474, 474, 505)), "mouth_puffed": ("face_puff", (405, 470, 460, 510)),
          "mouth_guilty": ("face_guilty", (395, 472, 468, 502)), "mouth_drool": ("face_drool", (394, 470, 470, 520)),
          "mouth_dizzy": ("face_dizzy", (394, 472, 470, 512))}
# The two eyes are mirror twins about x = 432 with the image-right one 4 px higher: their pictures get
# twin boxes, so that either can stand in for the other when she is mirrored (IRIS_SWAP in the rig).
EYE_BOX, EYE_DY = (270, 352, 410, 484), 4


def box_mask(b):
    return poly_mask([(b[0], b[1]), (b[2] - 1, b[1]), (b[2] - 1, b[3] - 1), (b[0], b[3] - 1)])


def drawing(name, rest):
    img = load(os.path.join(POSES, name + ".png"))
    same = np.abs(img - rest).max(2) < 14
    return np.clip(img - np.median((img - rest)[same], axis=0), 0, 255)


def hairy(img):
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    return (b > r + 10) & (b > g + 14)


def cut_eye(img, side, hair_from):
    b = EYE_BOX if side == "R" else (864 - EYE_BOX[2], EYE_BOX[1] - EYE_DY, 864 - EYE_BOX[0], EYE_BOX[3] - EYE_DY)
    area = box_mask(b)
    r, g, bl = img[..., 0], img[..., 1], img[..., 2]
    hair = grow(blobs(hairy(hair_from) & area, 60), 2)
    skin = (r > 236) & (r - bl > 9) & (r - bl < 75) & (g > 186) & (g > bl - 4)
    m = area & ~hair & ~skin
    m = blobs(m, 12)
    big = blobs(m, 700)                                   # the eye itself; near it: crease, lower lashes, tears
    near = blobs(m, 20) & grow(big, 14)
    m = big | near
    full = shrink(grow(m, 5), 5) & area                    # bridge the strand of hair across the lashes
    edge = np.zeros_like(m); edge[0] = True
    full |= ~flood(edge, ~full)                            # and fill the white of the eye
    keep = m | (full & ~hair)
    return fill_from(img, keep & ~grow(hair, 1), grow(full, 2)), soften(full), b


def cut_mouth(img, b):
    area = box_mask(b)
    skin = np.median(img[area & ~shrink(area, 3)], axis=0)
    m = blobs(area & (np.abs(img - skin).max(2) > 15), 8)
    edge = np.zeros_like(m); edge[0] = True
    m |= ~flood(edge, ~m)
    return fill_from(img, m, grow(m, 2)), soften(m), None


def cut_cheeks(img, rest):
    """Blush and strokes with a soft rim; what the hair hides is carried on from the skin beside it."""
    yy, xx = np.mgrid[0:rest.shape[0], 0:rest.shape[1]]
    area = np.zeros(rest.shape[:2], bool)
    for cx in (342, 522):
        area |= ((xx - cx) / 52.0) ** 2 + ((yy - 487) / 27.0) ** 2 < 1.0
    hair = grow(hairy(img) | hairy(rest) | (img.mean(2) < 120), 2)
    eye = rest[..., 0] - rest[..., 2] < 6                  # the white of the eye
    ok = area & ~hair & ~eye
    rgb = fill_from(img, ok, grow(area, 2))
    a = np.asarray(Image.fromarray((shrink(area, 7) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(5))).astype(float)
    return rgb, a, None


def main():
    rest = load(os.path.join(GUIDES, "ref_front_rest_864x1152.png"))
    layers = {}
    for name in EYES:
        img = drawing("face_" + name, rest)
        for side in "RL":
            layers["eye_%s_%s" % (side, name)] = cut_eye(img, side, rest if name == "dizzy" else img)   # (the spirals are as purple as hair)
    for pid, (src, b) in MOUTHS.items():
        layers[pid] = cut_mouth(drawing(src, rest), b)
    layers["cheeks_puffed"] = cut_cheeks(drawing("face_puff", rest), rest)
    with open(os.path.join(OUT, "rig.json"), encoding="utf-8") as f:
        rig = json.load(f)
    rig["parts"] = [p for p in rig["parts"] if p["id"] not in layers]
    sheet = Image.new("RGB", (4 * 300, -(-len(layers) // 4) * 280), (90, 170, 110))
    for i, (pid, (rgb, al, b)) in enumerate(layers.items()):
        if b is None:
            ys, xs = np.nonzero(al > 2)
            b = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        im = Image.fromarray(np.dstack([np.clip(rgb, 0, 255), al])[b[1]:b[3], b[0]:b[2]].astype(np.uint8), "RGBA")
        im.save(os.path.join(OUT, "parts", pid + ".png"), optimize=True)
        rig["parts"].append({"id": pid, "file": pid, "pivot": [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2],
                             "bounds": {"x": b[0], "y": b[1], "w": b[2] - b[0], "h": b[3] - b[1]}})
        print(pid, rig["parts"][-1]["bounds"])
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        im.thumbnail((295, 275))
        sheet.paste(im, (i % 4 * 300, i // 4 * 280), im)
    with open(os.path.join(OUT, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, indent=1)
    if "--preview" in sys.argv:
        sheet.save(sys.argv[sys.argv.index("--preview") + 1])


if __name__ == "__main__":
    main()
