import unittest

from newsflow import format_log


class PaceDefaultsTests(unittest.TestCase):
    def test_per_style_targets_match_what_the_voice_can_reach(self):
        self.assertEqual({k: v["target_wps"] for k, v in format_log.STYLES.items()}, {"A": 2.1, "B": 1.9, "C": 1.7})


if __name__ == "__main__":
    unittest.main()
