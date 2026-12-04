import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from newsflow import pipeline
from tests.test_price_plan import TODAY, page


def fetch():
    return page()


class PriceFallbackTests(unittest.TestCase):
    def run_fb(self, env, stories, plan, **kw):
        with mock.patch.dict(os.environ, env, clear=False), tempfile.TemporaryDirectory() as d:
            return pipeline.price_plan_fallback(stories, plan, fetch=fetch, today=TODAY,
                                                history_path=str(Path(d) / "h.json"), **kw)

    def test_default_off_changes_nothing(self):
        stories = [{"id": "a"}]
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NEWSFLOW_PRICE_PLAN", None)
            self.assertEqual(self.run_fb({}, stories, None), (stories, None))

    def test_llm_plan_present_is_kept(self):
        stories = [{"id": "a"}]
        plan = {"stories": {"a": {"headline_ar": "x"}}}
        out = self.run_fb({"NEWSFLOW_PRICE_PLAN": "1", "NEWSFLOW_FORMAT_STYLE": "A"}, stories, plan)
        self.assertEqual(out, (stories, plan))

    def test_missing_plan_uses_price_story_that_passes_the_short_rule(self):
        out, plan = self.run_fb({"NEWSFLOW_PRICE_PLAN": "1", "NEWSFLOW_FORMAT_STYLE": "A"}, [{"id": "a"}], None)
        self.assertIsNone(plan)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["id"].startswith("cbe-usd-"))
        self.assertTrue(pipeline.short_has_plan(out[0]))
        self.assertEqual(out[0]["attribution_source"]["name"], "البنك المركزي المصري")

    def test_one_story_per_slot_in_order(self):
        out, _ = self.run_fb({"NEWSFLOW_PRICE_PLAN": "1"}, [{"id": "a"}, {"id": "b"}, {"id": "c"}], None)
        self.assertEqual([s["plan"]["price"]["code"] for s in out], ["USD", "KWD", "SAR"])

    def test_stale_page_fails_closed(self):
        stale = [{"id": "a"}]
        with mock.patch.dict(os.environ, {"NEWSFLOW_PRICE_PLAN": "1"}), tempfile.TemporaryDirectory() as d:
            from datetime import timedelta
            out = pipeline.price_plan_fallback(stale, None, fetch=fetch, today=TODAY + timedelta(days=5),
                                               history_path=str(Path(d) / "h.json"))
        self.assertEqual(out, (stale, None))


if __name__ == "__main__":
    unittest.main()
