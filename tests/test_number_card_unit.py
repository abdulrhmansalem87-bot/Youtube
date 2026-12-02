import tempfile
import unittest
from pathlib import Path

from PIL import Image

from newsflow import number_card


def render(number, label="سعر الدولار اليوم"):
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "c.png"
        number_card.make_number_card(number, label, [], "المصدر: البنك المركزي المصري", "", out)
        return Image.open(out).convert("RGB").copy()


def gold_bbox(img):
    """Bounding box of gold-colored pixels (the hero text)."""
    w, h = img.size
    px = img.load()
    xs, ys = [], []
    for y in range(int(h * 0.10), int(h * 0.50), 2):  # hero text only, below the brand badge
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            if r > 200 and 150 < g < 215 and b < 120:
                xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


class LongUnitTests(unittest.TestCase):
    def test_long_unit_is_whole_and_inside_the_frame(self):
        for number in ("17 مليار دولار", "1.25 تريليون دولار أمريكي", "53.99 جنيه"):
            img = render(number)
            box = gold_bbox(img)
            self.assertIsNotNone(box, number)
            margin = int(img.size[0] * 0.05)
            self.assertGreaterEqual(box[0], margin, number)
            self.assertLessEqual(box[2], img.size[0] - margin, number)

    def test_no_text_is_cut_to_12_chars(self):
        import inspect
        self.assertNotIn("[:12]", inspect.getsource(number_card.make_number_card))


if __name__ == "__main__":
    unittest.main()
