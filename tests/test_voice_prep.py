import unittest

from newsflow import voice_prep as vp


class VoicePrepTests(unittest.TestCase):
    def test_currency_decimals_spoken(self):
        self.assertEqual(vp.spell_decimals("الدولار 54.77 جنيه"), "الدولار 54 جنيه و77 قرش")
        self.assertEqual(vp.spell_decimals("الدولار 54.70 جنيه"), "الدولار 54 جنيه و70 قرش")
        self.assertEqual(vp.spell_decimals("الدولار 54.00 جنيه"), "الدولار 54 جنيه")

    def test_other_decimal_and_arabic_digits(self):
        self.assertEqual(vp.spell_decimals("التضخم 12.5 في المئة"), "التضخم 12 فاصلة 5 في المئة")
        self.assertEqual(vp.spell_decimals("٥٤٫٧٧ جنيه"), "54 جنيه و77 قرش")

    def test_thousands_separator_not_split(self):
        self.assertEqual(vp.spell_decimals("4,350 جنيه"), "4,350 جنيه")

    def test_brand_spoken_in_arabic(self):
        self.assertEqual(vp.speak_brand("أهلا من WealthRadar"), "أهلا من ويلث رادار")

    def test_long_sentences_split_and_no_words_lost(self):
        s = "سعر الدولار ارتفع اليوم في البنوك المصرية بعد قرار البنك المركزي، وسعر الذهب هبط قليلا في السوق المحلي مع بداية التعاملات"
        parts = vp.split_long_sentence(s)
        self.assertGreater(len(parts), 1)
        self.assertTrue(all(len(p.split()) <= vp.MAX_WORDS for p in parts))
        self.assertEqual(" ".join(" ".join(parts).split()), s.replace("،", "").replace("  ", " "))

    def test_prepare_pipeline(self):
        out = vp.prepare("الدولار 54.77 جنيه. WealthRadar يتابع السوق.")
        self.assertEqual(out[0], "الدولار 54 جنيه و77 قرش")
        self.assertIn("ويلث رادار", out[1])

    def test_pauses_inside_limits(self):
        self.assertTrue(150 <= vp.pause_ms("sentence") <= 250)
        self.assertTrue(300 <= vp.pause_ms("before_number") <= 400)
        self.assertLessEqual(vp.pause_ms("before_number"), 500)

    def test_wps(self):
        self.assertAlmostEqual(vp.words_per_second("a b c d", 2.0), 2.0)
        with self.assertRaises(ValueError):
            vp.words_per_second("a", 0)


if __name__ == "__main__":
    unittest.main()
