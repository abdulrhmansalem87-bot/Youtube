import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from newsflow import pipeline


class PaceMathTests(unittest.TestCase):
    def test_slow_audio_gets_faster_rate(self):
        self.assertEqual(pipeline.pace_adjusted_rate("+8%", 2.0, 2.3), "+24%")

    def test_fast_audio_gets_slower_rate(self):
        self.assertEqual(pipeline.pace_adjusted_rate("-6%", 2.2, 1.8), "-23%")

    def test_clamped(self):
        self.assertEqual(pipeline.pace_adjusted_rate("+30%", 1.0, 2.3), "+35%")

    def test_target_off_by_default_and_from_style(self):
        os.environ.pop("NEWSFLOW_PACE_LOCK", None)
        self.assertIsNone(pipeline.pace_target_wps())
        with mock.patch.dict(os.environ, {"NEWSFLOW_PACE_LOCK": "1", "NEWSFLOW_FORMAT_STYLE": "B"}):
            os.environ.pop("NEWSFLOW_PACE_TARGET_WPS", None)
            self.assertEqual(pipeline.pace_target_wps(), 2.0)


class PaceLoopTests(unittest.TestCase):
    def run_loop(self, wps_by_rate, env):
        rates = []

        async def fake(text, path, rate_override=None):
            rates.append(rate_override)
            wps = wps_by_rate[rate_override]
            words = [{"t": "w", "s": 0, "e": 0.1}] * 100
            pipeline._timing_path(path).write_text(json.dumps({"total": 100 / wps, "words": words}), encoding="utf-8")

        with tempfile.TemporaryDirectory() as d, mock.patch.object(pipeline, "_make_audio_edge", fake), \
                mock.patch.dict(os.environ, env, clear=False):
            asyncio.run(pipeline.make_audio_edge("x", Path(d) / "a.mp3"))
        return rates

    def test_off_runs_once(self):
        os.environ.pop("NEWSFLOW_PACE_LOCK", None)
        self.assertEqual(self.run_loop({"+8%": 2.0}, {"NEWSFLOW_TTS_RATE": "+8%"}), ["+8%"])

    def test_lock_corrects_until_within_four_percent(self):
        env = {"NEWSFLOW_PACE_LOCK": "1", "NEWSFLOW_PACE_TARGET_WPS": "2.3", "NEWSFLOW_TTS_RATE": "+8%"}
        rates = self.run_loop({"+8%": 2.0, "+24%": 2.29}, env)
        self.assertEqual(rates, ["+8%", "+24%"])

    def test_lock_stops_when_already_close(self):
        env = {"NEWSFLOW_PACE_LOCK": "1", "NEWSFLOW_PACE_TARGET_WPS": "2.3", "NEWSFLOW_TTS_RATE": "+8%"}
        self.assertEqual(self.run_loop({"+8%": 2.25}, env), ["+8%"])


if __name__ == "__main__":
    unittest.main()
