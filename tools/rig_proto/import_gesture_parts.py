"""Cut the gesture pack (assets/live2d_rig/hagemi_gesture) out of whole-figure pose drawings.

Each drawing in docs/live2d_rig/new_parts/poses is the resting figure with one thing changed, on
flat green, pixel-aligned with the 864x1152 rig canvas. For every part there is a hand-traced
outline a few px outside the drawn one; the strip between the two (hair, dress, green) is flooded
away from the outside up to the part's own dark ink line, so the edge follows the drawing.

    python tools/rig_proto/import_gesture_parts.py [--preview out.png]

Needs numpy + Pillow + PyQt6 (the armless figure used for comparison is drawn by the rig itself).
"""
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
POSES = os.path.join(ROOT, "docs", "live2d_rig", "new_parts", "poses")
GUIDES = os.path.join(ROOT, "docs", "live2d_rig", "new_parts", "_guides")
OUT = os.path.join(ROOT, "assets", "live2d_rig", "hagemi_gesture")
W, H = 864, 1152


def zoomed(scale, ox, oy, pts):
    """Outline traced on an enlarged crop -> canvas px."""
    return [(x / scale + ox, y / scale + oy) for x, y in pts]


def a(pts):
    return zoomed(1330 / 784, 40, 300, pts)


def b(pts):
    return zoomed(1330 / 664, 100, 420, pts)


