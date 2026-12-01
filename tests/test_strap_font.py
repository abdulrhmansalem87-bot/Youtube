import unittest

from newsflow import broll


class StrapFontTests(unittest.TestCase):
    def test_percent_and_plus_never_use_a_face_without_the_glyph(self):
        for text in ("الذهب يرتفع 2.5% اليوم", "الدولار +1.2 جنيه"):
            font = broll._heavy_font(60, text)
            self.assertTrue(all(ch.isspace() or broll._has_glyph(font, ch) for ch in text), text)

    def test_missing_glyph_is_detected_not_treated_as_drawn(self):
        for name in broll.HEAVY_ARABIC:
            font = broll.ImageFont.truetype(name, 40)
            self.assertFalse(broll._has_glyph(font, "A"))
            self.assertTrue(broll._has_glyph(font, "ح"))
            break


if __name__ == "__main__":
    unittest.main()
