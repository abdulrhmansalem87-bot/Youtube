import os
import unittest
from unittest import mock

from newsflow import format_log


class RegisterRenderTests(unittest.TestCase):
    def test_measured_fields_from_real_duration(self):
        spoken = [" ".join(["كلمة"] * 50), " ".join(["رقم"] * 40)]  # 90 words
        with mock.patch.dict(os.environ, {"NEWSFLOW_ASSET_SET": "S2", "NEWSFLOW_SLOT": "B"}):
            meta = format_log.register_render("v.mp4", "b", "4", spoken, 11, 45.0)
        self.assertEqual(meta["style"], "B")
        self.assertEqual(meta["wps"], 2.0)
        self.assertEqual(meta["wpm"], 120)
        self.assertEqual(meta["shots"], 11)
        self.assertEqual(meta["pattern"], "P1")  # day 4-5 rotation: B -> P1
        self.assertEqual((meta["asset_set"], meta["slot"]), ("S2", "B"))
        self.assertEqual(format_log.meta_for("v.mp4")["wps"], 2.0)

    def test_unknown_style_or_zero_duration_returns_none(self):
        self.assertIsNone(format_log.register_render("x.mp4", "Z", 1, ["a"], 1, 40.0))
        self.assertIsNone(format_log.register_render("x.mp4", "A", 1, ["a"], 1, 0))
        self.assertEqual(format_log.meta_for("x.mp4")["style"], "BASE")


if __name__ == "__main__":
    unittest.main()
