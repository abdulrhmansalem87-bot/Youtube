import tempfile
import unittest
from pathlib import Path

from newsflow import pipeline, scriptwriter, title_patterns


class BrandSpellingTests(unittest.TestCase):
    def test_one_spelling_in_plan_fields_voice_text_and_title(self):
        self.assertEqual(scriptwriter.fix_arabic_text("أعلنت غوغل وقوقل عن مركز بيانات"), "أعلنت جوجل وجوجل عن مركز بيانات")
        self.assertEqual(pipeline.prepare_tts_text("غوغل تستثمر 5 مليار دولار"), "جوجل تستثمر 5 مليار دولار")
        plan = {"headline_ar": scriptwriter.fix_arabic_text("غوغل تستثمر في جورجيا"), "key_number_ar": "5 مليار دولار"}
        title = title_patterns.from_plan(plan, "C", 1)
        self.assertIn("جوجل", title)
        self.assertNotIn("غوغل", title)


if __name__ == "__main__":
    unittest.main()
