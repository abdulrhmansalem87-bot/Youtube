"""Tests for the silent نجوم lane: spec fields, card text, titles, timeline and the render path."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image, features

from newsflow import silent


class LaneSpecTests(unittest.TestCase):
    def test_seven_lanes_in_spec_order(self):
        self.assertEqual(list(silent.LANES), silent.LANE_ORDER)
        self.assertEqual([silent.LANES[key]["number"] for key in silent.LANE_ORDER], [1, 2, 3, 4, 5, 6, 7])

    def test_every_lane_carries_the_spec_fields(self):
        for key in silent.LANE_ORDER:
            config = silent.LANES[key]
            for field in ("name", "palette", "format", "footage", "disclaimer", "max_seconds", "hashtags"):
                self.assertIn(field, config, f"{key} missing {field}")
            self.assertIn(config["footage"], ("A", "A+B", "B+A"))
            self.assertEqual(len(config["hashtags"]), 3)
            self.assertTrue(config["disclaimer"].endswith("."))
            self.assertFalse(silent.LATIN.search(config["disclaimer"]))
            self.assertFalse(silent.LATIN.search(config["name"]))
            self.assertEqual(set(config["palette"]), {"bg", "accent", "tag"})

    def test_lane_disclaimers_are_the_spec_wording(self):
        expected = {
            "lowest-price": "الأسعار تتغير؛ تحقق من صفحة البائع.",
            "gift-10s": "الاقتراح للإلهام وليس توصية شراء.",
            "quiet-home": "للاسترخاء فقط، وليس بديلا عن نصيحة مختص.",
            "care-routine": "معلومات عامة وليست نصيحة طبية.",
            "mens-style": "الذوق شخصي؛ الاقتراح عام.",
            "outdoor": "تحقق من الظروف وقواعد السلامة قبل السفر.",
            "new-arrival": "المواصفات من صفحة الصانع وقد تختلف حسب السوق.",
        }
        for lane, text in expected.items():
            self.assertEqual(silent.LANES[lane]["disclaimer"], text)

    def test_step_lanes_get_eighteen_seconds_and_the_rest_fifteen(self):
        self.assertEqual(silent.LANES["care-routine"]["max_seconds"], silent.STEP_MAX_SECONDS)
        self.assertEqual(silent.LANES["new-arrival"]["max_seconds"], silent.STEP_MAX_SECONDS)
        for lane in ("lowest-price", "gift-10s", "quiet-home", "mens-style", "outdoor"):
            self.assertEqual(silent.LANES[lane]["max_seconds"], silent.DEFAULT_MAX_SECONDS)

    def test_every_lane_hook_fits_four_words(self):
        for lane in silent.LANE_ORDER:
            hook = silent.LANES[lane]["hook"]
            if hook:
                self.assertLessEqual(len(silent.card_words(hook)), silent.MAX_WORDS, lane)
        self.assertEqual(silent.LANES["gift-10s"]["hook"], "هدية في عشر ثوان")

    def test_animation_only_lanes_never_take_stock(self):
        for lane in ("lowest-price", "care-routine", "new-arrival"):
            self.assertEqual(silent.LANES[lane]["footage"], "A")

    def test_unknown_lane_is_refused(self):
        with self.assertRaises(RuntimeError):
            silent.lane_config("nope")


class CardTextTests(unittest.TestCase):
    def test_accepts_four_arabic_words(self):
        self.assertEqual(silent.validate_card_text("سعر رسمي في الصفحة", "lowest-price"), "سعر رسمي في الصفحة")

    def test_refuses_latin_on_screen(self):
        with self.assertRaises(RuntimeError):
            silent.validate_card_text("سعر iPhone", "lowest-price")

    def test_refuses_more_than_four_words(self):
        with self.assertRaises(RuntimeError):
            silent.validate_card_text("سعر أقل من أول أمس بكثير", "lowest-price")

    def test_refuses_empty_card(self):
        with self.assertRaises(RuntimeError):
            silent.validate_card_text("   ", "lowest-price")

    def test_refuses_a_verdict(self):
        for word in ("الأفضل", "مضمون", "يعالج"):
            with self.assertRaises(RuntimeError):
                silent.validate_card_text(f"هذا {word}", "new-arrival")

    def test_a_price_drop_claim_needs_an_old_price(self):
        for claim in ("انخفض السعر", "خصم كبير", "تخفيض اليوم"):
            with self.assertRaises(RuntimeError):
                silent.validate_card_text(claim, "lowest-price")

    def test_qualified_cheapest_on_the_page_is_allowed(self):
        self.assertEqual(silent.validate_card_text("السعر الرسمي اليوم", "lowest-price"),
                         "السعر الرسمي اليوم")
        self.assertEqual(silent.LANES["lowest-price"]["hook"], "السعر الرسمي اليوم")

    def test_source_line_needs_a_named_arabic_source(self):
        self.assertEqual(silent.source_line("هيئة الغذاء"), "المصدر: هيئة الغذاء")
        for bad in ("", "   ", "FDA"):
            with self.assertRaises(RuntimeError):
                silent.source_line(bad)

    def test_build_cards_ends_with_disclaimer_and_source(self):
        cards = silent.build_cards("lowest-price", "سعر رسمي في الصفحة", "سعر رسمي", "", "صفحة الصانع")
        self.assertEqual([card["kind"] for card in cards], ["card", "card", "disclaimer", "source"])
        self.assertEqual(cards[-2]["text"], silent.LANES["lowest-price"]["disclaimer"])
        self.assertEqual(cards[-1]["text"], "المصدر: صفحة الصانع")

    def test_build_cards_caps_content_at_three(self):
        cards = silent.build_cards("lowest-price", "سعر رسمي في الصفحة", "سعر رسمي", "رقم واحد", "صفحة الصانع")
        self.assertEqual(len([card for card in cards if card["kind"] == "card"]), silent.MAX_CARDS)


class TimelineTests(unittest.TestCase):
    def test_timeline_ends_with_the_disclaimer_and_the_source_line(self):
        for lane in silent.LANE_ORDER:
            cards = silent.build_cards(lane, "كارت أول", "كارت ثان", "كارت ثالث", "جهة رسمية")
            seconds = silent.plan_timeline(cards, lane)
            self.assertEqual(len(seconds), len(cards))
            self.assertAlmostEqual(seconds[-2], silent.DISCLAIMER_SECONDS)
            self.assertAlmostEqual(seconds[-1], silent.SOURCE_SECONDS)
            self.assertGreaterEqual(seconds[0], silent.HOOK_MIN_SECONDS)

    def test_timeline_stays_inside_the_lane_cap(self):
        for lane in silent.LANE_ORDER:
            cards = silent.build_cards(lane, "كارت أول", "كارت ثان", "كارت ثالث", "جهة رسمية")
            total = sum(silent.plan_timeline(cards, lane)) + silent.LOOP_TAIL_SECONDS
            self.assertLessEqual(total, silent.LANES[lane]["max_seconds"] + 0.001, lane)
            self.assertGreaterEqual(total, silent.SILENT_MIN_SECONDS, lane)

    def test_timeline_needs_the_disclaimer_and_source(self):
        cards = [{"kind": "card", "text": "كارت أول"}]
        with self.assertRaises(RuntimeError):
            silent.plan_timeline(cards, "lowest-price")

    def test_timeline_refuses_more_than_three_content_cards(self):
        cards = [{"kind": "card", "text": f"كارت {index}"} for index in range(4)]
        cards.append({"kind": "disclaimer", "text": silent.LANES["lowest-price"]["disclaimer"]})
        cards.append({"kind": "source", "text": "المصدر: جهة رسمية"})
        with self.assertRaises(RuntimeError):
            silent.plan_timeline(cards, "lowest-price")


class TitleAndDescriptionTests(unittest.TestCase):
    def test_title_needs_a_number_and_the_source_name(self):
        self.assertEqual(silent.validate_title("هاتف بسعر 19999 من صفحة الصانع", "صفحة الصانع"),
                         "هاتف بسعر 19999 من صفحة الصانع")
        with self.assertRaises(RuntimeError):
            silent.validate_title("هاتف بسعر جديد من صفحة الصانع", "صفحة الصانع")
        with self.assertRaises(RuntimeError):
            silent.validate_title("هاتف بسعر 19999 من متجر", "صفحة الصانع")

    def test_title_refuses_hashtag_and_question_mark(self):
        with self.assertRaises(RuntimeError):
            silent.validate_title("سعر 19999 #عرض من صفحة الصانع", "صفحة الصانع")
        with self.assertRaises(RuntimeError):
            silent.validate_title("سعر 19999 هل يستحق من صفحة الصانع؟", "صفحة الصانع")

    def test_title_stays_under_sixty_characters(self):
        with self.assertRaises(RuntimeError):
            silent.validate_title("سعر " + "١" * 60 + " من صفحة الصانع", "صفحة الصانع")

    def test_description_carries_source_url_disclaimer_and_four_hashtags(self):
        text = silent.description("سعر 19999 من صفحة الصانع", "lowest-price", "جملة واقعية.",
                                  "صفحة الصانع", "https://example.com/p")
        lines = text.splitlines()
        self.assertIn("https://example.com/p", lines[1])
        self.assertEqual(lines[2], silent.LANES["lowest-price"]["disclaimer"])
        tags = lines[3].split()
        self.assertEqual(len(tags), 4)
        self.assertIn("#Shorts", tags)

    def test_description_needs_a_logged_url(self):
        with self.assertRaises(RuntimeError):
            silent.description("سعر 19999 من صفحة الصانع", "lowest-price", "جملة.", "صفحة الصانع", "")


class StarAndSafeAreaTests(unittest.TestCase):
    def test_star_has_ten_points_and_the_gold_colour(self):
        points = silent.star_points(100, 100, 50, 21)
        self.assertEqual(len(points), 10)
        self.assertAlmostEqual(points[0][0], 100, places=6)
        self.assertAlmostEqual(points[0][1], 50, places=6)
        self.assertEqual(silent.GOLD, (233, 190, 88))

    @unittest.skipUnless(features.check("raqm"), "Arabic shaping (raqm) is required to draw cards")
    def test_cards_stay_inside_the_safe_area_and_respect_minimum_sizes(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            hook = silent.card_png({"kind": "card", "text": "انخفض السعر"}, work / "hook.png", "lowest-price")
            silent.check_safe_area(hook)
            self.assertGreaterEqual(hook["font_px"], silent.HOOK_PX)
            card = silent.card_png({"kind": "card", "text": "سعر رسمي واحد"}, work / "card.png", "new-arrival")
            silent.check_safe_area(card)
            self.assertGreaterEqual(card["font_px"], silent.CARD_PX)
            disclaimer = silent.card_png(
                {"kind": "disclaimer", "text": silent.LANES["care-routine"]["disclaimer"]},
                work / "disclaimer.png", "care-routine")
            silent.check_safe_area(disclaimer)
            self.assertGreaterEqual(disclaimer["font_px"], silent.DISCLAIMER_PX)
            source = silent.card_png({"kind": "source", "text": "المصدر: هيئة الغذاء"},
                                     work / "source.png", "care-routine")
            silent.check_safe_area(source)
            self.assertGreaterEqual(source["font_px"], silent.SOURCE_PX)

    @unittest.skipUnless(features.check("raqm"), "Arabic shaping (raqm) is required to draw cards")
    def test_safe_area_check_rejects_text_outside_the_frame(self):
        with self.assertRaises(RuntimeError):
            silent.check_safe_area({"kind": "card", "text": "x", "font_px": 120, "minimum_px": 110,
                                    "text_box": [10, 400, 900, 600]})
        with self.assertRaises(RuntimeError):
            silent.check_safe_area({"kind": "card", "text": "x", "font_px": 80, "minimum_px": 110,
                                    "text_box": [200, 400, 900, 600]})


class LoopTests(unittest.TestCase):
    def test_identical_frames_match(self):
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp) / "a.png"
            last = Path(temp) / "b.png"
            Image.new("RGB", (64, 64), (20, 30, 40)).save(first)
            Image.new("RGB", (64, 64), (20, 30, 40)).save(last)
            self.assertTrue(silent.loop_matches(first, last))

    def test_different_frames_do_not_match(self):
        with tempfile.TemporaryDirectory() as temp:
            first = Path(temp) / "a.png"
            last = Path(temp) / "b.png"
            Image.new("RGB", (64, 64), (0, 0, 0)).save(first)
            Image.new("RGB", (64, 64), (255, 255, 255)).save(last)
            self.assertFalse(silent.loop_matches(first, last))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and features.check("raqm"),
                     "ffmpeg, ffprobe and raqm are required for a real render")
@unittest.skipUnless(os.getenv("NOJOOM_E2E") == "1", "set NOJOOM_E2E=1 to run the real render")
class RenderTests(unittest.TestCase):
    def test_animation_only_lane_renders_a_closed_silent_loop(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            cards = silent.build_cards("lowest-price", "السعر الرسمي اليوم", "سعر رسمي واحد", "", "صفحة الصانع")
            output = work / "short.mp4"
            silent.make_silent_short(cards, output, "lowest-price")
            report = silent.validate_silent_short(output, "lowest-price")
            self.assertFalse(report["audio"])
            self.assertLessEqual(report["duration"], silent.DEFAULT_MAX_SECONDS + 0.05)
            self.assertGreaterEqual(report["duration"], silent.SILENT_MIN_SECONDS)

    def test_stock_lane_needs_clips(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            cards = silent.build_cards("quiet-home", "هدوء البيت", "ضوء دافئ", "", "جهة رسمية")
            with self.assertRaises(RuntimeError):
                silent.make_silent_short(cards, work / "short.mp4", "quiet-home")


if __name__ == "__main__":
    unittest.main()


class GiftCountdownTests(unittest.TestCase):
    """Lane 2 counts ten to zero on screen, so the number is a pure function of time."""

    def test_countdown_starts_at_ten_and_lands_on_zero(self):
        self.assertEqual(silent.countdown_value(0.0, 0.0), 10)
        self.assertEqual(silent.countdown_value(0.0, 0.9), 10)
        self.assertEqual(silent.countdown_value(0.0, 1.0), 9)
        self.assertEqual(silent.countdown_value(3.5, 0.0), 7)
        self.assertEqual(silent.countdown_value(3.5, 2.9), 4)
        self.assertEqual(silent.countdown_value(7.0, 3.0), 0)
        self.assertEqual(silent.countdown_value(20.0, 5.0), 0)
        self.assertEqual(silent.countdown_value(0.0, -2.0), 10)

    def test_the_badge_uses_arabic_digits(self):
        self.assertEqual(silent.arabic_number(10), "١٠")
        self.assertEqual(silent.arabic_number(0), "٠")

    def test_gift_cards_fit_the_word_and_card_limits(self):
        cards = silent.build_cards("gift-10s", "هدية في عشر ثوان", "بأقل من ١٥٠٠ جنيه",
                                   "سماعات لاسلكية", "جوميا مصر")
        self.assertEqual(len(cards), 5)
        self.assertEqual(cards[-2]["text"], silent.LANES["gift-10s"]["disclaimer"])
        self.assertEqual(cards[-1]["text"], "المصدر: جوميا مصر")
        for card in cards[:3]:
            self.assertLessEqual(len(silent.card_words(card["text"])), silent.MAX_WORDS)

    def test_a_gift_video_plans_the_countdown_window(self):
        cards = silent.build_cards("gift-10s", "هدية في عشر ثوان", "بأقل من ١٥٠٠ جنيه",
                                   "سماعات لاسلكية", "جوميا مصر")
        seconds = silent.plan_timeline(cards, "gift-10s")
        self.assertEqual(len(seconds), 5)
        self.assertGreaterEqual(sum(seconds[:3]), 10.0)
