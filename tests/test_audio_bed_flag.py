import os
import unittest
from unittest import mock

from newsflow import pipeline


class BedFlagTests(unittest.TestCase):
    def test_default_off_does_nothing_even_for_missing_file(self):
        os.environ.pop("NEWSFLOW_AUDIO_BED", None)
        pipeline.apply_short_audio_bed("/nonexistent/short-1.mp3")

    def test_on_never_raises_when_mix_fails(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_AUDIO_BED": "1"}):
            pipeline.apply_short_audio_bed("/nonexistent/short-1.mp3")


if __name__ == "__main__":
    unittest.main()
