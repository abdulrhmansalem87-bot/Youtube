import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from newsflow import fact_check, llm, pipeline
from tests.test_price_plan import TODAY, page


def fake_post(url, payload, key, service):
    """Tavily answers; every LLM provider is down (503)."""
    if "tavily" in url:
        return {"results": [{"title": "t", "url": "https://www.reuters.com/a", "content": "c", "raw_content": "c"}]}
    raise RuntimeError(f"{service} HTTP 503: service unavailable")


class FactCheckWithAllProvidersDown(unittest.TestCase):
    def setUp(self):
        llm.reset_cooldown()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": "gsk_testtesttest", "TAVILY_API_KEY": "tvly-testtesttest",
                                                "CEREBRAS_API_KEY": "csk-testtesttest", "NEWSFLOW_PRICE_PLAN": "1",
                                                "NEWSFLOW_FORMAT_STYLE": "A"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        llm.reset_cooldown()

    def test_fact_check_does_not_crash_and_rescue_builds_the_price_short(self):
        stories = [{"id": "n1", "title": "Global oil prices rise as supply tightens in the Gulf region today", "summary": "x" * 120,
                    "rss_summary": "x" * 120, "source": "Reuters", "link": "https://www.reuters.com/a"}]
        with mock.patch.object(fact_check, "_post_json", fake_post):
            report = fact_check.fact_check_stories(stories, [{"story_id": "n1"}])
        self.assertEqual(report["verified_count"], 0)
        self.assertTrue(llm.all_down())
        with tempfile.TemporaryDirectory() as d:
            out = pipeline.price_rescue_stories([], 1, fetch=lambda: page(), today=TODAY, history_path=str(Path(d) / "h.json"))
        self.assertEqual(len(out), 1)
        self.assertTrue(pipeline.short_has_plan(out[0]))
        self.assertTrue(out[0]["id"].startswith("cbe-usd-"))


if __name__ == "__main__":
    unittest.main()
