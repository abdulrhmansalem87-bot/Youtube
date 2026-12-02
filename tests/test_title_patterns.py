import unittest

from newsflow import title_patterns as tp


class TitlePatternTests(unittest.TestCase):
    def test_p1_asset_first_number_last(self):
        self.assertEqual(tp.make_title("P1", "سعر الدولار", "48.20 جنيه", qualifier="في البنك الأهلي"),
                         ("سعر الدولار اليوم في البنك الأهلي 48.20 جنيه", "P1"))
        self.assertLessEqual(len(tp.make_title("P1", "سعر الدولار", "48.20 جنيه", qualifier="في البنك الأهلي")[0]), 50)

    def test_p3_only_when_value_changed(self):
        t, used = tp.make_title("P3", "الدولار", "48.20", previous="48.10")
        self.assertEqual(used, "P3")
        self.assertTrue(t.endswith("الرقم الجديد 48.20"))
        self.assertEqual(tp.make_title("P3", "الدولار", "48.20", previous="48.20")[1], "P1")
        self.assertEqual(tp.make_title("P3", "الدولار", "48.20")[1], "P1")

    def test_p2_statement_no_question_mark(self):
        t, used = tp.make_title("P2", "التضخم", "12%", other=("شهادة الأهلي", "18.85%"))
        self.assertEqual(used, "P2")
        self.assertEqual(t, "الفرق بين التضخم وشهادة الأهلي بالأرقام")
        self.assertNotIn("؟", t)

    def test_long_falls_back_and_never_over_limit(self):
        t, used = tp.make_title("P2", "سعر جرام الذهب عيار 21 في مصر", "4,350 جنيه", other=("شهادات البنك الأهلي المصري", "18.85%"))
        self.assertLessEqual(len(t), 50)
        self.assertEqual(used, "P2")

    def test_guardrails(self):
        for bad in ("اشتري الذهب 4000", "فرصة الذهب 4000", "الذهب 2 ديسمبر 4000", "الذهب 2/12 4000", "الذهب 4000؟", "Gold 4000", "الذهب 4000 | تفاصيل"):
            self.assertTrue(tp.guardrail_problems(bad), bad)
        self.assertTrue(tp.guardrail_problems("الذهب عيار"))
        with self.assertRaises(ValueError):
            tp.make_title("P1", "اشتري الذهب", "4000")

    def test_rotation(self):
        self.assertEqual([tp.pattern_for(s, 1) for s in "ABC"], ["P3", "P2", "P1"])
        self.assertEqual([tp.pattern_for(s, 4) for s in "ABC"], ["P2", "P1", "P3"])
        self.assertEqual([tp.pattern_for(s, 6) for s in "ABC"], ["P1", "P3", "P2"])


if __name__ == "__main__":
    unittest.main()
