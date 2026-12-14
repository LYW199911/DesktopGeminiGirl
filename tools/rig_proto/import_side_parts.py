"""
Build the side-view (3/4, facing right) 哈Gemi rig pack used while walking.

Input: docs/live2d_rig/parts_out/side_*.png (864x1152 full-canvas RGBA, already aligned to
side_full_ref, see tools/rig_proto/align_parts.py). Each part is cropped to its alpha box and
written to <out>/parts/<id>.png; <out>/rig.json lists bounds, draw order and the joints.

Where the generated parts do not split at a joint, the split is made here:
- the shins fade out above the knee, so the thigh drawn on top hides the join;
- the feet repeat the sock that is also on the shins: only the shoe is kept;
- the near arm is one piece from shoulder to cuff: it is cut at the elbow into an upper and a
  lower part that overlap a little; the far upper arm also reaches the cuff and is cut where
  its own forearm part takes over;
- the tail is one drawing: it is cut into three overlapping segments along its length.
The generated far-eye lashes were a copy of the near eye's and there is no usable far eye
white, so both are made from the near eye: mirrored (the outer corner is on the other side)
and narrowed to the far eye's width, which is what gives the face its 3/4 perspective.
Colours are matched to the front-view parts (see TONE) so she does not change colour on turning.

    python tools/rig_proto/import_side_parts.py            # -> assets/live2d_rig/hagemi_side
    python tools/rig_proto/import_side_parts.py --out <dir>
"""
import argparse
import json
import math
import os
import shutil

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC_DEFAULT = os.path.join(ROOT, "docs", "live2d_rig", "parts_out")
V2 = os.path.join(ROOT, "assets", "live2d_rig", "hagemi_v2")
OUT_DEFAULT = os.path.join(ROOT, "assets", "live2d_rig", "hagemi_side")
W, H = 864, 1152

# Joints (canvas px), measured on the aligned parts.
JOINTS = {
    "hip_near": (414.0, 775.0), "knee_near": (404.0, 935.0), "ankle_near": (385.0, 1050.0),
    "hip_far": (505.0, 790.0), "knee_far": (525.0, 945.0), "ankle_far": (525.0, 1050.0),
    "shoulder_near": (414.0, 565.0), "elbow_near": (404.0, 690.0), "wrist_near": (400.0, 770.0),
    "shoulder_far": (495.0, 570.0), "elbow_far": (566.0, 660.0), "wrist_far": (625.0, 730.0),
    "neck": (497.0, 545.0), "back_hair": (430.0, 210.0), "ahoge": (530.0, 148.0),
    "ear_near": (380.0, 285.0), "ear_far": (560.0, 295.0),
    "tail_1": (368.0, 772.0), "tail_2": (272.0, 822.0), "tail_3": (150.0, 912.0),
    "far_eye": (610.0, 415.0),
}
# Points on each sole: the lowest of them touches the ground.
SOLE_STEP = 12  # soles: bottom outline of each shoe, sampled every SOLE_STEP px (see sole_points)
KNEE_CUT = {"near": 926.0, "far": 938.0}   # shins fade in below this y (over FADE px); drawn over the thigh
FOOT_CUT = {"near": 1036.0, "far": 1030.0}  # feet keep only the shoe (the sock is on the shin)
SHIFT = {"neck": (-22, 0)}                 # the anchored neck sat right of the collar
ELBOW_CUT = 690.0                          # near arm split line
FAR_ELBOW_CUT = 676.0                      # far upper arm fades out below this y
TAIL_CUTS = (255.0, 140.0)                 # x where tail_1 | tail_2 | tail_3 meet
FAR_SHADE = {"thigh_far": (0.975, 0.965, 0.985), "shin_far": (0.975, 0.965, 0.985), "foot_far": (0.78, 0.78, 0.85)}
# The far leg is drawn a little darker and cooler (multiplied per RGB channel), so when it passes behind the near leg it reads as being behind
# it, not as a second heel sticking out of the same shoe.
FAR_EYE_SQUASH = 0.42                      # far eye width / near eye width
# Open mouths were drawn front-on; in 3/4 view the far half (toward the far cheek) is
# foreshortened. Each column is squeezed horizontally from scale 1 at the near end to
# MOUTH_FAR at the far end (the top edge stays level), and the bottom of the far end rises by
# MOUTH_RISE of the height, following the jaw. The result is clipped to the face.
MOUTH_3Q = ("mouth_a", "mouth_happy")
MOUTH_FAR = 0.45
MOUTH_RISE = 0.12
FADE = 16.0
OFFSET_X = -24.0  # centre the feet on the front view's centre line (x 432)