# id -> source drawing, outline, keep (areas never flooded: hair baked in behind the real strands),
# pivot (shoulder / base), mirror (also emit the _L twin by mirroring), extend (outline to grow into)
PARTS = {
    "wave_L": dict(src="arm_L_raise", pivot=(530, 592), poly=a([
        (785, 560), (795, 500), (806, 478), (825, 455), (855, 455), (885, 470), (903, 450), (925, 412), (965, 398),
        (998, 385), (1000, 365), (990, 342), (985, 325), (1000, 315), (1032, 328), (1040, 298), (1060, 282),
        (1080, 292), (1096, 296), (1116, 303), (1112, 328), (1132, 332), (1138, 350), (1122, 364), (1140, 378),
        (1128, 394), (1097, 397), (1078, 425), (1083, 436), (1074, 478), (1070, 500), (1072, 542), (1047, 583),
        (1000, 608), (945, 630), (900, 615), (850, 611), (826, 592), (826, 582), (795, 580)])),
    "cheer_R": dict(src="arm_up", pivot=(352, 588), mirror=True, poly=a([
        (290, 895), (272, 902), (262, 930), (248, 940), (236, 862), (215, 855), (202, 872), (190, 875), (170, 872),
        (162, 890), (170, 903), (152, 901), (143, 912), (155, 932), (176, 942), (153, 948), (140, 962), (156, 976),
        (195, 979), (211, 1000), (206, 1022), (218, 1056), (226, 1070), (218, 1095), (218, 1132), (238, 1164),
        (290, 1204), (345, 1234), (385, 1252), (420, 1262), (452, 1290), (470, 1300), (500, 1294), (548, 1314),
        (562, 1270), (562, 1212), (530, 1204), (532, 1182), (510, 1172), (480, 1180), (440, 1130), (350, 1090),
        (292, 1048), (288, 1000), (285, 960)]),
        keep=a([(345, 1225), (385, 1244), (452, 1280), (474, 1290), (500, 1284), (543, 1304), (556, 1270), (556, 1217), (528, 1210),
                (500, 1180), (440, 1130), (350, 1090), (300, 1060), (330, 1140), (350, 1180)]), pockets=[(159, 350)],
        dy=-800),
    "hip_R": dict(src="arm_hip", pivot=(350, 592), mirror=True, poly=b([
        (394, 355), (392, 328), (430, 306), (470, 306), (482, 303), (528, 385), (503, 426), (484, 441), (493, 470),
        (493, 522), (523, 538), (540, 565), (525, 615), (492, 639), (470, 629), (440, 629), (400, 629), (384, 615),
        (335, 609), (309, 577), (296, 530), (294, 468), (306, 455), (310, 408), (345, 357)]),
        keep=b([(318, 455), (318, 410), (350, 362), (365, 375), (345, 440), (330, 460)])),
    "heart": dict(src="hands_heart", pivot=(432, 600), dy=-800, poly=b([
        (394, 1162), (428, 1131), (470, 1131), (482, 1150), (500, 1146), (530, 1125), (553, 1106), (600, 1081),
        (632, 1076), (665, 1096), (700, 1076), (742, 1086), (783, 1107), (806, 1130), (830, 1150), (848, 1152),
        (862, 1131), (897, 1129), (934, 1158), (936, 1198), (984, 1213), (980, 1240), (989, 1280), (989, 1322),
        (974, 1362), (947, 1388), (900, 1399), (860, 1394), (808, 1374), (783, 1348), (777, 1298), (740, 1298),
        (742, 1240), (720, 1232), (665, 1236), (610, 1232), (588, 1240), (590, 1298), (551, 1298), (548, 1348),
        (522, 1378), (470, 1399), (420, 1399), (368, 1374), (346, 1332), (338, 1280), (350, 1240), (344, 1213),
        (392, 1203)]),
        keep=b([(600, 1170), (625, 1130), (665, 1145), (705, 1130), (728, 1170), (700, 1215), (665, 1232), (630, 1215)])),
    "chin_R": dict(src="arm_R_chin", pivot=(345, 600), poly=a([
        (452, 345), (457, 327), (480, 319), (512, 322), (543, 343), (544, 360), (573, 383), (576, 403), (592, 425),
        (593, 480), (602, 510), (592, 565), (586, 594), (556, 622), (527, 648), (490, 663), (442, 664), (430, 645),
        (408, 602), (411, 550), (426, 530), (421, 490), (437, 462), (483, 447), (487, 412), (477, 387), (459, 371)])),
    "shy_R": dict(src="hands_cover_face", pivot=(345, 600), mirror=True, dy=-800, poly=a([
        (443, 1060), (454, 1052), (475, 1095), (486, 1055), (500, 1045), (517, 1048), (523, 1095), (540, 1080),
        (557, 1088), (543, 1140), (559, 1180), (564, 1200), (569, 1225), (559, 1270), (564, 1320), (549, 1370),
        (544, 1412), (500, 1444), (455, 1454), (421, 1437), (396, 1400), (401, 1360), (411, 1330), (401, 1290),
        (411, 1253), (457, 1227), (461, 1205), (481, 1212), (451, 1165), (438, 1120)]),
        keep=a([(448, 1066), (456, 1062), (473, 1104), (482, 1104), (491, 1062), (501, 1052), (512, 1056), (517, 1104),
                (530, 1110), (545, 1088), (551, 1096), (538, 1142), (552, 1182), (557, 1204), (561, 1226), (553, 1268),
                (470, 1245), (466, 1208), (486, 1204), (458, 1162), (446, 1120)])),
    "point_R": dict(src="arm_R_point", pivot=(352, 588), poly=b([
        (-54, 268), (0, 280), (40, 288), (92, 281), (143, 281), (148, 246), (200, 228), (270, 236), (322, 251),
        (345, 254), (430, 256), (480, 254), (500, 268), (548, 258), (545, 372), (497, 364), (492, 380), (482, 394),
        (440, 399), (415, 414), (390, 416), (330, 434), (270, 454), (210, 459), (167, 443), (151, 412), (98, 409),
        (60, 396), (26, 384), (10, 332), (-8, 322), (-54, 304)]),
        keep=b([(235, 446), (240, 370), (255, 300), (280, 244), (345, 256), (440, 260), (484, 262), (540, 266), (538, 362), (488, 356), (425, 330), (400, 400), (320, 430)])),
    "ear_droop_R": dict(src="head_fin_droop", pivot=(290, 235), mirror=True, poly=[
        (140, 203), (170, 188), (200, 180), (250, 155), (280, 143), (315, 142), (337, 147), (310, 168), (285, 190),
        (262, 222), (244, 250), (231, 275), (218, 275), (216, 267), (200, 262), (185, 254), (165, 238), (145, 220)],
        extend=[(337, 147), (360, 155), (320, 190), (285, 230), (262, 275), (235, 285), (225, 270), (238, 250), (255, 222), (278, 190), (303, 168), (325, 147)]),
    "ear_flat_R": dict(src="head_fin_flat", pivot=(290, 235), mirror=True, poly=[
        (152, 192), (190, 182), (230, 167), (270, 153), (300, 147), (337, 149), (310, 168), (285, 192), (262, 225),
        (246, 250), (234, 262), (222, 260), (205, 250), (185, 238), (165, 218), (154, 208)],
        extend=[(337, 149), (360, 155), (320, 190), (285, 230), (262, 275), (235, 272), (228, 258), (240, 250), (255, 225), (278, 192), (303, 168), (325, 149)]),
    "tail_puff": dict(src="tail_3_puff", pivot=(582, 845), poly=[
        (640, 858), (660, 857), (675, 862), (687, 854), (698, 845), (705, 842), (712, 830), (722, 815), (735, 815),
        (740, 804), (760, 806), (775, 795), (788, 808), (798, 816), (804, 833), (807, 862), (816, 870), (800, 890),
        (803, 912), (790, 936), (765, 946), (738, 974), (720, 966), (700, 974), (672, 968), (660, 960), (640, 940),
        (625, 944), (608, 948), (598, 938), (570, 908), (615, 884), (645, 880)],
        holes=[[(608, 866), (640, 864), (650, 884), (646, 900), (668, 930), (650, 976), (638, 974), (626, 948), (610, 944), (626, 912), (612, 896)]],
        dark_ok=True),
    "S:ear_flat_near": dict(src="side_ear_flat", pivot=(385, 215), poly=[
        (239, 168), (300, 151), (350, 137), (375, 129), (420, 119), (470, 128), (440, 148), (410, 180), (385, 215),
        (366, 246), (345, 250), (326, 254), (318, 246), (293, 236), (270, 218), (253, 200), (240, 185)],
        extend=[(460, 126), (480, 150), (430, 200), (395, 262), (365, 262), (358, 246), (378, 213), (403, 180), (433, 148)]),
    "S:ear_flat_far": dict(src="side_ear_flat", pivot=(600, 200), poly=[
        (592, 142), (622, 152), (655, 170), (687, 182), (685, 202), (664, 216), (652, 194), (644, 186), (630, 192), (612, 168)],
        extend=[(592, 142), (575, 150), (600, 215), (640, 240), (662, 214), (650, 192), (630, 186), (615, 162)]),
    "S:tail_puff": dict(src="side_tail_3_puff", pivot=(330, 850), poly=[
        (8, 845), (20, 846), (28, 815), (36, 802), (60, 806), (85, 818), (98, 812), (108, 835), (120, 845), (138, 840),
        (150, 855), (170, 848), (190, 836), (228, 818), (232, 810), (255, 800), (262, 779), (300, 771), (292, 800),
        (270, 825), (258, 846), (278, 862), (298, 875), (300, 895), (284, 920), (280, 940), (262, 936), (246, 964),
        (226, 958), (208, 983), (182, 988), (140, 998), (118, 984), (104, 994), (95, 976), (60, 975), (62, 955),
        (40, 952), (45, 938), (20, 934), (30, 920), (15, 890), (8, 885), (18, 870)], dark_ok=True),
    "S:body_hug": dict(src="side_arm_hug", ref="floor", pivot=(395, 1000), poly=[
        (376, 828), (424, 820), (432, 836), (470, 842), (484, 856), (496, 855), (512, 868), (522, 878), (560, 880),
        (612, 879), (642, 893), (657, 922), (660, 945), (649, 965), (652, 985), (656, 998), (667, 1030), (682, 1046),
        (692, 1041), (702, 1063), (714, 1080), (706, 1092), (730, 1113), (730, 1152), (584, 1152), (584, 1128),
        (565, 1122), (545, 1127), (527, 1140), (505, 1136), (505, 1152), (334, 1152), (350, 1110), (362, 1077),
        (330, 1077), (324, 1066), (343, 1034), (370, 1000), (363, 980), (350, 956), (338, 920), (338, 903), (345, 870),
        (365, 845)],
        keep=[(380, 832), (430, 828), (480, 862), (470, 900), (390, 905), (350, 900), (350, 872), (370, 846)]),
    "S:body_laptop": dict(src="side_laptop_type", ref="floor", pivot=(395, 1000), poly=[
        (376, 828), (424, 818), (432, 833), (470, 848), (487, 878), (505, 891), (508, 907), (560, 915), (573, 932),
        (622, 940), (636, 888), (650, 880), (765, 860), (781, 871), (778, 887), (738, 1012), (736, 1020), (745, 1016),
        (770, 1008), (807, 1010), (815, 1035), (812, 1082), (797, 1100), (794, 1133), (750, 1134), (734, 1130),
        (727, 1152), (566, 1152), (555, 1142), (528, 1139), (505, 1135), (500, 1152), (334, 1152), (350, 1110),
        (362, 1074), (330, 1074), (324, 1063), (363, 1014), (358, 1000), (343, 980), (343, 972), (329, 960),
        (326, 930), (332, 912), (322, 895), (322, 875), (338, 860), (362, 858)],
        keep=[(380, 832), (430, 828), (480, 872), (470, 900), (390, 900), (350, 890), (345, 872), (370, 850)]),
}
# Cut out of a finished part into its own layer (the gap is filled from its surroundings):
# new id -> (from, outline, pivot)
SPLIT = {
    "wave_hand_L": ("wave_L", a([(972, 400), (1000, 385), (985, 345), (980, 310), (1060, 278), (1145, 300), (1145, 400),
                                 (1098, 400), (1075, 424), (1030, 402)]), (650, 541)),
    "S:hand_type_near": ("S:body_laptop", [(484, 978), (520, 974), (562, 990), (562, 1030), (520, 1030), (482, 1022)], (488, 1002)),
    "S:hand_type_far": ("S:body_laptop", [(552, 966), (575, 954), (600, 958), (614, 975), (612, 1000), (575, 1001), (550, 982)], (558, 980)),
}


