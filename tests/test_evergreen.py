import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from newsflow import evergreen as ev
from newsflow import pipeline


def topic(**kw):
    base = {"id": "t1", "title": "معنى التضخم", "hook": "التضخم يعني ارتفاع الأسعار.",
            "body": " ".join(["كلمة"] * 50), "source_name": "البنك المركزي المصري",
            "source_url": "https://www.cbe.org.eg/ar/x", "hashtags": ["أ", "ب", "ج"], "card": "ارتفاع عام"}
    base.update(kw)
    return base


class LibraryTests(unittest.TestCase):
    def test_shipped_topics_all_build(self):
        for t in ev.load_topics():
            story = ev.build_story(t, "A")
            self.assertFalse(re.search(r"[A-Za-z]", story["plan"]["narration_ar"]))
            self.assertTrue(pipeline.has_price_plan(story))

    def test_story_shape(self):
        s = ev.build_story(topic(), "A")
        self.assertEqual(s["id"], "evergreen-t1")
        self.assertEqual(s["fact_check_status"], "supported_single_source")
        self.assertEqual(s["attribution_source"]["name"], "البنك المركزي المصري")
        self.assertEqual(s["plan"]["headline_ar"], "معنى التضخم")
        self.assertTrue(s["plan"]["deterministic"])


class FailClosedTests(unittest.TestCase):
    def bad(self, **kw):
        with self.assertRaises(ev.EvergreenError):
            ev.build_story(topic(**kw), "A")

    def test_non_official_source(self):
        self.bad(source_url="https://example.com/a")
        self.bad(source_url="http://www.cbe.org.eg/a")
        self.bad(source_url="https://cbe.org.eg.evil.com/a")

    def test_latin_letters(self):
        self.bad(body=" ".join(["كلمة"] * 49) + " CPI")
        self.bad(source_name="CBE")

    def test_title_rules(self):
        self.bad(title="ما هو التضخم؟")
        self.bad(title="التضخم 2026")
        self.bad(title="ا" * 46)

    def test_aggregator_source(self):
        self.bad(source_name="جوجل نيوز")

    def test_length_window(self):
        self.bad(body="كلمة " * 10)
        self.bad(body="كلمة " * 200)

    def test_missing_and_hashtags(self):
        self.bad(hook="")
        self.bad(hashtags=["أ", "ب"])


class SelectionTests(unittest.TestCase):
    def test_pick_by_env_and_default(self):
        topics = [topic(id="a"), topic(id="b")]
        self.assertEqual(ev.pick_topic(topics)["id"], "a")
        with mock.patch.dict(os.environ, {"NEWSFLOW_EVERGREEN_TOPIC": "b"}):
            self.assertEqual(ev.pick_topic(topics)["id"], "b")
        with self.assertRaises(ev.EvergreenError):
            ev.pick_topic(topics, "zzz")

    def test_blocked_topic_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "t.json"
            f.write_text(json.dumps([topic(source_url="https://example.com")]), encoding="utf-8")
            self.assertEqual(ev.evergreen_stories("A", path=f), [])

    def test_mode_flag_and_disclaimer(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "evergreen"}):
            self.assertTrue(ev.evergreen_mode())
            self.assertEqual(pipeline.end_disclaimer_ar(), "محتوى تعليمي، وليس نصيحة استثمارية")
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": ""}):
            self.assertFalse(ev.evergreen_mode())
            self.assertEqual(pipeline.end_disclaimer_ar(), pipeline.SHORT_END_DISCLAIMER_AR)


class EffectGateTests(unittest.TestCase):
    def test_evergreen_story_passes_effect_gate_news_does_not(self):
        story = ev.build_story(topic(), "A")
        self.assertTrue(pipeline.short_has_effect(story))
        self.assertFalse(pipeline.short_has_effect({"title": "x", "summary": "y", "plan": {}}))


if __name__ == "__main__":
    unittest.main()


class FootageTests(unittest.TestCase):
    def test_queries_only_in_evergreen_mode(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": ""}):
            self.assertEqual(ev.footage_queries(), [])
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "evergreen", "NEWSFLOW_EVERGREEN_TOPIC": "inflation"}):
            qs = ev.footage_queries()
            self.assertGreaterEqual(len(qs), 3)
            self.assertTrue(all(not re.search(r"loan|bank|green|sign", q) for q in qs))

    def test_card_with_source_line_keeps_topic_query(self):
        from newsflow import broll
        card = {"title": "المصدر: البنك المركزي المصري", "body": "محتوى تثقيفي وليس نصيحة مالية"}
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "evergreen", "NEWSFLOW_EVERGREEN_TOPIC": "inflation"}):
            self.assertNotIn("loan", broll._english_query(card))
            self.assertIn("supermarket", broll._english_query(card))

    def test_same_shoot_counts_once_in_evergreen(self):
        from newsflow import broll
        c = [{"id": 1, "page": "https://www.pexels.com/video/aisle-111/"},
             {"id": 2, "page": "https://www.pexels.com/video/aisle-222/"},
             {"id": 3, "page": "https://www.pexels.com/video/cart-333/"}]
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "evergreen"}):
            sel, _ = broll._select_distinct_candidates(c, 2)
        self.assertEqual([x["id"] for x in sel], [1, 3])

    def test_block_tokens_cover_green_screen_and_costume(self):
        from newsflow import broll
        for t in ("green", "chroma", "cosplay", "wig", "sign", "loans"):
            self.assertIn(t, broll.GENERIC_FOOTAGE_BLOCK_TOKENS)