# Draw order, back to front: (id, source file stem)
LAYERS = [
    ("tail_3", "tail"), ("tail_2", "tail"), ("tail_1", "tail"),
    ("back_hair", "back_hair"), ("ear_far", "ear_far"),
    ("arm_far", "arm_far_upper"), ("arm_far_lower", "arm_far_lower"), ("hand_far", "hand_far"),
    ("foot_far", "foot_far"), ("thigh_far", "leg_far_thigh"), ("shin_far", "leg_far_shin"),
    ("foot_near", "foot_near"), ("thigh_near", "leg_near_thigh"), ("shin_near", "leg_near_shin"),
    ("skirt_back", "skirt_back"),
    ("neck", "neck"), ("torso", "torso"), ("skirt_front", "skirt_front"),
    ("face_base", "face_base"), ("collar", "full_ref"), ("blush", "blush"),
    ("eye_far_sclera", "eye_near_sclera"), ("eye_far_iris", "eye_far_iris"),
    ("eye_far_lashes", "eye_near_lashes"),
    ("eye_far_half", "eye_far_half"), ("eye_far_closed", "eye_far_closed"),
    ("eye_near_sclera", "eye_near_sclera"), ("eye_near_iris", "eye_near_iris"),
    ("eye_near_lashes", "eye_near_lashes"),
    ("eye_near_closed", "eye_near_closed"), ("eye_near_half", "eye_near_half"),
    ("brow_far", "brow_far"), ("brow_near", "brow_near"),
    ("mouth_closed", "mouth_closed"), ("mouth_a", "mouth_a"), ("mouth_happy", "mouth_happy"),
    ("mouth_o", "mouth_o"),
    ("ear_near", "ear_near"), ("ahoge", "ahoge"), ("bangs_front", "bangs_front"),
    ("hair_bun_near", "hair_bun_near"), ("hair_clip_star", "hair_clip_star"),
    ("arm_near_lower", "arm_near_upper"), ("arm_near_upper", "arm_near_upper"), ("hand_near", "hand_near"),
]
OVERLAYS = {"eye_near_closed", "eye_near_half", "eye_far_half", "eye_far_closed",
            "mouth_a", "mouth_happy", "mouth_o", "blush"}


def ramp_y(y0: float, y1: float) -> np.ndarray:
    """Per-row weight going 0 -> 1 between y0 and y1 (shape H x 1)."""
    y = np.arange(H, dtype=np.float32)[:, None]
    return np.clip((y - y0) / (y1 - y0), 0.0, 1.0)


def ramp_x(x0: float, x1: float) -> np.ndarray:
    """Per-column weight going 0 -> 1 between x0 and x1 (shape 1 x W)."""
    x = np.arange(W, dtype=np.float32)[None, :]
    return np.clip((x - x0) / (x1 - x0), 0.0, 1.0)


