import os
import unittest
from unittest import mock

from newsflow import broll


def card(title, captions=()):
    return {"title": title, "body": "", "captions": list(captions)}


class TopicFootageTests(unittest.TestCase):
    def test_default_off_is_unchanged(self):
        os.environ.pop("NEWSFLOW_BROLL_TOPIC", None)
        self.assertEqual(broll._english_query(card("قرار روزبانك يُؤجل إلى 2027", ["حقل نفطي"])), "finance economy business office")

    def test_flag_reads_captions_and_picks_oil_over_currency(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}):
            q = broll._english_query(card("قرار روزبانك يُؤجل إلى 2027", ["قالت الحكومة البريطانية", "حقل روزبانك النفطي"]))
            self.assertEqual(q, "oil rig offshore platform sea")
            self.assertEqual(broll._english_query(card("خبر عام بلا موضوع واضح")), broll.TOPIC_NEUTRAL_QUERY)
            self.assertEqual(broll._english_query(card("سعر الذهب اليوم")), "gold bars bullion jewelry")

    def test_money_clips_are_dropped_for_a_topic_query(self):
        def fake(url, key):
            vids = []
            for i, slug in enumerate(("euro-banknotes-counting", "calculator-and-money", "oil-rig-at-sea", "offshore-platform")):
                vids.append({"id": i, "duration": 30, "url": f"https://www.pexels.com/video/{slug}-{i}/",
                             "video_files": [{"width": 1080, "height": 1920, "link": f"https://v/{i}.mp4"}], "user": {"name": "x"}})
            return {"videos": vids}
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}), mock.patch.object(broll, "_request_json", fake):
            pages = [c["page"] for c in broll._search_videos("oil rig offshore platform sea", "k", True)]
        self.assertEqual(len(pages), 2)
        self.assertTrue(all("oil" in p or "offshore" in p for p in pages))
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_TOPIC": "1"}), mock.patch.object(broll, "_request_json", fake):
            self.assertEqual(len(broll._search_videos("dollar banknotes cash money", "k", True)), 4)


if __name__ == "__main__":
    unittest.main()
