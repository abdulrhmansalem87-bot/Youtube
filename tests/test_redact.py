import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

from newsflow import llm, scriptwriter


class RedactTests(unittest.TestCase):
    def test_known_key_formats_and_query_strings(self):
        for text in ("bad key AQ.Ab8RN6Jxyz0123456789_abc-DEF", "Bearer gsk_ABCDEFGHIJKLMNOP", "csk-abcdefgh12345678",
                     "AIzaSyABCDEFGHIJKLMNOP", "https://x.example/v1?key=SECRETVALUE12&alt=json", "?api_key=abc123def456",
                     "access_token=zzzzzzzz"):
            out = llm.redact(text)
            self.assertIn("[REDACTED]", out, text)
            for leaked in ("Ab8RN6J", "ABCDEFGH", "abcdefgh1", "SECRETVALUE12", "abc123def456", "zzzzzzzz"):
                self.assertNotIn(leaked, out, text)

    def test_exact_secret_value_is_masked_even_in_unknown_format(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "weird-format-secret-12345"}):
            self.assertEqual(llm.redact("error for weird-format-secret-12345 done"), "error for [REDACTED] done")

    def test_plain_text_is_untouched(self):
        self.assertEqual(llm.redact("HTTP 413: rate_limit_exceeded; Limit 8000, Requested 9100"),
                         "HTTP 413: rate_limit_exceeded; Limit 8000, Requested 9100")

    def test_chain_log_and_scriptwriter_log_do_not_leak(self):
        secret = "AQ.Ab8RN6Jxyz0123456789_abc-DEF"
        err = f"Gemini HTTP 400: API key not valid {secret}"
        out = io.StringIO()
        cand = [{"name": "gemini:x", "url": "u", "key": "k", "model": "m", "groq": False}]
        with mock.patch("newsflow.llm.candidates", return_value=cand), redirect_stdout(out):
            with self.assertRaises(RuntimeError) as ctx:
                llm.chat({"messages": []}, "Scriptwriter", post=lambda *a, **k: (_ for _ in ()).throw(RuntimeError(err)))
        self.assertNotIn(secret, out.getvalue())
        self.assertNotIn(secret, str(ctx.exception))
        out = io.StringIO()
        story = {"id": "s1", "title": "الدولار", "summary": "ملخص"}
        with mock.patch("newsflow.llm.available", return_value=True), \
             mock.patch("newsflow.llm.chat", side_effect=RuntimeError(err)), redirect_stdout(out):
            self.assertIsNone(scriptwriter._generate_plan_once([story]))
        self.assertNotIn(secret, out.getvalue())
        self.assertIn("HTTP 400", out.getvalue())


if __name__ == "__main__":
    unittest.main()
