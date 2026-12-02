import os
import re
import unittest
from unittest import mock

from newsflow import pipeline

PLAN = {
    "headline_ar": "سعر الدولار اليوم في البنك الأهلي 48.20 جنيه",
    "key_number_ar": "48.20 جنيه",
    "short_hook_ar": "الدولار عند 48.20 جنيه في البنك الأهلي.",
    "short_body_ar": "سعر الدولار في البنك الأهلي اليوم 48.20 جنيه للشراء حسب بيانات البنك.",
    "why_it_matters_ar": "",
}
STORY = {"title": "الدولار", "summary": "ملخص", "source": "Reuters", "link": "https://www.reuters.com/x", "plan": PLAN}
OLD_OUTRO = "ماذا يعني هذا لك بالتحديد"


class ShortClosingTests(unittest.TestCase):
    def setUp(self):
        os.environ.pop("NEWSFLOW_SHORT_CLOSING", None)

    def test_default_off_keeps_old_outro(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_LINK_LONG_PUBLIC_ONLY": "0"}):  # old always-link behaviour
            self.assertIn(OLD_OUTRO, pipeline.make_short_script(STORY, teaser=True))
        self.assertEqual(len(pipeline.planned_cards([STORY], short=True)[0]), 1)

    def test_on_replaces_whole_outro_with_one_line(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_SHORT_CLOSING": "1"}):
            for teaser in (True, False):
                script = pipeline.make_short_script(STORY, teaser=teaser)
                self.assertTrue(script.endswith(pipeline.SHORT_CLOSING_AR + "."))
                self.assertNotIn(OLD_OUTRO, script)
                self.assertNotIn("ليس نصيحة", script)
                self.assertNotIn("الفيديو الكامل", script)

    def test_end_frame_shows_disclaimer_and_source_arabic_only(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_SHORT_CLOSING": "1"}):
            cards, spoken = pipeline.planned_cards([STORY], short=True)
        self.assertEqual(len(cards), 2)
        self.assertEqual(len(spoken), 2)
        self.assertIn("ليس نصيحة استثمارية", cards[-1]["title"])
        self.assertTrue(cards[-1]["body"].startswith("المصدر"))
        self.assertFalse(re.search(r"[A-Za-z]", cards[-1]["title"] + cards[-1]["body"]))
        self.assertNotIn("ليس نصيحة", spoken[0] + spoken[1])


if __name__ == "__main__":
    unittest.main()
