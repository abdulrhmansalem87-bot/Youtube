import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from newsflow import audio_bed as ab


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class ApplyToTests(unittest.TestCase):
    def test_in_place_keeps_length_and_adds_click_at_first_number(self):
        with tempfile.TemporaryDirectory() as d:
            voice = Path(d) / "short-1.mp3"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=300:d=4", "-af", "volume=0.5", str(voice)],
                           check=True, capture_output=True)
            timing = Path(d) / "short-1.timing.json"
            timing.write_text(json.dumps({"words": [{"t": "سعر", "s": 0.1, "e": 0.4}, {"t": "48", "s": 1.5, "e": 1.9}]}),
                              encoding="utf-8")
            before = ab.measure_mean_db(voice)
            info = ab.apply_to(voice, timing)
            self.assertEqual(info["clicks"], [1.45])
            self.assertAlmostEqual(ab.measure_mean_db(voice), before, delta=1.0)
            self.assertFalse(list(Path(d).glob("*.bedwork")))
            self.assertFalse((Path(d) / "short-1.bed.mp3").exists())

    def test_no_timing_file_means_no_click(self):
        with tempfile.TemporaryDirectory() as d:
            voice = Path(d) / "v.mp3"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=300:d=3", "-af", "volume=0.5", str(voice)],
                           check=True, capture_output=True)
            self.assertEqual(ab.apply_to(voice, Path(d) / "missing.json")["clicks"], [])


if __name__ == "__main__":
    unittest.main()
