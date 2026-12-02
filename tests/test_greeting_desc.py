import os
import unittest
from unittest import mock

from newsflow import pipeline


def story(headline, number, i="a"):
    return {"id": i, "title": headline, "source": "رويترز", "link": "https://x.example/" + i,
            "plan": {"headline_ar": headline, "key_number_ar": number, "narration_ar": "نص الخبر هنا بالتفصيل الكافي.",
                     "why_it_matters_ar": "x", "short_hook_ar": "x", "short_body_ar": "x"}}


class DescriptionNumberTests(unittest.TestCase):
    def test_year_and_repeated_numbers_are_dropped(self):
        self.assertEqual(pipeline.description_number_suffix({"headline_ar": "قرار روزبانك يُؤجل إلى 2027", "key_number_ar": "2027"}), "")
        self.assertEqual(pipeline.description_number_suffix({"headline_ar": "الدولار 53.99 جنيه", "key_number_ar": "53.99 جنيه"}), "")
        self.assertEqual(pipeline.description_number_suffix({"headline_ar": "سعر الذهب اليوم", "key_number_ar": "4350 جنيه"}), " (4350 جنيه)")
        self.assertEqual(pipeline.description_number_suffix({"headline_ar": "x", "key_number_ar": ""}), "")


class GreetingTests(unittest.TestCase):
    def script(self, env, stories):
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(pipeline, "IS_TECH", False):
            return pipeline.make_planned_script(stories)

    def test_default_keeps_greeting_and_paragraph_count(self):
        s = [story("الدولار 53.99 جنيه", "53.99 جنيه")]
        os.environ.pop("NEWSFLOW_NO_GREETING", None)
        out = self.script({}, s)
        self.assertIn("أهلاً بكم", out)
        self.assertEqual(len(out.split("\n\n")), len(s) + 3)

    def test_flag_removes_greeting_keeps_paragraph_count(self):
        for n in (1, 2):
            s = [story("الدولار 53.99 جنيه", "53.99 جنيه", str(i)) for i in range(n)]
            out = self.script({"NEWSFLOW_NO_GREETING": "1"}, s)
            self.assertNotIn("أهلاً", out)
            self.assertNotIn("يهمك", out)
            self.assertNotIn("تهمك", out)
            self.assertEqual(out.split("\n\n")[1], "")
            self.assertEqual(len(out.split("\n\n")), len(s) + 3)


if __name__ == "__main__":
    unittest.main()