def poly_mask(pts, dy=0.0, scale=1.0):
    m = Image.new("L", (W, H))
    ImageDraw.Draw(m).polygon([(x, y) for x, y in pts], fill=255)
    return np.asarray(m) > 127


def grow(m, n=1):
    for _ in range(n):
        o = m.copy()
        o[1:] |= m[:-1]; o[:-1] |= m[1:]; o[:, 1:] |= m[:, :-1]; o[:, :-1] |= m[:, 1:]
        m = o
    return m


def shrink(m, n=1):
    return ~grow(~m, n)


def biggest(m):
    """Largest 4-connected blob (plus nothing else)."""
    best, left = np.zeros_like(m), m.copy()
    while left.any():
        ys, xs = np.nonzero(left)
        seed = np.zeros_like(m); seed[ys[0], xs[0]] = True
        blob = flood(seed, left)
        if blob.sum() > best.sum():
            best = blob
        left &= ~blob
        if left.sum() <= best.sum():
            break
    return best


def flood(seed, allowed):
    cur = seed & allowed
    ys, xs = np.nonzero(cur)
    stack = list(zip(ys.tolist(), xs.tolist()))
    al = allowed
    while stack:
        y, x = stack.pop()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < H and 0 <= nx < W and al[ny, nx] and not cur[ny, nx]:
                cur[ny, nx] = True
                stack.append((ny, nx))
    return cur


