import unittest

from newsflow import title_patterns as tp


class TodayWordTests(unittest.TestCase):
    def test_no_today_before_a_year_or_after_a_preposition(self):
        plan = {"headline_ar": "قرار روزبانك يُؤجل إلى 2027", "key_number_ar": "2027"}
        for style in "ABC":
            for day in range(1, 8):
                title = tp.from_plan(plan, style, day)
                self.assertIsNotNone(title)
                self.assertNotIn("اليوم", title)
        self.assertEqual(tp.from_plan(plan, "C", 1), "قرار روزبانك يُؤجل إلى 2027")

    def test_today_kept_for_price_stories(self):
        plan = {"headline_ar": "سعر الدولار اليوم في البنك المركزي 53.99 جنيه", "key_number_ar": "53.99 جنيه"}
        self.assertEqual(tp.from_plan(plan, "C", 1), "سعر الدولار اليوم في البنك المركزي 53.99 جنيه")

    def test_today_fits_rules(self):
        self.assertTrue(tp.today_fits("سعر الدولار", "48.20 جنيه"))
        self.assertTrue(tp.today_fits("الفائدة في البنك الأهلي", "27%"))
        self.assertFalse(tp.today_fits("قرار روزبانك يُؤجل إلى", "2027"))
        self.assertFalse(tp.today_fits("الفائدة حتى", "27%"))
        self.assertFalse(tp.today_fits("موعد القرار", "2026"))


if __name__ == "__main__":
    unittest.main()
