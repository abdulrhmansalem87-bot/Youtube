import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from newsflow import number_card

STORY = {"source": "Reuters", "plan": {"headline_ar": "سعر الدولار اليوم في البنك الأهلي 48.20 جنيه", "key_number_ar": "48.20 جنيه"}}


def _probe(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                capture_output=True, text=True, check=True).stdout.strip())


def _mean_red(path, t, d):
    frame = Path(d) / f"f{t}.png"
    subprocess.run(["ffmpeg", "-y", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=8:8", str(frame)],
                   check=True, capture_output=True)
    return frame.read_bytes()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class Frame0Tests(unittest.TestCase):
    def test_card_covers_first_two_seconds_and_keeps_length_and_audio(self):
        with tempfile.TemporaryDirectory() as d:
            video = Path(d) / "short.mp4"
            subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=1080x1920:d=4:r=25", "-f", "lavfi",
                            "-i", "sine=f=300:d=4", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                            str(video)], check=True, capture_output=True)
            before = _probe(video)
            self.assertTrue(number_card.apply_frame0(video, STORY))
            self.assertAlmostEqual(_probe(video), before, delta=0.15)
            self.assertNotEqual(_mean_red(video, 0.5, d), _mean_red(video, 3.0, d))
            probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name",
                                    "-of", "csv=p=0", str(video)], capture_output=True, text=True).stdout.strip()
            self.assertEqual(probe, "aac")

    def test_no_number_leaves_video_untouched(self):
        with tempfile.TemporaryDirectory() as d:
            video = Path(d) / "short.mp4"
            video.write_bytes(b"x")
            self.assertFalse(number_card.apply_frame0(video, {"plan": {"headline_ar": "الدولار", "key_number_ar": ""}}))
            self.assertEqual(video.read_bytes(), b"x")


if __name__ == "__main__":
    unittest.main()
