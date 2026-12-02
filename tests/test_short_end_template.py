import os
import unittest
from unittest import mock

from newsflow import pipeline


def story():
    return {"id": "s", "title": "x", "source": "البنك المركزي المصري", "fact_check_status": "supported_live_data",
            "plan": {"headline_ar": "سعر الدولار اليوم في البنك المركزي 53.99 جنيه", "key_number_ar": "53.99 جنيه",
                     "short_hook_ar": "53.99 جنيه هو سعر بيع الدولار اليوم.",
                     "short_body_ar": "سعر الشراء 53.85 جنيه وسعر البيع 53.99 جنيه.",
                     "narration_ar": "x" * 20, "why_it_matters_ar": "x" * 20}}


class EndTemplateTests(unittest.TestCase):
    def cards(self, env):
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pipeline, "IS_TECH", False):
            return pipeline.planned_cards([story()], short=True)

    def test_flag_replaces_follow_cta_with_disclaimer_line(self):
        cards, spoken = self.cards({"NEWSFLOW_SHORT_END_TEMPLATE": "1", "NEWSFLOW_SHORT_CLOSING": "0"})
        self.assertEqual(len(cards), 2)
        self.assertEqual(spoken[-1], "معلومات وليست نصيحة استثمارية.")
        self.assertNotIn("تابع", " ".join(spoken))
        self.assertEqual(cards[1]["title"], pipeline.SHORT_END_DISCLAIMER_AR)
        self.assertTrue(cards[1]["body"].startswith("المصدر"))

    def test_old_closing_still_works_when_template_flag_is_off(self):
        os.environ.pop("NEWSFLOW_SHORT_END_TEMPLATE", None)
        cards, spoken = self.cards({"NEWSFLOW_SHORT_CLOSING": "1"})
        self.assertTrue(spoken[-1].startswith("تابع القناة"))

    def test_default_off_single_card(self):
        os.environ.pop("NEWSFLOW_SHORT_END_TEMPLATE", None)
        cards, spoken = self.cards({"NEWSFLOW_SHORT_CLOSING": "0"})
        self.assertEqual(len(cards), 1)


if __name__ == "__main__":
    unittest.main()
