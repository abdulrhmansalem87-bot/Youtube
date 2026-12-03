import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageChops

from newsflow import broll


class ChipTimelineTests(unittest.TestCase):
    def test_total_time_is_kept(self):
        plan = broll.plan_overlay_timeline([(0, 30.0), (1, 3.0), (2, 12.0)], ["a b c", "d e f", "g h i"])
        self.assertAlmostEqual(sum(s for _, s, _ in plan), 45.0, places=6)

    def test_a_caption_never_outlasts_its_cap(self):
        caps = ["عن العام الماضي،"]
        plan = broll.plan_overlay_timeline([(0, 37.0)], caps)  # one caption over a whole 37 s Short
        shown = sum(s for i, s, _ in plan if i is not None)
        self.assertLessEqual(shown, broll.caption_cap_seconds(caps[0]) + 1e-6)
        self.assertGreater(sum(s for i, s, _ in plan if i is None), 30.0)

    def test_chip_lasts_at_most_the_chip_window(self):
        plan = broll.plan_overlay_timeline([(0, 20.0), (1, 20.0)], ["a b c d e f", "g h i j k l"])
        self.assertLessEqual(sum(s for _, s, chip in plan if chip), broll.CHIP_SECONDS + 1e-6)
        self.assertFalse(any(chip for _, _, chip in plan[-3:]))

    def test_normal_caption_flow_is_unchanged(self):
        timeline = [(0, 2.5), (1, 3.0), (2, 2.0)]
        plan = broll.plan_overlay_timeline(timeline, ["a b c d e f", "g h i j k l", "m n o"])
        self.assertEqual([(i, round(s, 6)) for i, s, _ in plan if i is not None], [(0, 2.5), (1, 1.5), (1, 1.5), (2, 2.0)])

    def test_overlay_without_caption_has_no_chip_or_text(self):
        card = {"heading": "", "title": "x", "body": "", "headline": "", "key_number": "17 مليار", "captions": ["نص قصير هنا"]}
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.png", Path(d) / "b.png"
            broll._overlay(card, a, 1080, 1920, caption_index=0, chip=True)
            broll._overlay(card, b, 1080, 1920, caption_index=None, chip=False)
            diff = ImageChops.difference(Image.open(a).convert("RGBA"), Image.open(b).convert("RGBA")).getbbox()
        self.assertIsNotNone(diff)  # caption text and chip are gone in b


if __name__ == "__main__":
    unittest.main()
