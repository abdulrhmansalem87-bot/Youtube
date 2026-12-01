import unittest
from newsflow import broll


class StrapAndFootageTests(unittest.TestCase):
    def test_strap_with_percent_uses_brand_face(self):
        font = broll._heavy_font(40, "انخفاض التضخم إلى 3.7%.")
        self.assertIn("DejaVu", font.path)

    def test_plain_arabic_strap_keeps_heavy_face(self):
        font = broll._heavy_font(40, "انخفاض التضخم في منطقة اليورو")
        self.assertNotIn("DejaVu", font.path) if broll.HEAVY_ARABIC else None

    def test_generic_block_tokens_cover_price_tags_and_trading_screens(self):
        for token in ("prices", "trading", "rice", "screen", "market"):
            self.assertIn(token, broll.GENERIC_FOOTAGE_BLOCK_TOKENS)

    def test_euro_story_gets_euro_footage_query(self):
        q = broll._english_query({"title": "التضخم في منطقة اليورو", "body": "أسعار"})
        self.assertIn("euro", q)


if __name__ == "__main__":
    unittest.main()
