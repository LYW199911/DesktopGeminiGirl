"""Cut the gesture pack (assets/live2d_rig/hagemi_gesture) out of whole-figure pose drawings.

Each drawing in docs/live2d_rig/new_parts/poses is the resting figure with one thing changed, on
flat green, pixel-aligned with the 864x1152 rig canvas. For every part there is a hand-traced
outline a few px outside the drawn one; the strip between the two (hair, dress, green) is flooded
away from the outside up to the part's own dark ink line, so the edge follows the drawing.

    python tools/rig_proto/import_gesture_parts.py [--preview out.png]

Run import_face_parts.py afterwards: it adds the mood faces to the pack this rebuilds.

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
    "rock_R": dict(src="hand_R_rock", pivot=(352, 588), trim=[(359, 600), (366, 600), (366, 666), (361, 664), (359, 650)], poly=[
        (238, 585), (245, 573), (257, 564), (266, 565), (274, 569), (283, 567), (291, 574), (293, 591), (297, 596),
        (304, 597), (312, 592), (318, 590), (319, 582), (330, 580), (343, 583), (351, 593), (359, 603), (361, 612),
        (358, 637), (362, 662), (352, 684), (336, 699), (310, 712), (290, 708), (269, 697), (246, 683), (236, 661),
        (236, 645), (242, 630), (244, 618), (238, 602)]),
    "paper_R": dict(src="hand_R_paper", pivot=(352, 588), poly=[
        (199, 590), (206, 586), (226, 588), (201, 563), (201, 558), (208, 555), (236, 573), (217, 540), (220, 534),
        (227, 534), (247, 560), (244, 531), (250, 525), (257, 529), (268, 566), (274, 574), (281, 560), (292, 555),
        (299, 560), (290, 585), (292, 594), (301, 600), (304, 591), (319, 587), (321, 579), (330, 577), (345, 581),
        (351, 591), (361, 605), (357, 630), (361, 650), (349, 666), (343, 686), (331, 704), (305, 716), (280, 710),
        (261, 694), (239, 679), (232, 660), (238, 632), (233, 616), (225, 606), (200, 598)]),
    "scissors_R": dict(src="hand_R_scissors", pivot=(352, 588), poly=[
        (221, 537), (225, 531), (233, 533), (258, 558), (254, 525), (260, 517), (267, 521), (277, 560), (288, 570),
        (295, 584), (301, 595), (317, 590), (319, 581), (327, 580), (341, 585), (351, 601), (361, 611), (358, 647),
        (361, 657), (351, 671), (349, 683), (336, 699), (310, 711), (281, 702), (264, 688), (243, 677), (238, 660),
        (238, 640), (244, 625), (241, 614), (231, 593), (235, 570), (243, 569)]),
    "rub_R": dict(src="hand_R_rub_eye", pivot=(345, 600), poly=[
        (259, 500), (271, 499), (279, 480), (291, 465), (306, 459), (331, 456), (343, 466), (348, 489), (341, 498),
        (317, 517), (316, 537), (331, 564), (343, 564), (353, 575), (358, 600), (357, 626), (341, 643), (332, 643),
        (320, 656), (280, 665), (256, 654), (234, 606), (225, 570), (226, 546), (251, 529)],
        keep=[(277, 505), (284, 482), (294, 470), (308, 464), (329, 461), (338, 469), (342, 488), (334, 496), (314, 512), (295, 520)]),
    "poke_R": dict(src="arm_R_poke", pivot=(352, 588), poly=[
        (218, 630), (220, 615), (234, 594), (237, 589), (249, 579), (243, 556), (251, 545), (262, 550), (272, 568),
        (285, 563), (300, 561), (310, 560), (320, 556), (340, 555), (350, 562), (358, 580), (367, 597), (362, 616),
        (355, 621), (354, 638), (344, 645), (337, 661), (320, 679), (300, 692), (275, 695), (248, 686), (235, 669),
        (229, 648)]),
    "hold_R": dict(src="hands_hold_sign", pivot=(352, 588), mirror=True, join=True, poly=[
        (318, 584), (333, 584), (343, 590), (359, 617), (359, 645), (354, 653), (355, 668), (347, 673), (348, 696),
        (336, 721), (317, 733), (290, 735), (271, 723), (256, 701), (252, 682), (260, 666), (252, 660), (271, 645),
        (270, 630), (290, 620), (296, 619), (294, 604), (300, 599), (316, 593)]),
    "cover_R": dict(src="hands_cover_eyes", pivot=(345, 600), mirror=True, poly=[
        (294, 455), (300, 457), (299, 440), (304, 406), (311, 404), (321, 413), (340, 396), (352, 388), (361, 393),
        (375, 393), (381, 404), (386, 410), (384, 428), (392, 434), (389, 448), (368, 471), (353, 487), (354, 496),
        (346, 516), (354, 542), (352, 560), (359, 580), (359, 608), (346, 627), (332, 633), (320, 629), (302, 638),
        (272, 638), (251, 629), (236, 596), (234, 567), (239, 525), (243, 500), (259, 486), (279, 479)],
        keep=[(303, 462), (304, 440), (308, 410), (316, 415), (320, 421), (350, 394), (357, 398), (373, 399), (377, 408),
              (382, 413), (374, 434), (386, 436), (382, 446), (364, 466), (347, 482), (325, 478)]),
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

# Her shoulder as each pose drawing has it, from the dress to the first folds of the puff. The body's own
# shoulder is round and closed (made for a hanging arm), so without these the sleeve hangs beside it.
# Traced on her right side; wave_L is traced on the mirrored drawing. dress = the edge they share.
_DRESS = [(361, 618), (370, 603), (376, 588), (377, 575), (375, 560), (374, 547)]
SHOULDERS = {
    "joint_wave_L": ("wave_L", [(373, 548), (362, 551), (352, 557), (343, 566), (339, 569), (333, 568), (331, 580), (334, 600),
                                (337, 620), (341, 632), (356, 632), (357, 625), *_DRESS]),
    "joint_cheer_R": ("cheer_R", [(374, 546), (366, 541), (356, 538), (350, 540), (348, 552), (338, 561), (336, 575), (329, 582),
                                  (323, 591), (328, 592), (340, 601), (350, 608), (356, 618), (357, 623), *_DRESS]),
    "joint_heart_R": ("heart", [(373, 548), (362, 549), (352, 554), (342, 565), (335, 576), (330, 587), (322, 584), (318, 590),
                                (319, 597), (331, 598), (345, 603), (353, 603), (361, 601), (372, 587), (377, 580), *_DRESS[3:]]),
    "joint_hip_R": ("hip_R", [(373, 548), (362, 551), (352, 557), (344, 565), (339, 570), (334, 567), (331, 578), (343, 592),
                              (349, 612), (351, 626), (357, 626), *_DRESS]),
    "joint_point_R": ("point_R", [(374, 547), (362, 548), (352, 551), (344, 556), (341, 552), (337, 550), (338, 557), (342, 570),
                                  (337, 585), (337, 604), (343, 606), (352, 604), (356, 604), (356, 623), *_DRESS]),
    "joint_poke_R": ("poke_R", [(373, 547), (362, 548), (352, 552), (346, 557), (340, 555), (333, 560), (348, 572), (356, 590),
                                (356, 624), *_DRESS]),
}

# Outfits. These drawings match the resting figure pixel for pixel, so the piece is simply what
# changed inside `area`. cover: the whole outline where ears or hair hide part of it (filled in
# from the visible rest, so nothing shows when the ears move).
OUTFITS = {
    "O:hat_birthday": dict(src="hat_birthday", area=[(425, 10), (570, 10), (570, 205), (425, 205)], solid=3),
    "O:hat_santa": dict(src="hat_santa", area=[(405, 50), (625, 50), (625, 235), (405, 235)], solid=3,
                         cover=[(589 + 23 * np.cos(v), 196 + 23 * np.sin(v)) for v in np.linspace(0, 6.28, 24)]),
    "O:nightcap": dict(src="nightcap", area=[(20, 40), (660, 40), (660, 265), (250, 265), (190, 380), (190, 510), (20, 510)], solid=2,
                       cover=[(125, 411), (147, 205), (217, 130), (301, 71), (360, 58), (486, 79), (561, 155), (616, 235),
                              (604, 243), (548, 182), (465, 134), (430, 126), (351, 140), (275, 195), (250, 245), (186, 345), (140, 412)]),
    "O:scarf": dict(src="scarf", area=[(345, 495), (530, 495), (530, 745), (430, 745), (430, 620), (345, 620)], solid=3, lilac=True),
    "O:headphones": dict(src="headphones_front", area=[(120, 70), (740, 70), (740, 520), (120, 520)], solid=1, inkish=True,
                         cover=[(380, 127), (410, 122), (440, 121), (452, 122), (452, 138), (440, 137), (410, 138), (380, 144)]),
    "O:S:hat_birthday": dict(src="side_hat_birthday", area=[(370, 0), (510, 0), (510, 200), (370, 200)], solid=3),
    "O:S:hat_santa": dict(src="side_hat_santa", area=[(360, 35), (550, 35), (550, 180), (360, 180)], solid=3),
    "O:S:nightcap": dict(src="side_nightcap", area=[(10, 30), (600, 30), (600, 170), (300, 250), (150, 420), (10, 420)], solid=2,
                         cover=[(108, 336), (136, 232), (203, 117), (286, 59), (368, 54), (484, 81), (562, 138),
                                (430, 160), (320, 190), (240, 250), (175, 280), (130, 336)]),
    "O:S:scarf": dict(src="side_scarf", area=[(340, 480), (565, 480), (565, 730), (340, 730)], solid=3, lilac=True),
    "O:S:headphones": dict(src="side_headphones", area=[(250, 80), (641, 80), (641, 190), (560, 190), (480, 170), (395, 300), (420, 510), (250, 510)],
                           solid=1, inkish=True,
                           cover=[(500, 119), (530, 118), (560, 121), (575, 125), (572, 139), (556, 135), (530, 133), (500, 134)]),
}
# Mouths and the squeezed ">_<" eyes: everything in the outline that is not plain skin
FACE = {
    "mouth_cry": ("mouth_cry", (432, 494), [(397, 478), (467, 478), (467, 511), (397, 511)]),
    "mouth_sneeze": ("mouth_sneeze", (430, 492), [(390, 466), (470, 466), (470, 519), (390, 519)]),
    "eye_R_squeeze": ("mouth_sneeze", (343, 428), [(297, 399), (320, 399), (392, 432), (392, 443), (310, 455), (297, 440)]),
    "eye_L_squeeze": ("mouth_sneeze", (514, 428), [(467, 430), (540, 397), (562, 399), (562, 446), (545, 455), (467, 444)]),
}
# Things to hold: id -> (drawing, width on the canvas)
PROPS = {"P:sign": ("sign_board", 345), "P:gamepad": ("gamepad", 190), "P:diary": ("diary", 215), "P:popcorn": ("popcorn", 150),
         "P:cup": ("cup", 150), "P:flag": ("flag", 150), "P:magnifier": ("magnifier", 150),
         "P:fish": ("fish_snack", 130)}
FX = ("fx_bulb", "fx_sweat_drops")
# Jetpack: drawings already placed on the canvas; pivot = where it hangs on her back
JET = {"J:pack": ("front/jetpack_front", (432, 620)), "J:strap_L": ("front/jetpack_strap_L", (490, 540)),
       "J:strap_R": ("front/jetpack_strap_R", (374, 540)), "J:S:pack": ("side/jetpack_side", (400, 620)),
       "J:S:strap": ("side/jetpack_strap_near", (430, 540))}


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
            if 0 <= ny < al.shape[0] and 0 <= nx < al.shape[1] and al[ny, nx] and not cur[ny, nx]:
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
    if "trim" in spec:                       # crumbs of the dress it was cut along (seen when this arm swings out)
        al = np.where(poly_mask(spec["trim"]), 0.0, al)
    return rgb, al


def blobs(m, smallest):
    """`m` without its specks."""
    out, left = np.zeros_like(m), m.copy()
    while left.any():
        ys, xs = np.nonzero(left)
        seed = np.zeros_like(m); seed[ys[0], xs[0]] = True
        blob = flood(seed, left)
        if blob.sum() >= smallest:
            out |= blob
        left &= ~blob
    return out


def soften(m):
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))).astype(float)


def cut_outfit(spec, ref):
    img = load(os.path.join(POSES, spec["src"] + ".png"))
    area, green = poly_mask(spec["area"]), is_green(img)
    m = area & (np.abs(img - ref).max(2) > 34) & ~green
    if spec.get("inkish"):                  # headphones: dark or pink, never hair-coloured
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        m &= (0.3 * r + 0.59 * g + 0.11 * b < 85) | ((r > 200) & (r > b + 5))
    if spec.get("lilac"):                   # scarf: neither skin, nor white cloth, nor the dark dress
        r, g, b = img[..., 0], img[..., 1], img[..., 2]
        wool = m & (b > r) & (r > g) & (g > 95) & (b - g > 12)
        m &= grow(blobs(shrink(wool, 1), 120), 6) & ~((r > b + 4) & (g > 120))
    n = spec["solid"]
    m = shrink(grow(m, 2), 2) & ~green       # close hairline gaps where old and new colours agree
    m = blobs(shrink(m, n), 60)
    m = grow(m, n + 1) & area & ~green
    edge = np.zeros_like(m); edge[0] = edge[-1] = True; edge[:, 0] = edge[:, -1] = True
    outside = flood(edge, ~m)
    m |= ~outside & ~blobs(~outside & ~m, 400)      # pinholes only
    solid = shrink(m, 1) & ~grow(green, 1)
    full = m
    if "cover" in spec:
        full = m | (poly_mask(spec["cover"]))
        solid = shrink(m, 3) & ~grow(green, 2)
    rgb = fill_from(img, solid, grow(full, 3))
    if "cover" in spec:                     # the guessed-in stretch: smooth, no streaks
        def blur(v):
            return np.asarray(Image.fromarray(np.clip(v, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(9))).astype(float)
        smooth = blur(rgb * full[..., None]) / np.maximum(blur(full * 255.0) / 255.0, 0.05)[..., None]
        rgb = np.where((full & ~grow(m, 1))[..., None], smooth, rgb)
    return rgb, soften(full)


def cut_face(src, outline):
    img = load(os.path.join(POSES, src + ".png"))
    area = poly_mask(outline)
    ring = area & ~shrink(area, 2)
    skin = np.median(img[ring], axis=0)
    back = np.abs(img - skin).max(2) < 34
    m = biggest(area & ~flood(ring & back, area & back))
    return fill_from(img, m, grow(m, 2)), soften(m)


def join_sleeve(spec, only=None):
    """"hold_R" with its elbow redrawn. In the pose drawing her fist covers nearly all of the navy
    over-sleeve that joins the puff to the lower sleeve, and what is left is as dark as the ink, so
    she looked to have two loose pieces for an arm. The over-sleeve is painted in full, in the
    colours of her resting arm; puff, lower sleeve and hand stay as drawn, inside clean outlines.
    only: "puff" (stays at the shoulder) or "fore" (all below it), for when she lifts her hands;
    "shoulder": just the bare upper arm, which the resting sleeve lacks too."""
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
    k, src = 4, QImage(os.path.join(POSES, spec["src"] + ".png")).convertToFormat(QImage.Format.Format_ARGB32)

    def path(points, closed=True):               # smooth curve through points traced on a 5x crop at (215, 560)
        q = [QPointF(x / 5 + 215, y / 5 + 560) for x, y in points]
        n, out = len(q), QPainterPath(q[0])
        at = (lambda i: q[i % n]) if closed else (lambda i: q[min(max(i, 0), n - 1)])
        for i in range(n if closed else n - 1):
            out.cubicTo(at(i) + (at(i + 1) - at(i - 1)) / 6, at(i + 1) - (at(i + 2) - at(i)) / 6, at(i + 1))
        return out

    puff = path([(528, 140), (560, 128), (605, 138), (640, 158), (672, 215), (706, 285), (712, 360), (708, 430),
                 (680, 452), (560, 440), (440, 380), (412, 300), (410, 215), (440, 185), (515, 170)])
    band = path([(300, 336), (345, 306), (420, 294), (505, 304), (590, 332), (650, 366), (694, 408), (704, 448), (692, 506),
                 (656, 550), (600, 600), (420, 600), (330, 520), (250, 506), (204, 512), (236, 466), (282, 424), (288, 372)])
    sleeve = path([(410, 408), (350, 416), (296, 452), (250, 506), (212, 566), (194, 640), (222, 722), (286, 808), (358, 862), (450, 862),
                   (538, 828), (610, 780), (648, 706), (655, 620), (640, 545), (628, 500), (656, 455), (650, 405), (618, 385),
                   (592, 356), (545, 342), (482, 366), (440, 404)])
    star = QPainterPath()
    for i, (x, y) in enumerate([(440, 404), (398, 396), (398, 386), (466, 352), (510, 310), (526, 346), (482, 372)]):
        v = QPointF(x / 5 + 215, y / 5 + 560)
        star.moveTo(v) if i == 0 else star.lineTo(v)
    ink = QColor(24, 18, 58)
    im = QImage(W * k, H * k, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(0)
    p = QPainter(im)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(k, k)

    def drawn(shape):
        p.save(); p.setClipPath(shape); p.drawImage(0, 0, src); p.restore()

    def line(shape, colour, width):
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(shape)

    if only != "fore":
        # Her upper arm runs from the shoulder into the puff: the body's own shoulder is drawn round
        # and closed, short of it, so without this the sleeve only hangs beside it
        skin = QImage(W * k, H * k, QImage.Format.Format_ARGB32_Premultiplied)
        skin.fill(0)
        q = QPainter(skin)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        q.scale(k, k)
        shape = QPainterPath()
        rim = [(608, 146), (636, 156), (658, 196), (678, 234), (708, 290)] if only == "shoulder" else [(608, 146), (640, 200), (690, 292), (712, 288)]
        shape.addPolygon(QPolygonF([QPointF(x / 5 + 215, y / 5 + 560) for x, y in (
            (686, 2), (664, 28), (642, 62), (622, 104), *rim, (735, 250), (735, 2))]))
        q.setClipPath(shape)
        q.drawImage(0, 0, src)
        fade = QLinearGradient(QPointF(715 / 5 + 215, 0), QPointF(733 / 5 + 215, 0))      # melts into the skin of the body
        fade.setColorAt(0.0, QColor(0, 0, 0, 255)); fade.setColorAt(1.0, QColor(0, 0, 0, 0))
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        q.fillRect(0, 0, W, H, fade)
        fade = QLinearGradient(QPointF(0, 561), QPointF(0, 573))
        fade.setColorAt(0.0, QColor(0, 0, 0, 0)); fade.setColorAt(1.0, QColor(0, 0, 0, 255))
        q.fillRect(0, 0, W, H, fade)
        q.end()
        p.save(); p.resetTransform(); p.drawImage(0, 0, skin); p.restore()
    if only in (None, "puff"):
        line(path([(528, 140), (515, 170), (440, 185), (410, 215), (412, 300), (440, 380)], False), ink, 2.6)
        drawn(puff)
    if only == "puff":                          # its lower part, behind her hand in the drawing
        p.fillPath(path([(420, 330), (480, 318), (600, 330), (706, 340), (708, 430), (680, 452), (560, 440), (440, 380)]), QColor(238, 233, 250))
        line(path([(412, 300), (440, 380), (560, 440), (680, 452), (708, 430), (712, 360)], False), ink, 1.6)
    if only in (None, "fore"):
        cloth = QLinearGradient(QPointF(272, 620), QPointF(352, 672))
        for at, c in ((0.0, (62, 58, 130)), (0.35, (84, 78, 162)), (0.65, (62, 57, 130)), (1.0, (42, 37, 100))):
            cloth.setColorAt(at, QColor(*c))
        p.fillPath(band, cloth)
        p.save(); p.setClipPath(band)
        line(path([(270, 470), (330, 400), (410, 352), (500, 340), (590, 362), (655, 410), (690, 470), (690, 560)], False), QColor(38, 33, 92), 1.1)   # fold under the collar
        line(path([(222, 500), (262, 452), (318, 408), (400, 384), (470, 372)], False), QColor(190, 160, 226), 1.2)               # stitched trim
        p.restore()
        line(band, ink, 1.9)
        drawn(star)
        line(sleeve, ink, 2.6)
        drawn(sleeve)
    p.end()
    im = im.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
    ptr = im.constBits(); ptr.setsize(im.sizeInBytes())
    c = np.frombuffer(ptr, np.uint8).reshape(H * k, W * k, 4).astype(float).reshape(H, k, W, k, 4).mean((1, 3))
    al = c[..., 3]
    rgb = np.where(al[..., None] > 0, c[..., :3] * 255.0 / np.maximum(al, 1.0)[..., None], 0.0)
    return fill_from(rgb, al > 200, grow(al > 2, 1)), al


def cut_shoulder(src, outline):
    """One of SHOULDERS, on the side it belongs to."""
    img = load(os.path.join(POSES, PARTS[src]["src"] + ".png"))
    if src == "wave_L":
        img = np.roll(img[:, ::-1], 1, 1)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    m = poly_mask(outline)
    m = biggest(shrink(m & ~((b > 125) & (b - g > 38) & (r < b + 25)) & ~is_green(img), 1))
    m = grow(m, 1)
    rgb, al = fill_from(img, m, grow(m, 3)), soften(m)
    return (np.roll(rgb[:, ::-1], 1, 1), np.roll(al[:, ::-1], 1, 1)) if src == "wave_L" else (rgb, al)


def draw_goggles(side):
    """Wrap-around flying goggles (the delivered ones were reading glasses): dark frame, smoky
    see-through lens, amber trim. Drawn with Qt at 3x and scaled down."""
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QBrush, QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPainterPathStroker, QPen
    k = 3
    im = QImage(W * k, H * k, QImage.Format.Format_ARGB32)
    im.fill(0)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(k, k)
    q = QPainterPath()
    if side:                                  # 3/4: the far end is narrower and wraps round the face
        q.moveTo(438, 366)
        q.cubicTo(500, 350, 590, 352, 640, 364); q.cubicTo(655, 369, 657, 384, 655, 412)
        q.cubicTo(653, 444, 644, 458, 622, 460); q.cubicTo(604, 461, 600, 440, 586, 440)
        q.cubicTo(572, 440, 566, 468, 536, 470); q.cubicTo(500, 473, 462, 472, 444, 462)
        q.cubicTo(426, 450, 424, 378, 438, 366)
        ends, strap = [(418, 388, 20, 52)], [(330, 396, 92, 34)]
        shine = [((462, 470), (500, 356), 20), ((494, 470), (532, 356), 8), ((622, 460), (640, 362), 8)]
    else:
        q.moveTo(290, 364)
        q.cubicTo(350, 348, 514, 348, 574, 364); q.cubicTo(594, 370, 596, 396, 590, 428)
        q.cubicTo(585, 458, 566, 470, 530, 470); q.cubicTo(492, 470, 474, 464, 462, 450)
        q.cubicTo(452, 438, 412, 438, 402, 450); q.cubicTo(390, 464, 372, 470, 334, 470)
        q.cubicTo(298, 470, 279, 458, 274, 428); q.cubicTo(268, 396, 270, 370, 290, 364)
        ends, strap = [(262, 386, 18, 52), (584, 386, 18, 52)], [(200, 394, 66, 34), (598, 394, 66, 34)]
        shine = [((312, 474), (352, 352), 24), ((350, 474), (390, 352), 9), ((506, 474), (546, 352), 24), ((544, 474), (584, 352), 9)]
    q.closeSubpath()
    p.setPen(QPen(QColor(16, 12, 28), 3)); p.setBrush(QColor(40, 34, 58))
    for r in strap:
        p.drawRoundedRect(*r, 6, 6)
    lens = QLinearGradient(0, 352, 0, 470)
    lens.setColorAt(0.0, QColor(34, 28, 56, 175)); lens.setColorAt(0.55, QColor(70, 62, 100, 110))
    lens.setColorAt(1.0, QColor(150, 130, 190, 70))
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QBrush(lens)); p.drawPath(q)
    p.save(); p.setClipPath(q)
    for (x0, y0), (x1, y1), w in shine:
        s = QPainterPath(); s.moveTo(x0, y0); s.lineTo(x1, y1); s.lineTo(x1 + w, y1); s.lineTo(x0 + w, y0); s.closeSubpath()
        p.setBrush(QColor(255, 255, 255, 62)); p.drawPath(s)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 176, 64, 235), 21)); p.drawPath(q)            # amber inner trim ...
    p.restore()
    st = QPainterPathStroker(); st.setWidth(15); st.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    rim = st.createStroke(q)                                                # ... mostly under the frame
    g = QLinearGradient(0, 345, 0, 478)
    g.setColorAt(0, QColor(84, 76, 116)); g.setColorAt(0.25, QColor(44, 38, 64)); g.setColorAt(1, QColor(26, 22, 42))
    p.setPen(QPen(QColor(16, 12, 28), 2.5)); p.setBrush(QBrush(g)); p.drawPath(rim)
    for r in ends:
        p.setBrush(QColor(44, 38, 64)); p.setPen(QPen(QColor(16, 12, 28), 3)); p.drawRoundedRect(*r, 6, 6)
        p.setBrush(QColor(255, 176, 64)); p.setPen(Qt.PenStyle.NoPen); p.drawRoundedRect(r[0] + 5, r[1] + 12, r[2] - 10, r[3] - 24, 3, 3)
    p.end()
    ptr = im.constBits(); ptr.setsize(im.sizeInBytes())
    a = np.frombuffer(ptr, np.uint8).reshape(H * k, W * k, 4)[..., [2, 1, 0, 3]]
    return Image.fromarray(a.copy(), "RGBA").resize((W, H), Image.LANCZOS)


def main():
    ref = {k: render_figure(k == "side", True) for k in ("front", "side")}
    plain = {k: render_figure(k == "side", False) for k in ("front", "side")}
    floor = load(os.path.join(GUIDES, "pose_side_sit_floor_864x1152.png"))
    layers, pivots = {}, {}
    for pid, spec in PARTS.items():
        k = "side" if pid.startswith("S:") else "front"
        rf, pl = (floor, np.full_like(floor, -999.0)) if spec.get("ref") == "floor" else (ref[k], plain[k])
        layers[pid] = join_sleeve(spec) if spec.get("join") else cut(spec, pl, rf)
        pivots[pid] = spec["pivot"]
    for pid, piece in (("puff_R", "puff"), ("fore_R", "fore"), ("shoulder_R", "shoulder")):
        layers[pid], pivots[pid] = join_sleeve(PARTS["hold_R"], piece), PARTS["hold_R"]["pivot"]
    for pid, (src, outline) in SHOULDERS.items():
        layers[pid], pivots[pid] = cut_shoulder(src, outline), PARTS[src]["pivot"]
        if src == "wave_L":                  # white smeared over the shoulder, where the cuff has no line
            rgb, al = layers[src]
            layers[src] = (rgb, np.where(shrink(layers[pid][1] > 250, 2), 0.0, al))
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
    rest = {k: load(os.path.join(GUIDES, "ref_%s_rest_864x1152.png" % k)) for k in ("front", "side")}
    for pid, spec in OUTFITS.items():
        layers[pid] = cut_outfit(spec, rest["side" if pid.startswith("O:S:") else "front"])
        pivots[pid] = (432, 560)
    for pid, (src, pivot, outline) in FACE.items():
        layers[pid], pivots[pid] = cut_face(src, outline), pivot
    for pid, spec in [*PARTS.items(), *((x, PARTS["hold_R"]) for x in ("puff_R", "fore_R", "shoulder_R")),
                      *((x, dict(PARTS[src], mirror=src != "wave_L")) for x, (src, _) in SHOULDERS.items())]:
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
        fn = pid.replace("O:", "outfit_").replace("S:", "side_")
        Image.fromarray(img, "RGBA").save(os.path.join(OUT, "parts", fn + ".png"), optimize=True)
        parts.append({"id": pid, "file": fn, "pivot": [round(float(v), 1) for v in pivots[pid]],
                      "bounds": {"x": int(x0), "y": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)}})
        print(pid, parts[-1]["bounds"])
    props = os.path.join(ROOT, "docs", "live2d_rig", "new_parts", "props")
    for pid, (src, width) in PROPS.items():
        im = Image.open(os.path.join(props, src + ".png")).convert("RGBA")
        hi = os.path.join(props, "_hires", src + ".png")
        if width > im.width and os.path.exists(hi):      # the full-size original, on flat green
            c = np.asarray(Image.open(hi).convert("RGB")).astype(float)
            spill = np.clip(c[..., 1] - np.maximum(c[..., 0], c[..., 2]), 0, None)
            al = np.clip(1.15 - spill / 130.0, 0.0, 1.0)
            c[..., 1] -= spill
            im = Image.fromarray(np.dstack([c, al * 255]).astype(np.uint8), "RGBA")
        im = im.crop(im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox())
        k = width / im.width
        im = im.resize((width, round(im.height * k)), Image.LANCZOS)
        if pid == "P:magnifier":                         # see-through glass: her eye shows behind it
            yy, xx = np.mgrid[0:im.height, 0:im.width]
            glass = np.clip(45.5 - np.hypot(xx - 93.0, yy - 56.5), 0.0, 1.0)
            px = np.asarray(im).astype(float).copy()
            px[..., 3] *= 1.0 - 0.62 * glass
            im = Image.fromarray(px.astype(np.uint8), "RGBA")
        fn = pid.replace("P:", "prop_")
        im.save(os.path.join(OUT, "parts", fn + ".png"), optimize=True)
        # props sit with their centre at the canvas origin; the rig places them
        parts.append({"id": pid, "file": fn, "pivot": [0.0, 0.0],
                      "bounds": {"x": -im.width / 2, "y": -im.height / 2, "w": im.width, "h": im.height}})
        print(pid, im.size)
    gear = {pid: (Image.open(os.path.join(ROOT, "docs", "live2d_rig", "new_parts", src + ".png")).convert("RGBA"), pv)
            for pid, (src, pv) in JET.items()}
    gear["J:goggles"], gear["J:S:goggles"] = (draw_goggles(False), (432, 410)), (draw_goggles(True), (545, 410))
    for pid, (im, pv) in gear.items():
        x0, y0, x1, y1 = im.getchannel("A").point(lambda v: 255 if v > 2 else 0).getbbox()
        fn = pid.replace("J:", "jet_").replace("S:", "side_")
        im.crop((x0, y0, x1, y1)).save(os.path.join(OUT, "parts", fn + ".png"), optimize=True)
        parts.append({"id": pid, "file": fn, "pivot": [float(v) for v in pv],
                      "bounds": {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}})
        print(pid, parts[-1]["bounds"])
    os.makedirs(os.path.join(OUT, "fx"), exist_ok=True)
    for fn in FX:
        Image.open(os.path.join(props, fn + ".png")).save(os.path.join(OUT, "fx", fn + ".png"), optimize=True)
    with open(os.path.join(OUT, "rig.json"), "w", encoding="utf-8") as f:
        json.dump({"schema": "hagemi-gesture/1", "canvasWidth": W, "canvasHeight": H, "parts": parts}, f, indent=1)
    if "--preview" in sys.argv:
        ids = list(layers)
        sheet = Image.new("RGB", (6 * 340, (len(ids) + 5) // 6 * 360), (90, 170, 110))
        for i, pid in enumerate(ids):
            im = Image.open(os.path.join(OUT, "parts", pid.replace("O:", "outfit_").replace("S:", "side_") + ".png"))
            im.thumbnail((330, 330))
            x, y = i % 6 * 340, i // 6 * 360
            sheet.paste(im, (x + 5, y + 25), im)
            ImageDraw.Draw(sheet).text((x + 5, y + 3), pid, fill=(255, 255, 255), font_size=18)
        sheet.save(sys.argv[sys.argv.index("--preview") + 1])


if __name__ == "__main__":
    main()
