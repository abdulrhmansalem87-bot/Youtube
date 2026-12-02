import tempfile
import unittest
from pathlib import Path

from PIL import Image

from newsflow import number_card


class NumberCardTests(unittest.TestCase):
    def test_renders_full_frame_with_gold_number_in_top_third(self):
        with tempfile.TemporaryDirectory() as d:
            out = number_card.make_number_card(
                "48.20", "سعر الدولار اليوم", [("أمس", "48.10"), ("قبل أسبوع", "47.90"), ("أعلى 12 شهر", "50.80")],
                "المصدر: البنك المركزي المصري", "2 ديسمبر 2026", Path(d) / "c.png")
            img = Image.open(out)
            self.assertEqual(img.size, (1080, 1920))
            top = img.crop((0, 300, 1080, 760))
            gold = sum(1 for p in top.getdata() if abs(p[0] - 212) < 25 and abs(p[1] - 175) < 25 and abs(p[2] - 98) < 25)
            self.assertGreater(gold, 20000)  # the number is giant

    def test_latin_text_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                number_card.make_number_card("48.20", "سعر", [], "Source: CBE", "2 ديسمبر 2026", Path(d) / "l.png")

    def test_long_text_never_raises(self):
        with tempfile.TemporaryDirectory() as d:
            number_card.make_number_card("1,234,567.89", "ا" * 80, [("ب" * 60, "9" * 30)] * 5, "م" * 120, "د" * 60, Path(d) / "x.png")


if __name__ == "__main__":
    unittest.main()
