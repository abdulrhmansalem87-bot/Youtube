import tempfile
import unittest
from pathlib import Path

from PIL import Image, features

from newsflow import broll
from newsflow.thumbnail import SHORT_H, SHORT_W, contrast_ratio, make_price_thumbnail


@unittest.skipUnless(features.check("raqm"), "Arabic RAQM shaping is unavailable")
class PriceThumbnailTests(unittest.TestCase):
    def test_size_contrast_and_big_number(self):
        self.assertGreaterEqual(contrast_ratio(broll.GOLD, broll.INK), 7)
        self.assertGreaterEqual(contrast_ratio((255, 255, 255), broll.INK), 7)
        with tempfile.TemporaryDirectory() as d:
            image = Image.open(make_price_thumbnail("48.20", "الدولار", Path(d) / "t.jpg"))
            self.assertEqual(image.size, (SHORT_W, SHORT_H))
            px = image.convert("RGB").load()
            xs = [x for x in range(0, image.width, 4) for y in range(700, 960, 8)
                  if sum(abs(a - b) for a, b in zip(px[x, y], broll.GOLD[:3])) < 40]
            self.assertGreater(max(xs) - min(xs), SHORT_W * 0.5)  # the number spans most of the width

    def test_footage_background_is_scrimmed(self):
        frame = Image.new("RGB", (1920, 1080), (250, 250, 250))  # worst case: white footage
        with tempfile.TemporaryDirectory() as d:
            image = Image.open(make_price_thumbnail("3,950", "الذهب", Path(d) / "t.jpg", frame=frame))
            self.assertGreaterEqual(contrast_ratio(broll.GOLD, image.convert("RGB").getpixel((540, 100))), 4.5)


if __name__ == "__main__":
    unittest.main()
