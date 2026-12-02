import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from newsflow import scriptwriter


class PlanDiagnosticsTests(unittest.TestCase):
    def test_max_tokens_single_story_smaller_and_env_wins(self):
        os.environ.pop("NEWSFLOW_SCRIPTWRITER_MAX_TOKENS", None)
        self.assertEqual(scriptwriter._plan_max_tokens(1), 4000)
        self.assertEqual(scriptwriter._plan_max_tokens(3), 6000)
        with mock.patch.dict(os.environ, {"NEWSFLOW_SCRIPTWRITER_MAX_TOKENS": "2500"}):
            self.assertEqual(scriptwriter._plan_max_tokens(1), 2500)

    def test_failure_log_names_the_provider_error(self):
        story = {"id": "s1", "title": "الدولار", "summary": "ملخص"}
        error = "Groq Chat [groq:openai/gpt-oss-120b] HTTP 413: rate_limit_exceeded; Limit 8000, Requested 9100 gsk_ABCDEFGHIJKLMNOP"
        out = io.StringIO()
        with mock.patch("newsflow.llm.available", return_value=True), \
             mock.patch("newsflow.llm.chat", side_effect=RuntimeError(error)), redirect_stdout(out):
            self.assertIsNone(scriptwriter._generate_plan_once([story]))
        text = out.getvalue()
        self.assertIn("HTTP 413", text)
        self.assertIn("Requested 9100", text)
        self.assertNotIn("gsk_ABCDEFGHIJKLMNOP", text)


if __name__ == "__main__":
    unittest.main()
