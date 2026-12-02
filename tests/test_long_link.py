import os
import unittest
from unittest import mock

from newsflow import pipeline

PLAN = {"id": "s1", "source": "رويترز", "fact_check_status": "supported",
        "plan": {"headline_ar": "الدولار 53.99 جنيه", "key_number_ar": "53.99 جنيه", "narration_ar": "نص الخبر هنا بالتفصيل الكافي.",
                 "why_it_matters_ar": "x", "short_hook_ar": "53.99 جنيه سعر الدولار اليوم.", "short_body_ar": "السعر في البنوك المصرية."}}
URL = "https://youtu.be/abc"


class LongLinkTests(unittest.TestCase):
    def setUp(self):
        pipeline.UPLOAD_STATE.clear()
        self.env = mock.patch.dict(os.environ, {"NEWSFLOW_ROUTINE_PUBLIC": "false"})
        self.env.start()
        os.environ.pop("NEWSFLOW_LINK_LONG_PUBLIC_ONLY", None)

    def tearDown(self):
        self.env.stop()
        pipeline.UPLOAD_STATE.clear()

    def test_private_or_scheduled_long_is_not_linked(self):
        pipeline.UPLOAD_STATE[URL] = {"status": "private", "scheduled": False}
        self.assertFalse(pipeline.long_link_ok(URL, {"s1"}, "s1"))
        pipeline.UPLOAD_STATE[URL] = {"status": "private", "scheduled": True}
        self.assertFalse(pipeline.long_link_ok(URL, {"s1"}, "s1"))
        self.assertFalse(pipeline.long_link_ok("https://youtu.be/unknown", {"s1"}, "s1"))

    def test_public_long_of_the_same_story_is_linked(self):
        pipeline.UPLOAD_STATE[URL] = {"status": "public", "scheduled": False}
        self.assertTrue(pipeline.long_link_ok(URL, {"s1", "s2"}, "s1"))

    def test_different_story_is_not_linked_even_if_public(self):
        pipeline.UPLOAD_STATE[URL] = {"status": "public", "scheduled": False}
        self.assertFalse(pipeline.long_link_ok(URL, {"s2"}, "s1"))

    def test_spoken_details_line_only_when_the_link_will_exist(self):
        with mock.patch.object(pipeline, "IS_TECH", False):
            plain = pipeline.make_short_script(PLAN, teaser=True)
            self.assertNotIn("الفيديو الكامل", plain)
            self.assertIn(pipeline.TEASER_DISCLAIMER_AR, plain)
            with mock.patch.dict(os.environ, {"NEWSFLOW_ROUTINE_PUBLIC": "true"}), \
                    mock.patch.object(pipeline, "auto_public_enabled", return_value=True):
                os.environ.pop("NEWSFLOW_PUBLISH_DELAY_HOURS", None)
                self.assertTrue(pipeline.long_link_expected())
                self.assertIn("الفيديو الكامل", pipeline.make_short_script(PLAN, teaser=True))
                with mock.patch.dict(os.environ, {"NEWSFLOW_PUBLISH_DELAY_HOURS": "12"}):
                    self.assertFalse(pipeline.long_link_expected())

    def test_switch_restores_old_behaviour(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_LINK_LONG_PUBLIC_ONLY": "0"}), mock.patch.object(pipeline, "IS_TECH", False):
            self.assertTrue(pipeline.long_link_ok(URL, set(), "s1"))
            self.assertIn("الفيديو الكامل", pipeline.make_short_script(PLAN, teaser=True))


if __name__ == "__main__":
    unittest.main()
