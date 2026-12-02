import unittest

from newsflow import scriptwriter as sw
from newsflow import voice_prep


class GenderTests(unittest.TestCase):
    def test_feminine_title_gets_feminine_verb(self):
        self.assertEqual(sw.fix_arabic_text("وزيرة المالية البريطانية ريتشل ريفز أشار إلى تأجيل القرار"),
                         "وزيرة المالية البريطانية ريتشل ريفز أشارت إلى تأجيل القرار")
        self.assertEqual(sw.fix_arabic_text("وزيرة الطاقة قال إن الحقل مهم"), "وزيرة الطاقة قالت إن الحقل مهم")

    def test_masculine_title_gets_masculine_verb(self):
        self.assertEqual(sw.fix_arabic_text("وزير المالية أشارت إلى ذلك"), "وزير المالية أشار إلى ذلك")

    def test_already_correct_and_unrelated_text_untouched(self):
        for text in ("وزيرة المالية أشارت إلى ذلك", "وزير المالية قال إن الدولار ارتفع", "قال المحلل إن الذهب ثابت"):
            self.assertEqual(sw.fix_arabic_text(text), text)


class PronunciationTests(unittest.TestCase):
    def test_rosebank_is_respelled_for_the_voice_only(self):
        spoken = voice_prep.prepare("تأجل قرار حقل روزبانك إلى 2027.")
        self.assertIn("روز بانك", " ".join(spoken))
        self.assertNotIn("روزبانك", " ".join(spoken))


if __name__ == "__main__":
    unittest.main()
