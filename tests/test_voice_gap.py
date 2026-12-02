import unittest

from newsflow import voice_prep


class GapTests(unittest.TestCase):
    def test_gap_before_number_is_longer_and_within_limits(self):
        plain = voice_prep.gap_seconds("بعدها جاء الخبر الثاني")
        number = voice_prep.gap_seconds("48 جنيه هو السعر الآن")
        self.assertEqual(plain, 0.2)
        self.assertEqual(number, 0.35)
        self.assertLess(number, 0.5)

    def test_prepare_spells_decimal_and_brand(self):
        out = " ".join(voice_prep.prepare("سعر الدولار 48.20 جنيه. تابع WealthRadar."))
        self.assertIn("48 جنيه و20 قرش", out)
        self.assertIn("ويلث رادار", out)


if __name__ == "__main__":
    unittest.main()
