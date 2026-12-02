import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from newsflow import audio_bed as ab

HAVE_FFMPEG = bool(shutil.which("ffmpeg"))


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class AudioBedTests(unittest.TestCase):
    def _voice(self, d):
        path = Path(d) / "voice.mp3"
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=f=300:d=4", "-af", "volume=0.5", str(path)], check=True, capture_output=True)
        return path

    def test_bed_sits_about_20_db_below_voice(self):
        with tempfile.TemporaryDirectory() as d:
            voice = self._voice(d)
            info = ab.mix(voice, Path(d) / "mix.mp3", click_times=[1.0, 2.5])
            bed_alone = Path(d) / "bed.mp3"
            gained = ab.measure_mean_db(bed_alone)
            self.assertLess(gained, 0)
            self.assertAlmostEqual(info["bed_db_below_voice"], -20.0)
            self.assertTrue((Path(d) / "mix.mp3").stat().st_size > 1000)
            # the mix stays within 1.5 dB of the voice: the bed adds almost nothing audible on top
            self.assertLess(abs(ab.measure_mean_db(Path(d) / "mix.mp3") - info["voice_mean_db"]), 1.5)

    def test_clicks_capped_at_two(self):
        with tempfile.TemporaryDirectory() as d:
            info = ab.mix(self._voice(d), Path(d) / "m.mp3", click_times=[0.5, 1, 2, 3])
            self.assertEqual(len(info["clicks"]), 2)

    def test_level_outside_range_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                ab.mix(self._voice(d), Path(d) / "m.mp3", bed_db=-10)


if __name__ == "__main__":
    unittest.main()
