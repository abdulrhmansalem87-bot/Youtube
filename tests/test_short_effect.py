import os
import unittest
from unittest import mock

from newsflow import pipeline, scriptwriter
from newsflow import selector_gate as g


class EffectRuleTests(unittest.TestCase):
    def test_global_english_story_is_blocked(self):
        s = {"title": "Fed holds rates steady", "summary": "The Federal Reserve kept its benchmark rate unchanged on Wednesday.", "rss_summary": ""}
        self.assertFalse(g.named_effect(s))
        self.assertFalse(pipeline.short_has_effect(s))

    def test_english_story_that_names_egypt_and_an_effect_passes(self):
        s = {"title": "Oil jumps", "summary": "Higher oil prices will raise fuel import costs for Egypt, officials said.", "rss_summary": ""}
        self.assertTrue(pipeline.short_has_effect(s))

    def test_arabic_global_story_with_no_egypt_term_is_blocked(self):
        s = {"title": "انكماش الاقتصاد البرازيلي 0.4 في المئة", "summary": "الاقتصاد انكمش في الربع الثالث", "rss_summary": ""}
        self.assertFalse(pipeline.short_has_effect(s))

    def test_substring_does_not_count(self):
        s = {"title": "سعر الترجمان يرتفع", "summary": "أسعار", "rss_summary": ""}  # "عمان" must not match inside another word
        self.assertFalse(g.named_effect(dict(s, title="ترجمان عمانوئيل سعر")))

    def test_price_story_from_cbe_passes(self):
        s = {"title": "سعر الدولار اليوم في البنك المركزي 53.99 جنيه", "summary": "سعر الشراء 53.85 جنيه", "rss_summary": ""}
        self.assertTrue(pipeline.short_has_effect(s))

    def test_rule_switch(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_REQUIRE_EFFECT": "0"}), mock.patch.object(pipeline, "IS_TECH", False):
            self.assertFalse(pipeline.short_requires_effect())
        with mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(pipeline, "IS_TECH", False):
            os.environ.pop("NEWSFLOW_REQUIRE_EFFECT", None)
            self.assertTrue(pipeline.short_requires_effect())


class BoilerplateTests(unittest.TestCase):
    def test_strip(self):
        self.assertEqual(pipeline.strip_boilerplate("خبر اقتصادي يهمك اليوم. 53.99 جنيه سعر البيع."), "53.99 جنيه سعر البيع.")
        self.assertEqual(pipeline.strip_boilerplate("3 أخبار اقتصادية تهمك اليوم: الدولار"), "3 الدولار")
        self.assertEqual(pipeline.strip_boilerplate("سعر الدولار اليوم 53.99 جنيه"), "سعر الدولار اليوم 53.99 جنيه")

    def test_planner_boilerplate_is_rejected(self):
        story = {"id": "b", "title": "الدولار في مصر 53.99 جنيه", "summary": "سعر الدولار 53.99 جنيه في مصر", "rss_summary": "", "source": "x"}
        plan = {"headline_ar": "الدولار في مصر 53.99 جنيه", "narration_ar": "سعر الدولار 53.99 جنيه في مصر اليوم بحسب المصدر.",
                "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
                "short_hook_ar": "خبر اقتصادي يهمك اليوم: الدولار 53.99 جنيه", "short_body_ar": "سعر الدولار 53.99 جنيه في مصر اليوم.",
                "key_number_ar": "53.99 جنيه"}
        self.assertIsNone(scriptwriter.validate_story_plan(plan, story))


if __name__ == "__main__":
    unittest.main()
