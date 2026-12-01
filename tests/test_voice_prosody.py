"""Unit tests for the free-voice prosody planner (no network: planning is pure text logic)."""
from __future__ import annotations

import unittest

from newsflow import voice_prosody as vp


class PlanTests(unittest.TestCase):
    def test_long_sentence_is_split_into_breath_groups(self):
        text = ("سعر الدولار النهاردة في البنوك المصرية وصل 48 جنيه و 20 قرش، "
                "وده أعلى مستوى له من شهرين.")
        plan = vp.plan_utterances(text)
        self.assertGreater(len(plan), 1)
        self.assertLessEqual(max(len(u["text"].split()) for u in plan), vp.MAX_CLAUSE_WORDS + 4)

    def test_conjunction_is_not_left_stranded_at_the_end(self):
        text = ("البنك المركزي قال إن الاحتياطي الأجنبي ارتفع 2.1 في المئة، "
                "يعني حوالي 900 مليون دولار في شهر واحد تقريبا.")
        for utterance in vp.plan_utterances(text):
            self.assertFalse(utterance["text"].rstrip("،").endswith(" و"), utterance["text"])

    def test_question_gets_a_question_style(self):
        # A one-line Short is the hook even when it is a question.
        self.assertEqual(vp.plan_utterances("الأسعار هتنزل الفترة الجاية؟")[0]["role"], "hook")
        plan = vp.plan_utterances("الدولار ارتفع النهاردة. الأسعار هتنزل الفترة الجاية؟")
        self.assertEqual(plan[-1]["role"], "question")

    def test_pauses_are_not_uniform(self):
        plan = vp.plan_utterances("الدولار ارتفع. طيب ده معناه إيه؟ كل 100 دولار بقوا 300 جنيه زيادة.")
        pauses = {round(u["pause_after"], 2) for u in plan}
        self.assertGreater(len(pauses), 1, "a single fixed pause is the robotic metronome we are removing")

    def test_every_utterance_has_a_valid_style(self):
        plan = vp.plan_utterances("النفط برنت تداول عند 82 دولار للبرميل بعد قرار أوبك بلس.")
        for utterance in plan:
            self.assertIn(utterance["role"], vp.ROLE_STYLE)
            self.assertRegex(utterance["rate"], r"^[+-]\d+%$")
            self.assertRegex(utterance["pitch"], r"^[+-]\d+Hz$")
            self.assertTrue(utterance["text"].strip())

    def test_empty_text_returns_empty_plan(self):
        self.assertEqual(vp.plan_utterances("   "), [])
        self.assertEqual(vp.plan_summary([]), {"utterances": 0})

    def test_summary_reports_variation(self):
        plan = vp.plan_utterances("سؤال مهم؟ نعم، والرقم 48 جنيه في السوق السوداء النهاردة.")
        summary = vp.plan_summary(plan)
        self.assertEqual(summary["utterances"], len(plan))
        self.assertGreater(summary["pause_max"], summary["pause_min"])


if __name__ == "__main__":
    unittest.main()
