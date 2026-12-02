import json
import tempfile
import unittest
from pathlib import Path

from newsflow import format_log as fl


class FormatLogTests(unittest.TestCase):
    def test_topic_classification(self):
        self.assertEqual(fl.classify_topic("سعر الدولار النهاردة 48 جنيه"), "price")
        self.assertEqual(fl.classify_topic("ليه الذهب بيعلى لما الدولار يرتفع؟"), "explainer")
        self.assertEqual(fl.classify_topic("البنك المركزي يعلن اجتماعا"), "news")

    def test_unregistered_video_is_baseline(self):
        meta = fl.meta_for("x.mp4", "سعر الذهب اليوم")
        self.assertEqual(meta["style"], "BASE")
        self.assertEqual(fl.tag_strings(meta), ["wr_style_BASE", "wr_topic_price"])

    def test_registered_style_carries_all_attributes(self):
        fl.register("a.mp4", "A", "price")
        meta = fl.meta_for("a.mp4")
        for key in ("voice", "pace", "target_wps", "target_shots", "background", "title_pattern"):
            self.assertIn(key, meta)
        self.assertEqual(fl.with_tags(["x"], meta), ["x", "wr_style_A", "wr_topic_price"])

    def test_measured_fields_are_logged(self):
        fl.register("m.mp4", "B", "explainer", pattern="P2", shots=11, wpm=120, wps=2.0, voice="ar-EG-ShakirNeural", slot=2, asset_set="S2")
        meta = fl.meta_for("m.mp4")
        for key in fl.MEASURED_FIELDS:
            self.assertIn(key, meta)
        self.assertEqual((meta["pattern"], meta["shots"], meta["wpm"]), ("P2", 11, 120))

    def test_record_writes_jsonl(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.jsonl"
            fl.record("vid1", "https://youtu.be/vid1", "t", fl.meta_for("none.mp4", "سعر الذهب"), "2026-12-03T17:09:00.000Z", path=p)
            row = json.loads(p.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual((row["video_id"], row["style"], row["topic"]), ("vid1", "BASE", "price"))


if __name__ == "__main__":
    unittest.main()
