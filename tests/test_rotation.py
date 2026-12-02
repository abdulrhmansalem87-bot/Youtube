import os
import unittest
from unittest import mock

from newsflow import format_log as fl


class RotationTests(unittest.TestCase):
    def test_each_style_gets_each_set_and_each_position_over_3_days(self):
        for style in "ABC":
            self.assertEqual({fl.asset_set_for(style, d) for d in (1, 2, 3)}, {"S1", "S2", "S3"})
            self.assertEqual({fl.slot_for(style, d) for d in (1, 2, 3)}, {"1", "2", "3"})

    def test_each_day_uses_three_different_sets(self):
        for day in range(1, 8):
            self.assertEqual(len({fl.asset_set_for(s, day) for s in "ABC"}), 3)
            self.assertEqual(sorted(fl.upload_order(day)), ["A", "B", "C"])

    def test_exact_table_from_the_plan(self):
        table = {1: ("S1", "S2", "S3", ["A", "B", "C"]), 2: ("S2", "S3", "S1", ["B", "C", "A"]),
                 3: ("S3", "S1", "S2", ["C", "A", "B"])}
        for day in range(1, 8):
            a, b, c, order = table[(day - 1) % 3 + 1]
            self.assertEqual((fl.asset_set_for("A", day), fl.asset_set_for("B", day), fl.asset_set_for("C", day)), (a, b, c))
            self.assertEqual(fl.upload_order(day), order)

    def test_day_1_and_cycle(self):
        self.assertEqual(fl.upload_order(1), ["A", "B", "C"])
        self.assertEqual(fl.upload_order(2), ["B", "C", "A"])
        self.assertEqual(fl.upload_order(4), fl.upload_order(1))
        self.assertEqual(fl.asset_set_for("A", 1), "S1")

    def test_register_render_defaults_to_rotation_and_env_wins(self):
        for k in ("NEWSFLOW_SLOT", "NEWSFLOW_ASSET_SET"):
            os.environ.pop(k, None)
        meta = fl.register_render("r.mp4", "B", 2, ["كلمة " * 10], 8, 20.0)
        self.assertEqual((meta["slot"], meta["asset_set"]), (fl.slot_for("B", 2), fl.asset_set_for("B", 2)))
        with mock.patch.dict(os.environ, {"NEWSFLOW_ASSET_SET": "S3"}):
            self.assertEqual(fl.register_render("r2.mp4", "B", 2, ["كلمة"], 8, 20.0)["asset_set"], "S3")


if __name__ == "__main__":
    unittest.main()