class ExtraSourceTests(unittest.TestCase):
    def test_extra_sources_in_short_description(self):
        story = ev.build_story([t for t in ev.load_topics() if t["id"] == "tbills"][0], "A")
        _title, desc, _tags = pipeline.build_short_youtube_metadata(story, "")
        self.assertIn("1. ", desc)
        self.assertIn("2. ", desc)
        self.assertIn("auctions-overview", desc)
        self.assertIn("egp-t-bills", desc)

    def test_extra_source_must_be_official(self):
        with self.assertRaises(ev.EvergreenError):
            ev.build_story(topic(extra_sources=[{"name": "موقع", "url": "https://example.com/x"}]), "A")
        with self.assertRaises(ev.EvergreenError):
            ev.build_story(topic(extra_sources=[{"name": "CBE", "url": "https://www.cbe.org.eg/ar/x"}]), "A")

    def test_tax_topic_links_ecsd(self):
        story = ev.build_story([t for t in ev.load_topics() if t["id"] == "tbills-tax"][0], "A")
        _t, desc, _g = pipeline.build_short_youtube_metadata(story, "")
        self.assertIn("ecsd.org.eg", desc)

    def test_evergreen_short_description_passes_validator(self):
        for t in ev.load_topics():
            story = ev.build_story(t, "A")
            title, desc, tags = pipeline.build_short_youtube_metadata(story, "")
            pipeline.validate_youtube_metadata(title, desc, short=True)
            self.assertTrue(desc.startswith(title))
            self.assertIn("محتوى تعليمي، وليس نصيحة استثمارية", desc)
            self.assertNotIn("أخبار اقتصادية", tags)


class CardFitTests(unittest.TestCase):
    def test_arabic_card_text_wraps_inside_the_frame(self):
        from newsflow import number_card
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "c.png"
            number_card.make_number_card("من كل 100 جنيه عائد: 80 جنيهًا صافي", "ضريبة عوائد أذون الخزانة", [], "المصدر: مصلحة الضرائب المصرية", "", out)
            from PIL import Image
            im = Image.open(out).convert("RGB")
            w, h = im.size
            # no gold pixels touch the left or right edge in the card block rows
            for y in range(int(h * 0.1), int(h * 0.45), 4):
                for x in (0, 1, 2, w - 3, w - 2, w - 1):
                    r, g, b = im.getpixel((x, y))
                    self.assertFalse(r > 150 and g > 120 and b < 130, (x, y))

    def test_text_in_footage_names_blocked(self):
        from newsflow import broll
        for t in ("scam", "credit", "card", "document", "documents", "paper", "flag", "flags", "banner", "emblem"):
            self.assertIn(t, broll.GENERIC_FOOTAGE_BLOCK_TOKENS)


class ShortsOnlyTests(unittest.TestCase):
    def test_evergreen_uploads_only_the_short_by_default(self):
        from newsflow import pipeline
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "evergreen"}, clear=False):
            os.environ.pop("NEWSFLOW_EG_UPLOAD_LONG", None)
            self.assertTrue(pipeline.evergreen_shorts_only())
            os.environ["NEWSFLOW_EG_UPLOAD_LONG"] = "1"
            self.assertFalse(pipeline.evergreen_shorts_only())

    def test_news_mode_unchanged(self):
        from newsflow import pipeline
        with mock.patch.dict(os.environ, {"NEWSFLOW_MODE": "news"}, clear=False):
            self.assertFalse(pipeline.evergreen_shorts_only())


class LengthEstimateTests(unittest.TestCase):
    """The library must predict the audio the pipeline renders, not just hook+body at a guessed rate."""

    MEASURED_SHORT_SECONDS = {  # real edge-tts audio of the rendered Short at the production rate (+8%), Dec 4 2026
        "inflation": {"shakir": 35.67, "salma": 40.61},
        "tbills": {"shakir": 40.73, "salma": 48.58},
        "tbills-tax": {"salma": 43.38},
        "bank-no-data-requests": {"shakir": 44.37},
    }

    def test_estimate_counts_the_attribution_and_the_closing(self):
        t = topic()
        hook_body = len(f"{t['hook']} {t['body']}".split())
        self.assertGreaterEqual(ev.spoken_words(t) - hook_body, 15)
        self.assertGreater(ev.seconds_for(t, "A"), hook_body / 2.3)

    def test_estimates_stay_close_to_the_measured_audio(self):
        for t in ev.load_topics():
            for voice, real in self.MEASURED_SHORT_SECONDS.get(t["id"], {}).items():
                est = ev.spoken_seconds(t, voice)
                self.assertLessEqual(abs(est - real), 8.0, f"{t['id']} {voice}: estimated {est:.1f}s vs measured {real}s")

    def test_a_topic_near_the_gate_is_reported_not_blocked(self):
        with mock.patch("builtins.print") as printed:
            story = ev.build_story(topic(body=" ".join(["كلمة"] * 85)), "A")
        self.assertTrue(story["plan"]["short_body_ar"])
        self.assertTrue(any("[EVERGREEN_LENGTH_RISK]" in str(c.args[0]) for c in printed.call_args_list))

    def test_a_length_no_render_path_accepts_still_raises(self):
        for body in ("كلمة " * 10, "كلمة " * 200):
            with self.assertRaises(ev.EvergreenError):
                ev.build_story(topic(body=body), "A")
