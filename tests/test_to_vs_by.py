import unittest

from newsflow import scriptwriter as sw


class ToVsByTests(unittest.TestCase):
    def test_source_to_written_as_by_is_rejected(self):
        src = "Revenue rose to $15 million in the quarter, the company said."
        self.assertEqual(sw.preposition_mismatches("ارتفعت الإيرادات بـ 15 مليون دولار", src), ["15"])
        self.assertEqual(sw.preposition_mismatches("ارتفعت الإيرادات ب15 مليون دولار", src), ["15"])

    def test_source_by_written_as_to_is_rejected(self):
        src = "Profit increased by 15 million dollars."
        self.assertEqual(sw.preposition_mismatches("ارتفع الربح إلى 15 مليون دولار", src), ["15"])

    def test_correct_wording_passes(self):
        self.assertEqual(sw.preposition_mismatches("ارتفعت الإيرادات إلى 15 مليون دولار", "Revenue rose to $15 million"), [])
        self.assertEqual(sw.preposition_mismatches("ارتفع الربح بـ 15 مليون", "Profit increased by 15 million"), [])
        self.assertEqual(sw.preposition_mismatches("ارتفعت الإيرادات 15 مليون", "Revenue rose to $15 million"), [])

    def test_arabic_source(self):
        self.assertEqual(sw.preposition_mismatches("ارتفعت بـ 15 مليون", "ارتفعت الإيرادات إلى 15 مليون دولار"), ["15"])

    def test_validator_uses_it(self):
        story = {"id": "u", "title": "Revenue rose to $15 million", "summary": "Revenue rose to $15 million in the quarter, Reuters said in Egypt prices.", "rss_summary": "", "source": "Reuters"}
        plan = {"headline_ar": "الإيرادات ترتفع إلى 15 مليون دولار", "narration_ar": "ارتفعت الإيرادات بـ 15 مليون دولار خلال الربع.",
                "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
                "short_hook_ar": "15 مليون دولار هي الإيرادات الجديدة.", "short_body_ar": "ارتفعت الإيرادات بـ 15 مليون دولار خلال الربع.",
                "key_number_ar": "15 مليون دولار"}
        self.assertIsNone(sw.validate_story_plan(plan, story))


if __name__ == "__main__":
    unittest.main()
