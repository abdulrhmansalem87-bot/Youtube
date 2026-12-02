import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from datetime import timedelta

from newsflow import llm, pipeline
from tests.test_price_plan import TODAY, page


def fetch():
    return page()


def down_post(url, payload, key, label):
    raise RuntimeError(label + " HTTP 503: unavailable")


class PriceRescueTests(unittest.TestCase):
    def setUp(self):
        llm.reset_cooldown()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": "gsk_testtesttest", "NEWSFLOW_PRICE_PLAN": "1", "NEWSFLOW_FORMAT_STYLE": "A"})
        self.env.start()
        self.dir = tempfile.TemporaryDirectory()
        self.hist = str(Path(self.dir.name) / "h.json")

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()
        llm.reset_cooldown()

    def rescue(self, eligible=(), today=TODAY, max_stories=1):
        return pipeline.price_rescue_stories(list(eligible), max_stories, fetch=fetch, today=today, history_path=self.hist)

    def kill_llm(self):
        with self.assertRaises(RuntimeError):
            llm.chat({"messages": []}, "svc", post=down_post)
        self.assertTrue(llm.all_down())

    def test_total_llm_failure_gives_a_price_short_with_zero_llm_calls(self):
        self.kill_llm()
        calls = []
        with mock.patch.object(llm, "chat", side_effect=lambda *a, **k: calls.append(1)):
            out = self.rescue()
            stories = out
            script_plan = None if stories and all(pipeline.has_price_plan(s) for s in stories) else "WOULD_CALL_LLM"
            stories, script_plan = pipeline.price_plan_fallback(stories, script_plan, fetch=fetch, today=TODAY, history_path=self.hist)
        self.assertEqual(calls, [])
        self.assertIsNone(script_plan)
        self.assertEqual(len(stories), 1)
        self.assertTrue(stories[0]["id"].startswith("cbe-usd-"))
        self.assertTrue(pipeline.short_has_plan(stories[0]))
        self.assertEqual(stories[0]["attribution_source"]["name"], "البنك المركزي المصري")

    def test_llm_up_changes_nothing(self):
        with mock.patch.object(llm, "available", return_value=True):
            self.assertEqual(self.rescue(), [])

    def test_stories_that_passed_are_kept(self):
        self.kill_llm()
        kept = [{"id": "x"}]
        self.assertEqual(self.rescue(kept), kept)

    def test_flag_off_changes_nothing(self):
        self.kill_llm()
        with mock.patch.dict(os.environ, {"NEWSFLOW_PRICE_PLAN": "0"}):
            self.assertEqual(self.rescue(), [])

    def test_stale_cbe_page_fails_closed(self):
        self.kill_llm()
        self.assertEqual(self.rescue(today=TODAY + timedelta(days=2)), [])

    def test_no_key_counts_as_llm_down(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GROQ_API_KEY", None)
            for k in ("CEREBRAS_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
                os.environ.pop(k, None)
            self.assertEqual(len(self.rescue()), 1)

    def test_a_good_answer_clears_the_down_flag(self):
        self.kill_llm()
        llm.COOLDOWN.clear()
        llm.chat({"messages": []}, "svc", post=lambda *a: {"choices": [{"message": {"content": "{}"}}]})
        self.assertFalse(llm.all_down())


if __name__ == "__main__":
    unittest.main()
