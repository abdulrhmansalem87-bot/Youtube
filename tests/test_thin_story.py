import unittest
from newsflow import scriptwriter as sw


class ThinStoryTests(unittest.TestCase):
    def story(self, title, summary="", source="بلومبرغ - ماركتس"):
        return {"id": "t1", "title": title, "summary": summary, "source": source}

    def test_thin_headline_card_names_publisher_only(self):
        st = self.story("الهند تقلل نافذة الدولار الطارئة للمصافي النفطية")
        self.assertTrue(sw.is_thin_story(st))
        plan = sw.thin_plan(st)
        self.assertIn("بلومبرغ", plan["narration_ar"])
        self.assertNotIn("ماركتس", plan["narration_ar"])
        for marker in sw.INVENTED_CLAIM_MARKERS:
            self.assertNotIn(marker, plan["narration_ar"])

    def test_dollar_price_headline_without_figure_is_dropped(self):
        self.assertIsNone(sw.thin_plan(self.story("سعر الدولار اليوم في مصر بعد انخفاض الجنيه", source="CNN Business عربية - أسواق المال")))

    def test_publisher_alias(self):
        self.assertEqual(sw.publisher_name({"source": "CNBC عربية - أسواق المال"}), "سي إن إن بيزنس بالعربية")

    def test_generate_plan_thin_only_needs_no_llm(self):
        out = sw.generate_plan([self.story("الأسهم الجنوب أفريقية تتفوق على نظرائها في نوفمبر")])
        self.assertTrue(out["stories"]["t1"]["thin"])
        self.assertEqual(out["episode_title_ar"], "")