# --- colour matching ------------------------------------------------------------------------
# The side parts were drawn from a different reference than the front set: hair, tail and the
# dark navy cloth came out greyer (and the back hair / tail darker) than in the front view, so
# the character changed colour when she turned. Each listed side part is pulled toward the
# matching front parts in CIELAB: within its colour band, lightness is shifted and chroma
# scaled so the band's median matches the front median (and the tail's hue is turned), which
# keeps the part's own shading. Front files are read from the same --src folder.
TONE = {
    # side stem: (band, [front part stems], match hue)
    "back_hair": ("hair", ["back_hair_center", "back_hair_L", "back_hair_R"], False),
    "bangs_front": ("hair", ["bangs_front"], False),
    "hair_bun_near": ("hair", ["hair_bun_L", "hair_bun_R"], False),
    "ahoge": ("hair", ["ahoge"], False),
    "ear_near": ("hair", ["bangs_front"], False),
    "ear_far": ("hair", ["bangs_front"], False),
    "tail": ("hair", ["tail_1", "tail_2", "tail_3"], True),
    "torso": ("navy", ["torso"], False),
    "skirt_front": ("navy", ["torso"], False),
    "skirt_back": ("navy", ["torso"], False),
    "arm_far_upper": ("navy", ["torso"], False),
    "arm_far_lower": ("navy", ["torso"], False),
    "arm_near_upper": ("navy", ["torso"], False),
    "neck": ("all", ["neck"], False),
    "eye_far_iris": ("all", ["eye_L_iris"], False),
}


def srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float32) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], np.float32)
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], -1)


def lab_to_srgb(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16.0) / 116.0
    f = np.stack([fy + lab[..., 1] / 500.0, fy, fy - lab[..., 2] / 200.0], -1)
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16.0 / 116.0) / 7.787) * np.array([0.95047, 1.0, 1.08883], np.float32)
    m = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]], np.float32)
    c = np.clip(xyz @ m.T, 0.0, 1.0)
    c = np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)
    return np.clip(c * 255.0 + 0.5, 0, 255).astype(np.uint8)


def band_weight(lab: np.ndarray, band: str) -> np.ndarray:
    """0..1 weight of each pixel belonging to the colour band (soft edges, no seams)."""
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    C = np.hypot(a, b)
    hue = (np.degrees(np.arctan2(b, a)) + 360.0) % 360.0
    if band == "hair":   # violet-blue to pink hair / fur (LAB hue ~270..360)
        return (np.clip((C - 12.0) / 10.0, 0, 1) * np.clip((L - 25.0) / 10.0, 0, 1)
                * np.clip((hue - 250.0) / 12.0, 0, 1) * np.clip((372.0 - np.where(hue < 60, hue + 360, hue)) / 12.0, 0, 1))
    if band == "navy":   # the dark blue cloth
        return np.clip((42.0 - L) / 10.0, 0, 1) * np.clip((C - 8.0) / 8.0, 0, 1)
    return np.ones_like(L)


def band_stats(lab: np.ndarray, w: np.ndarray):
    k = w > 0.9
    if k.sum() < 50:
        return None
    sel = lab[k]
    C = np.hypot(sel[:, 1], sel[:, 2])
    # circular median-ish hue via mean of unit vectors
    ang = np.arctan2(np.mean(sel[:, 2] / np.maximum(C, 1e-3)), np.mean(sel[:, 1] / np.maximum(C, 1e-3)))
    return float(np.median(sel[:, 0])), float(np.median(C)), float(ang)


_FRONT = {}


def front_stats(stems, band, src):
    key = (tuple(stems), band)
    if key not in _FRONT:
        labs, ws = [], []
        for s in stems:
            im = np.array(Image.open(os.path.join(src, s + ".png")).convert("RGBA"))
            m = im[..., 3] > 240
            lab = srgb_to_lab(im[..., :3][m])
            labs.append(lab)
            ws.append(band_weight(lab, band))
        _FRONT[key] = band_stats(np.concatenate(labs), np.concatenate(ws))
    return _FRONT[key]


