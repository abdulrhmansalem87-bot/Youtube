import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from newsflow import broll, pipeline


def alpha_rows(path):
    img = Image.open(path).convert("RGBA")
    a = img.getchannel("A")
    return img, a.getbbox()


class EndFrameTests(unittest.TestCase):
    def test_end_card_carries_disclaimer_and_source(self):
        story = {"id": "s", "source": "البنك المركزي المصري", "fact_check_status": "supported_live_data",
                 "plan": {"headline_ar": "سعر الدولار اليوم 53.99 جنيه", "key_number_ar": "53.99 جنيه",
                          "short_hook_ar": "53.99 جنيه سعر البيع اليوم.", "short_body_ar": "سعر الشراء 53.85 جنيه.",
                          "narration_ar": "x" * 20, "why_it_matters_ar": "x" * 20}}
        with mock.patch.dict(os.environ, {"NEWSFLOW_SHORT_END_TEMPLATE": "1"}), mock.patch.object(pipeline, "IS_TECH", False):
            cards, _ = pipeline.planned_cards([story], short=True)
        self.assertEqual(cards[1]["end_lines"], [pipeline.SHORT_END_DISCLAIMER_AR, "المصدر: البنك المركزي المصري"])

    def test_overlay_draws_the_two_end_lines(self):
        card = {"heading": "", "title": "x", "body": "", "headline": "", "key_number": "", "captions": ["معلومات وليست نصيحة استثمارية"]}
        with tempfile.TemporaryDirectory() as d:
            plain, with_end = Path(d) / "a.png", Path(d) / "b.png"
            broll._overlay(card, plain, 1080, 1920)
            broll._overlay(dict(card, end_lines=["محتوى توعوي وليس نصيحة استثمارية", "المصدر: البنك المركزي المصري"]), with_end, 1080, 1920)
            diff = Image.new("RGBA", (1, 1))
            from PIL import ImageChops
            a_img, b_img = Image.open(plain).convert("RGBA"), Image.open(with_end).convert("RGBA")
            box = ImageChops.difference(a_img, b_img).getbbox()
        self.assertIsNotNone(box)  # the two end lines change the frame: a strap plus a source row
        self.assertGreater(box[3] - box[1], 60)


if __name__ == "__main__":
    unittest.main()
