import os
import unittest
from unittest import mock

from newsflow import fact_check, llm


class CooldownTests(unittest.TestCase):
    def setUp(self):
        llm.reset_cooldown()
        self.env = mock.patch.dict(os.environ, {"GROQ_API_KEY": "gsk_testtesttest", "CEREBRAS_API_KEY": "csk-testtesttest",
                                                "NEWSFLOW_GROQ_FALLBACK_MODELS": "", "NEWSFLOW_LLM_COOLDOWN": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        llm.reset_cooldown()

    def test_429_provider_is_skipped_for_the_rest_of_the_run(self):
        calls = []

        def post(url, payload, key, label):
            calls.append(label)
            if "groq" in label:
                raise RuntimeError("svc HTTP 429: rate_limit_exceeded")
            return {"choices": [{"message": {"content": "{}"}}]}
        for _ in range(3):
            response, name = llm.chat({"messages": []}, "svc", post=post)
            self.assertTrue(name.startswith("cerebras"))
        self.assertEqual(sum("groq" in c for c in calls), 1)

    def test_switch_off_keeps_trying(self):
        calls = []

        def post(url, payload, key, label):
            calls.append(label)
            if "groq" in label:
                raise RuntimeError("svc HTTP 429")
            return {"choices": [{"message": {"content": "{}"}}]}
        with mock.patch.dict(os.environ, {"NEWSFLOW_LLM_COOLDOWN": "0"}):
            for _ in range(2):
                llm.chat({"messages": []}, "svc", post=post)
        self.assertEqual(sum("groq" in c for c in calls), 2)

    def test_other_errors_do_not_cool_down(self):
        def post(url, payload, key, label):
            if "groq" in label:
                raise RuntimeError("svc HTTP 500")
            return {"choices": [{"message": {"content": "{}"}}]}
        llm.chat({"messages": []}, "svc", post=post)
        self.assertEqual(llm.COOLDOWN, set())

    def test_post_json_waits_once_at_most_20s(self):
        import io
        from urllib.error import HTTPError
        sleeps, n = [], [0]

        def fake_urlopen(req, timeout=0):
            n[0] += 1
            raise HTTPError("u", 429, "x", {"Retry-After": "90"}, io.BytesIO(b"{}"))
        with mock.patch.object(fact_check, "urlopen", fake_urlopen), mock.patch.object(fact_check.time, "sleep", sleeps.append):
            with self.assertRaises(RuntimeError):
                fact_check._post_json("https://x", {}, "k", "svc")
        self.assertEqual(n[0], 2)  # waits once (capped at 20 s), then raises so the chain cools the model down
        self.assertEqual(sleeps, [20])


class ModelListTests(unittest.TestCase):
    def test_gemini_and_openrouter_accept_a_comma_list(self):
        env = {"GROQ_API_KEY": "", "GEMINI_API_KEY": "AIzatesttesttest", "OPENROUTER_API_KEY": "sk-or-v1-testtest",
               "NEWSFLOW_GEMINI_MODEL": "gemini-a, gemini-b,gemini-a", "NEWSFLOW_OPENROUTER_MODEL": "m1:free,m2:free"}
        with mock.patch.dict(os.environ, env):
            names = [c["name"] for c in llm.candidates()]
        self.assertEqual(names, ["gemini:gemini-a", "gemini:gemini-b", "openrouter:m1:free", "openrouter:m2:free"])

    def test_single_model_still_works(self):
        env = {"GROQ_API_KEY": "", "GEMINI_API_KEY": "AIzatesttesttest", "NEWSFLOW_GEMINI_MODEL": "gemini-a"}
        with mock.patch.dict(os.environ, env):
            names = [c["name"] for c in llm.candidates()]
        self.assertEqual(names[0], "gemini:gemini-a")


if __name__ == "__main__":
    unittest.main()