def tone_match(img: np.ndarray, stem: str, src: str) -> np.ndarray:
    if stem not in TONE:
        return img
    band, fronts, hue = TONE[stem]
    target = front_stats(fronts, band, src)
    m = img[..., 3] > 0
    lab = srgb_to_lab(img[..., :3][m])
    w = band_weight(lab, band)
    cur = band_stats(lab[img[..., 3][m] > 240], w[img[..., 3][m] > 240])
    if target is None or cur is None:
        return img
    dL = target[0] - cur[0]
    k = target[1] / max(cur[1], 1e-3)
    rot = (target[2] - cur[2]) if hue else 0.0
    rot = (rot + math.pi) % (2 * math.pi) - math.pi
    cr, sr = np.cos(rot * w), np.sin(rot * w)
    a, b = lab[:, 1], lab[:, 2]
    scale = 1.0 + w * (k - 1.0)
    na = (a * cr - b * sr) * scale
    nb = (a * sr + b * cr) * scale
    lab = np.stack([lab[:, 0] + w * dL, na, nb], -1)
    out = img.copy()
    out[..., :3][m] = lab_to_srgb(lab)
    return out


_LOADED = {}


def load(stem: str, src: str) -> np.ndarray:
    """Side part `stem` on the full canvas, colour-matched to the front set (see TONE)."""
    if stem not in _LOADED:
        im = Image.open(os.path.join(src, "side_%s.png" % stem)).convert("RGBA")
        if im.size != (W, H):
            im = im.resize((W, H), Image.LANCZOS)
        _LOADED[stem] = tone_match(np.array(im), stem, src)
    return _LOADED[stem].copy()


def far_from_near(img: np.ndarray, iris_near: np.ndarray, iris_far: np.ndarray) -> np.ndarray:
    """Near-eye layer -> far-eye layer: mirrored, narrowed, moved onto the far iris.

    Offsets are kept relative to each eye's iris, so lashes and white sit on the far iris the
    way they sit on the near one (mirrored, and squashed horizontally)."""
    def box(a):
        ys, xs = np.nonzero(a[..., 3] > 16)
        return xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    x0, x1, y0, y1 = box(img)
    nx0, nx1, ny0, _ = box(iris_near)
    fx0, fx1, fy0, _ = box(iris_far)
    piece = Image.fromarray(img[y0:y1, x0:x1]).transpose(Image.FLIP_LEFT_RIGHT)
    w = max(1, round(piece.width * FAR_EYE_SQUASH))
    piece = piece.resize((w, piece.height), Image.LANCZOS)
    # centre offset from the iris, mirrored and squashed
    off = ((x0 + x1) / 2 - (nx0 + nx1) / 2) * -FAR_EYE_SQUASH
    cx = (fx0 + fx1) / 2 + off
    out = Image.new("RGBA", (W, H))
    out.alpha_composite(piece, (int(round(cx - w / 2)), int(y0 + (fy0 - ny0))))
    return np.array(out)


def mouth_3q(img: np.ndarray, face_alpha: np.ndarray) -> np.ndarray:
    """Front-view mouth -> 3/4 mouth: the near (left) end keeps its size, the far end narrows."""
    ys, xs = np.nonzero(img[..., 3] > 8)
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    w, h = float(x1 - x0), float(y1 - y0)
    k = (1.0 - MOUTH_FAR) / 2.0           # g(u) = u - k u^2: slope 1 at u=0, MOUTH_FAR at u=1
    out_w = int(np.ceil(w * (1.0 - k)))
    ox = np.arange(out_w, dtype=np.float32)
    u = (1.0 - np.sqrt(np.maximum(0.0, 1.0 - 4.0 * k * ox / w))) / (2.0 * k)   # source position 0..1
    yy = np.arange(y0, y1, dtype=np.float32)[:, None]
    bot = y1 - MOUTH_RISE * h * u[None, :]                                   # per-column bottom
    sy = y0 + (yy - y0) * (h / (bot - y0))
    sx = np.broadcast_to(x0 + u[None, :] * (w - 1.0), sy.shape)
    valid = sy <= y1 - 1
    src = img.astype(np.float32)
    xi, yi = np.clip(sx.astype(int), 0, W - 2), np.clip(sy.astype(int), 0, H - 2)
    fx, fy = (sx - xi)[..., None], (sy - yi)[..., None]
    col = (src[yi, xi] * (1 - fx) * (1 - fy) + src[yi, xi + 1] * fx * (1 - fy)
           + src[yi + 1, xi] * (1 - fx) * fy + src[yi + 1, xi + 1] * fx * fy)
    out = np.zeros_like(img)
    out[y0:y1, x0:x0 + out_w] = np.clip(np.where(valid[..., None], col, 0.0), 0, 255).astype(np.uint8)
    out[..., 3] = (out[..., 3].astype(np.float32) * face_alpha / 255.0).astype(np.uint8)
    return out


