import unittest
from unittest import mock

from newsflow import broll


class ForcedClipsTests(unittest.TestCase):
    def test_parse_orientation(self):
        raw = "P=0:11,12;1:13|L=0:21,22"
        self.assertEqual(broll.parse_forced_clips(raw, True), {0: ["11", "12"], 1: ["13"]})
        self.assertEqual(broll.parse_forced_clips(raw, False), {0: ["21", "22"]})
        self.assertEqual(broll.parse_forced_clips("", True), {})

    def test_forced_selection_fails_closed_on_other_provider(self):
        with self.assertRaises(RuntimeError):
            broll.forced_selection(["pixabay-5"], "k", True)

    def test_forced_selection_resolves_portrait_file(self):
        video = {"id": 7, "duration": 12, "url": "https://www.pexels.com/video/clouds-7/", "image": "t",
                 "video_files": [{"width": 720, "height": 1280, "link": "p"}, {"width": 1280, "height": 720, "link": "l"}]}
        with mock.patch.object(broll, "_request_json", return_value=video):
            out = broll.forced_selection(["7"], "k", True)
        self.assertEqual(out[0]["url"], "p")
        self.assertEqual(out[0]["id"], 7)

    def test_person_slug_words(self):
        self.assertTrue(broll.slug_has_person_word({"page": "https://www.pexels.com/video/man-walking-on-street-1/"}))
        self.assertFalse(broll.slug_has_person_word({"page": "https://www.pexels.com/video/clouds-over-mountain-2/"}))


if __name__ == "__main__":
    unittest.main()