def fill_from(rgb, valid, want):
    """Grow the colours of `valid` pixels outward until `want` is covered."""
    rgb, valid = rgb.astype(float).copy(), valid.copy()
    while (want & ~valid).any():
        acc, n = np.zeros_like(rgb), np.zeros(valid.shape)
        for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)):
            v = np.roll(valid, d, ax); acc += np.roll(rgb, d, ax) * v[..., None]; n += v
        new = want & ~valid & (n > 0)
        if not new.any():
            break
        rgb[new] = acc[new] / n[new][:, None]
        valid |= new
    return rgb


def render_figure(side, arms):
    """The resting figure drawn by the rig's own parts on green, optionally without arms."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, ROOT)
    from PyQt6.QtGui import QColor, QImage, QPainter, QTransform
    from PyQt6.QtWidgets import QApplication
    render_figure.app = QApplication.instance() or QApplication([])
    import ui.live2d_rig as rig_mod
    rig = rig_mod.HagemiRig()
    rig.prepare(1.0)
    im = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(QColor(0, 255, 0))
    p = QPainter(im)
    ov = {x["id"] for x in rig.side["parts"] if x["overlay"]} if side else rig.overlays
    for pid in (rig.side_order if side else rig.order):
        if pid in ov or pid.endswith("_closed") or (not arms and pid.startswith(("arm_", "hand_"))):
            continue
        rig._draw(p, ("S:" if side else "") + pid, QTransform())
    p.end()
    im = im.convertToFormat(QImage.Format.Format_RGB888)
    ptr = im.constBits(); ptr.setsize(im.sizeInBytes())
    return np.frombuffer(ptr, np.uint8).reshape(H, im.bytesPerLine())[:, :W * 3].reshape(H, W, 3).astype(float)


def load(path):
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (0, 255, 0, 255))
    bg.alpha_composite(im)
    return np.asarray(bg.convert("RGB")).astype(float)


def is_green(c):
    return c[..., 1] > np.maximum(c[..., 0], c[..., 2]) + 12


def cut(spec, plain, ref):
    img = load(os.path.join(POSES, spec["src"] + ".png"))
    d = np.abs(img - ref).max(2)
    same = (d < 18) & ~is_green(ref) & ~is_green(img)
    img = img - np.median((img - ref)[same], axis=0)        # undo the drawing tool's slight colour drift
    img = np.clip(img, 0, 255)
    dy = spec.get("dy", 0)
    def pts(q):
        # zoomed outlines of the lower picture of a pair carry its 800 px offset
        s = 1330 / 784 if spec["src"] in ("arm_up", "hands_cover_face") else 1330 / 664
        return [(x, y + dy / s) for x, y in q] if dy else q
    area = poly_mask(pts(spec["poly"]))
    keep = poly_mask(pts(spec["keep"])) if "keep" in spec else np.zeros_like(area)
    r, g, bl = img[..., 0], img[..., 1], img[..., 2]
    luma = 0.3 * r + 0.59 * g + 0.11 * bl
    hair = (bl > 125) & (bl - g > 38) & (r < bl + 25)
    unchanged = np.abs(img - plain).max(2) < 26
    green = is_green(img)
    if spec.get("dark_ok"):      # tail: only green goes, the fur itself is hair-coloured
        back = green
    else:
        ink = luma < 92
        back = green | ((hair | unchanged) & ~ink)
    if spec["src"].startswith(("head_fin", "side_ear")):
        back = green
    ring = area & ~shrink(area, 2)
    gone = flood(ring & back, area & back) & ~keep
    # hair lines left standing inside the flooded strip: drop everything thinner than ~4 px
    m = area & ~gone
    if not spec.get("dark_ok"):
        op = grow(shrink(m, 2), 3) & m
        m = op | (keep & area)
    for x, y in spec.get("pockets", ()):     # background showing between fingers
        seed = np.zeros_like(m); seed[y - 3:y + 4, x - 3:x + 4] = True
        m &= ~flood(seed & hair, hair)
    m = biggest(m)
    edge = np.zeros_like(m); edge[0] = edge[-1] = True; edge[:, 0] = edge[:, -1] = True
    hole = np.zeros_like(m)
    m = ~flood(edge, ~m)      # close pinholes
    for h in spec.get("holes", ()):
        hole |= poly_mask(h)
    m &= ~green
    solid = shrink(m, 1) & ~green & ~hole
    rgb = fill_from(img, solid | (m & ~green & ~hole & ~grow(green, 1)), grow(m, 3))
    if "extend" in spec:
        ext = poly_mask(spec["extend"]) & ~m
        inner = shrink(m, 9) & hair
        rgb = np.where(ext[..., None], fill_from(rgb, inner, ext | m), rgb)
        m = m | ext
    al = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))).astype(float)
    return rgb, al


def main():
    ref = {k: render_figure(k == "side", True) for k in ("front", "side")}
    plain = {k: render_figure(k == "side", False) for k in ("front", "side")}
    floor = load(os.path.join(GUIDES, "pose_side_sit_floor_864x1152.png"))
    layers, pivots = {}, {}
    for pid, spec in PARTS.items():
        k = "side" if pid.startswith("S:") else "front"
        rf, pl = (floor, np.full_like(floor, -999.0)) if spec.get("ref") == "floor" else (ref[k], plain[k])
        layers[pid] = cut(spec, pl, rf)
        pivots[pid] = spec["pivot"]
    for pid, (src, outline, pivot) in SPLIT.items():
        rgb, al = layers[src]
        m = poly_mask(outline)
        luma = rgb @ np.array([0.3, 0.59, 0.11])
        if src != "wave_L":                  # the hand alone: skin plus its ink line
            skin = m & (rgb[..., 0] > 190) & (rgb[..., 0] > rgb[..., 2] + 8)
            m = m & grow(biggest(skin), 3)
        soft = np.asarray(Image.fromarray(np.where(m, al, 0.0).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))).astype(float)
        layers[pid] = (rgb.copy(), soft)
        pivots[pid] = pivot
        if src == "wave_L":                  # a sliver of wrist stays tucked in the cuff
            yy, xx = np.mgrid[0:H, 0:W]
            layers[src] = (rgb, np.where(m & (yy < 527 + (xx - 629.6) * 0.518 - 3), 0.0, al))
        else:                                # under the hand: more keyboard
            hole = grow(m, 1) & (al > 8)
            keys = poly_mask(outline) & ~grow(m, 2) & (luma < 105) & (al > 250)
            layers[src] = (np.where(hole[..., None], fill_from(rgb, keys, hole), rgb), al)
    for pid, spec in PARTS.items():
        if spec.get("mirror"):
            rgb, al = layers[pid]
            twin = pid[:-1] + "L"
            layers[twin] = (np.roll(rgb[:, ::-1], 1, 1), np.roll(al[:, ::-1], 1, 1))     # about x = 432
            pivots[twin] = (864 - spec["pivot"][0], spec["pivot"][1])
    os.makedirs(os.path.join(OUT, "parts"), exist_ok=True)
    parts = []
    for pid, (rgb, al) in layers.items():
        ys, xs = np.nonzero(al > 2)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        img = np.dstack([np.clip(rgb, 0, 255), al])[y0:y1, x0:x1].astype(np.uint8)
        fn = pid.replace("S:", "side_")
        Image.fromarray(img, "RGBA").save(os.path.join(OUT, "parts", fn + ".png"), optimize=True)
        parts.append({"id": pid, "file": fn, "pivot": [round(float(v), 1) for v in pivots[pid]],
                      "bounds": {"x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)}})
        print(pid, parts[-1]["bounds"])
    with open(os.path.join(OUT, "rig.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": "hagemi-gesture/1", "canvasWidth": W, "canvasHeight": H, "parts": parts}, f, indent=1)
    if "--preview" in sys.argv:
        ids = list(layers)
        sheet = Image.new("RGB", (6 * 340, (len(ids) + 5) // 6 * 360), (90, 170, 110))
        for i, pid in enumerate(ids):
            im = Image.open(os.path.join(OUT, "parts", pid.replace("S:", "side_") + ".png"))
            im.thumbnail((330, 330))
            x, y = i % 6 * 340, i // 6 * 360
            sheet.paste(im, (x + 5, y + 25), im)
            ImageDraw.Draw(sheet).text((x + 5, y + 3), pid, fill=(255, 255, 255), font_size=18)
        sheet.save(sys.argv[sys.argv.index("--preview") + 1])


if __name__ == "__main__":
    main()
