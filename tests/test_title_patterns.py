import unittest

from newsflow import title_patterns as tp


class TitlePatternTests(unittest.TestCase):
    def test_p1(self):
        self.assertEqual(tp.make_title("P1", "الدولار", "48.20 جنيه"), ("الدولار اليوم 48.20 جنيه", "P1"))

    def test_p3_only_when_value_changed(self):
        t, used = tp.make_title("P3", "الدولار", "48.20", previous="48.10")
        self.assertEqual(used, "P3")
        self.assertIn("الرقم الجديد 48.20", t)
        t, used = tp.make_title("P3", "الدولار", "48.20", previous="48.20")
        self.assertEqual(used, "P1")
        t, used = tp.make_title("P3", "الدولار", "48.20")
        self.assertEqual(used, "P1")

    def test_p2_with_pair(self):
        t, used = tp.make_title("P2", "التضخم", "12%", other=("شهادة الأهلي", "18.85%"))
        self.assertEqual(used, "P2")
        self.assertTrue(t.endswith("كام الفرق؟") and len(t) <= 55, t)

    def test_long_falls_back_and_never_over_limit(self):
        t, used = tp.make_title("P2", "سعر جرام الذهب عيار 21", "4,350 جنيه", other=("شهادات البنك الأهلي المصري", "18.85%"))
        self.assertLessEqual(len(t), 55)
        self.assertEqual(used, "P1")

    def test_guardrails(self):
        self.assertTrue(tp.guardrail_problems("اشتري الذهب 4000"))
        self.assertTrue(tp.guardrail_problems("فرصة الذهب 4000"))
        self.assertTrue(tp.guardrail_problems("الذهب اليوم"))
        with self.assertRaises(ValueError):
            tp.make_title("P1", "اشتري الذهب", "4000")

    def test_rotation(self):
        self.assertEqual([tp.pattern_for(s, 1) for s in "ABC"], ["P3", "P2", "P1"])
        self.assertEqual([tp.pattern_for(s, 4) for s in "ABC"], ["P2", "P1", "P3"])
        self.assertEqual([tp.pattern_for(s, 6) for s in "ABC"], ["P1", "P3", "P2"])


if __name__ == "__main__":
    unittest.main()
