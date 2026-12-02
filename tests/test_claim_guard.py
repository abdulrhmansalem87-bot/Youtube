import unittest

from newsflow import scriptwriter as sw

SRC = {"id": "u1", "title": "UK oil firm Equinor sees Rosebank decision delayed to 2027",
       "summary": "The UK government said a decision on the Rosebank oil field will be delayed until 2027. Equinor owns 80 percent.",
       "rss_summary": "", "source": "Reuters"}


def plan(narration):
    return {"headline_ar": "قرار روزبانك يُؤجل إلى 2027", "narration_ar": narration,
            "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
            "short_hook_ar": "2027 هو موعد قرار حقل روزبانك النفطي.",
            "short_body_ar": "قالت الحكومة البريطانية إن القرار سيتأخر حتى 2027 وإن إيكوينور تملك 80 في المئة.",
            "key_number_ar": "2027", "hashtags": ["النفط"]}


class ClaimGuardTests(unittest.TestCase):
    def test_invented_demand_is_rejected(self):
        bad = plan("قالت الحكومة البريطانية إن القرار سيتأخر حتى 2027. ويطالب نواب بتمديد المراجعة البيئية. وتملك إيكوينور 80 في المئة.")
        self.assertIsNone(sw.validate_story_plan(bad, SRC))
        self.assertIn("claim_not_in_source" if False else "demand", sw.unsupported_claim_terms(bad["narration_ar"], SRC["title"] + SRC["summary"]))

    def test_source_backed_text_passes(self):
        ok = plan("قالت الحكومة البريطانية إن القرار بشأن حقل روزبانك سيتأخر حتى 2027. وتملك إيكوينور 80 في المئة من الحقل.")
        self.assertIsNotNone(sw.validate_story_plan(ok, SRC))

    def test_term_allowed_when_source_has_it(self):
        src = dict(SRC, summary=SRC["summary"] + " MPs demand a longer review.")
        text = "ويطالب نواب بتمديد المراجعة."
        self.assertEqual(sw.unsupported_claim_terms(text, src["title"] + src["summary"]), [])

    def test_prompt_has_the_source_only_rule(self):
        self.assertIn("12)", sw.SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()