def sole_points(img: np.ndarray) -> list:
    """Bottom outline of a shoe layer: the rig pins the lowest of these points to the floor."""
    m = img[..., 3] > 128
    cols = np.nonzero(m.any(0))[0]
    pts = []
    for x in range(int(cols.min()) + 4, int(cols.max()) - 3, SOLE_STEP):
        ys = np.nonzero(m[:, x])[0]
        if len(ys):
            pts.append([float(x), float(ys.max())])
    return pts


def collar(src: str) -> np.ndarray:
    """The high collar (navy panels, gold clasp, silver chain) cut out of side_full_ref.

    The generated torso left it out, so the throat was bare. Pixels in the collar box that are
    dark navy, gold or silver are kept (gaps between them closed), skin is dropped."""
    ref = load("full_ref", src)
    lab = srgb_to_lab(ref[..., :3])
    L, C = lab[..., 0], np.hypot(lab[..., 1], lab[..., 2])
    hue = (np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) + 360.0) % 360.0
    gold = (hue > 40) & (hue < 90) & (C > 25) & (L > 35) & (L < 80)
    silver = (L > 68) & (C < 9)
    silver[588:, :] = False   # the pendant star below belongs to the torso part
    silver[:, 535:] = False   # shoulder fur
    skin = (L > 62) & (C > 4) & ((hue < 95) | (hue > 345)) & ~gold
    box = np.zeros(L.shape, bool)
    box[521:606, 448:552] = True

    def img(m):
        return Image.fromarray((m * 255).astype(np.uint8))
    m = ((L < 42) | gold | silver) & box
    m = (np.array(img(m).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))) > 0) & box & ~skin
    m = np.array(img(m).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))) > 0
    al = np.array(img(m).filter(ImageFilter.GaussianBlur(0.6)), np.float32) / 255.0
    out = ref.copy()
    out[..., 3] = (al * ref[..., 3]).astype(np.uint8)
    return tone_match(out, "torso", src)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC_DEFAULT)
    ap.add_argument("--out", default=OUT_DEFAULT)
    a = ap.parse_args()
    pdir = os.path.join(a.out, "parts")
    if os.path.isdir(pdir):
        shutil.rmtree(pdir)
    os.makedirs(pdir)

    iris_near, iris_far = load("eye_near_iris", a.src), load("eye_far_iris", a.src)
    out_parts = []
    soles = {}
    for z, (pid, stem) in enumerate(LAYERS):
        img = collar(a.src) if pid == "collar" else load(stem, a.src)
        if pid in FAR_SHADE:
            img = img.copy()
            img[..., :3] = (img[..., :3].astype(np.float32) * np.array(FAR_SHADE[pid], np.float32)).astype(np.uint8)
        if pid in SHIFT:
            img = np.roll(img, SHIFT[pid], axis=(1, 0))
        if pid in ("eye_far_sclera", "eye_far_lashes"):
            img = far_from_near(img, iris_near, iris_far)
        if pid in MOUTH_3Q:  # foreshortened toward the far cheek, never past the cheek line
            face = Image.fromarray(load("face_base", a.src)[..., 3]).filter(ImageFilter.MinFilter(7))
            img = mouth_3q(img, np.asarray(face, np.float32))
        if pid == "eye_far_sclera":  # the eye white must not show past the cheek line
            face = Image.fromarray(load("face_base", a.src)[..., 3]).filter(ImageFilter.MinFilter(9))
            img[..., 3] = (img[..., 3].astype(np.float32) * np.asarray(face, np.float32) / 255.0).astype(np.uint8)
        if pid == "ear_near":  # extend purple root fur behind ear so wobbling stays tucked under bangs_front
            from PIL import ImageDraw
            ys_e, xs_e = np.nonzero(img[..., 3] > 180)
            if len(xs_e):
                low_mask = (ys_e >= ys_e.max() - 45)
                purp = img[ys_e[low_mask], xs_e[low_mask], :3]
                p_sel = purp[purp[:, 2].astype(int) > purp[:, 0].astype(int) + 15]
                med = np.median(p_sel if len(p_sel) else purp, axis=0).astype(int)
                fill_col = (int(med[0]), int(med[1]), int(med[2]), 255)
                root_bg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                rd = ImageDraw.Draw(root_bg)
                bx0, bx1 = int(xs_e[low_mask].min()) + 6, int(xs_e.max()) + 20
                by0, by1 = int(ys_e.min()) + 75, min(H - 1, int(ys_e.max()) + 24)
                rd.rounded_rectangle([bx0, by0, bx1, by1], radius=24, fill=fill_col)
                root_bg.alpha_composite(Image.fromarray(img, "RGBA"))
                img = np.array(root_bg)
        img = img.astype(np.float32)
        al = img[..., 3]
        if pid == "arm_near_upper":
            al *= 1.0 - ramp_y(ELBOW_CUT + 8, ELBOW_CUT + 8 + FADE)
        elif pid == "arm_near_lower":
            al *= ramp_y(ELBOW_CUT - 24, ELBOW_CUT - 24 + FADE)
        elif pid == "arm_far":
            al *= 1.0 - ramp_y(FAR_ELBOW_CUT, FAR_ELBOW_CUT + FADE)
        elif pid == "tail_1":
            al *= ramp_x(TAIL_CUTS[0] - FADE, TAIL_CUTS[0])
        elif pid == "tail_2":
            al *= ramp_x(TAIL_CUTS[1] - FADE, TAIL_CUTS[1]) * (1.0 - ramp_x(TAIL_CUTS[0] + 20, TAIL_CUTS[0] + 20 + FADE))
        elif pid == "face_base":
            al *= ramp_y(255.0, 275.0)
        elif pid == "tail_3":
            al *= 1.0 - ramp_x(TAIL_CUTS[1] + 20, TAIL_CUTS[1] + 20 + FADE)
        img = np.clip(img, 0, 255).astype(np.uint8)
        if pid in ("foot_near", "foot_far"):
            soles[pid[5:]] = sole_points(img)
        img[img[..., 3] < 4] = 0  # drop near-invisible noise so the crop stays tight
        ys, xs = np.nonzero(img[..., 3] > 0)
        if not len(xs):
            raise SystemExit("empty part: " + pid)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        Image.fromarray(img[y0:y1, x0:x1]).save(os.path.join(pdir, pid + ".png"), optimize=True)
        out_parts.append({"id": pid, "zIndex": z, "overlay": pid in OVERLAYS,
                          "bounds": {"x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)}})
    rig = {"schema": "hagemi-side-1", "canvasWidth": W, "canvasHeight": H, "offsetX": OFFSET_X,
           "joints": {k: [round(c, 1) for c in v] for k, v in JOINTS.items()},
           "soles": soles,
           "parts": out_parts}
    with open(os.path.join(a.out, "rig.json"), "w", encoding="utf-8") as f:
        json.dump(rig, f, ensure_ascii=False, indent=1)
    lic = os.path.join(V2, "LICENSE.md")
    if os.path.exists(lic):
        shutil.copy(lic, os.path.join(a.out, "LICENSE.md"))
    print("wrote %d parts to %s" % (len(out_parts), a.out))


if __name__ == "__main__":
    main()
