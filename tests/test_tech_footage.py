import os
import unittest
from unittest import mock

from newsflow import broll


class TechFootageTests(unittest.TestCase):
    def test_tech_topic_words_win(self):
        card = {"title": "غوغل تستثمر في مركز بيانات بجورجيا", "body": "", "captions": ["الذكاء الاصطناعي"]}
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}):
            self.assertEqual(broll._english_query(card), "dark server room data center")

    def test_maritime_and_money_clips_dropped_for_tech_query(self):
        slugs = ("container-ship-at-port", "oil-rig-offshore", "euro-banknotes", "server-room-rack", "data-center-corridor")

        def fake(url, key):
            return {"videos": [{"id": i, "duration": 30, "url": f"https://www.pexels.com/video/{s}-{i}/",
                                "video_files": [{"width": 1080, "height": 1920, "link": f"https://v/{i}.mp4"}], "user": {"name": "x"}}
                               for i, s in enumerate(slugs)]}
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}), mock.patch.object(broll, "_request_json", fake):
            pages = [c["page"] for c in broll._search_videos("dark server room data center", "k", True)]
        self.assertEqual(len(pages), 2)
        self.assertTrue(all("server" in p or "data-center" in p for p in pages))

    def test_oil_story_keeps_oil_clips(self):
        def fake(url, key):
            return {"videos": [{"id": 1, "duration": 30, "url": "https://www.pexels.com/video/oil-rig-offshore-1/",
                                "video_files": [{"width": 1080, "height": 1920, "link": "https://v/1.mp4"}], "user": {"name": "x"}}]}
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}), mock.patch.object(broll, "_request_json", fake):
            self.assertEqual(len(broll._search_videos("oil rig offshore platform sea", "k", True)), 1)


if __name__ == "__main__":
    unittest.main()
