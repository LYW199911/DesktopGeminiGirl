"""Her eye drawings: nothing of the iris may be left in the lashes, which stay where they are when she looks aside."""
import json
import os
import unittest

try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None

PACK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "live2d_rig", "hagemi_v2")


@unittest.skipIf(np is None, "needs numpy and Pillow")
class LashesTest(unittest.TestCase):
    def test_no_rim_of_the_iris_in_the_lashes(self):
        with open(os.path.join(PACK, "rig.json"), encoding="utf-8") as f:
            box = {p["id"]: p["bounds"] for p in json.load(f)["parts"]}
        for side in "LR":
            lid, iris = f"eye_{side}_lashes_upper", box[f"eye_{side}_iris"]
            with Image.open(os.path.join(PACK, "parts", lid + ".png")) as im:
                alpha = np.asarray(im.convert("RGBA"))[..., 3]
            x, y = iris["x"] - box[lid]["x"], iris["y"] - box[lid]["y"]
            self.assertGreater(alpha[:y + 20, x:x + iris["w"]].max(), 200)
            self.assertLess(alpha[y + 23:, x:x + iris["w"]].max(), 25, side)


if __name__ == "__main__":
    unittest.main()
