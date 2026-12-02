import os
import unittest
from unittest import mock

from newsflow import title_patterns as tp
from newsflow.pipeline import build_short_youtube_metadata

PLAN = {
    "headline_ar": "سعر الدولار اليوم في البنك الأهلي 48.20 جنيه",
    "key_number_ar": "48.20 جنيه",
    "short_body_ar": "سعر الدولار في البنك الأهلي اليوم 48.20 جنيه حسب بيانات البنك.",
    "why_it_matters_ar": "",
}
STORY = {"title": "الدولار", "summary": "ملخص", "source": "Reuters", "link": "https://www.reuters.com/x", "plan": PLAN}


class TitleWiringTests(unittest.TestCase):
    def test_from_plan_p1_keeps_alyoum_and_number_last(self):
        title = tp.from_plan(PLAN, "C", 1)
        self.assertEqual(title, "سعر الدولار اليوم في البنك الأهلي 48.20 جنيه")
        self.assertLessEqual(len(title), 50)

    def test_from_plan_none_without_number_or_with_latin(self):
        self.assertIsNone(tp.from_plan({"headline_ar": "الدولار", "key_number_ar": ""}, "C", 1))
        self.assertIsNone(tp.from_plan({"headline_ar": "Gold 4000", "key_number_ar": "4000"}, "C", 1))

    def test_default_off_title_unchanged(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NEWSFLOW_TITLE_PATTERNS", None)
            off = build_short_youtube_metadata(STORY, "نص")[0]
        with mock.patch.dict(os.environ, {"NEWSFLOW_TITLE_PATTERNS": "1", "NEWSFLOW_FORMAT_STYLE": "C", "NEWSFLOW_TEST_DAY": "1"}):
            on = build_short_youtube_metadata(STORY, "نص")[0]
        self.assertEqual(on, "سعر الدولار اليوم في البنك الأهلي 48.20 جنيه")
        self.assertNotEqual(off, "")

    def test_bad_plan_falls_back_to_existing_title(self):
        bad = dict(STORY, plan=dict(PLAN, key_number_ar=""))
        with mock.patch.dict(os.environ, {"NEWSFLOW_TITLE_PATTERNS": "1"}):
            on = build_short_youtube_metadata(bad, "نص")[0]
        os.environ.pop("NEWSFLOW_TITLE_PATTERNS", None)
        self.assertEqual(on, build_short_youtube_metadata(bad, "نص")[0])


if __name__ == "__main__":
    unittest.main()
