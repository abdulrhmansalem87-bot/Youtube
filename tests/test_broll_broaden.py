import os
import unittest
from unittest import mock

from newsflow import broll


def clips(n, start=0):
    return [{"id": str(start + i), "page": f"https://p/{start + i}"} for i in range(n)]


class BroadenTests(unittest.TestCase):
    def test_enough_clips_changes_nothing(self):
        out, count = broll.broaden_and_count("server room", clips(10), set(), 6, lambda q: self.fail("no search needed"))
        self.assertEqual((len(out), count), (10, 6))

    def test_broadens_query_before_giving_up(self):
        asked = []

        def search(q):
            asked.append(q)
            return clips(6, start=100 * len(asked))
        out, count = broll.broaden_and_count("dark server room data center", clips(4), set(), 12, search)
        self.assertEqual(asked[0], "dark server")
        self.assertEqual(count, 12)
        self.assertGreaterEqual(len(out), 12)

    def test_uses_what_exists_when_at_least_three(self):
        out, count = broll.broaden_and_count("a b c", clips(4), set(), 13, lambda q: [])
        self.assertEqual(count, 4)  # 13 shots rotate over 4 distinct clips

    def test_fewer_than_three_still_fails_closed(self):
        out, count = broll.broaden_and_count("a b c", clips(2), set(), 13, lambda q: [])
        self.assertEqual(count, 13)
        with self.assertRaises(RuntimeError):
            broll._select_distinct_candidates(out, count)

    def test_used_clips_do_not_count(self):
        out, count = broll.broaden_and_count("a b", clips(5), {"0", "1", "2"}, 9, lambda q: [])
        self.assertEqual(count, 9)  # only 2 unused clips: fewer than 3, so the old fail-closed count stays
        self.assertEqual(len(broll._distinct_free(out, {"0", "1", "2"})), 2)

    def test_switch_off_keeps_old_rule(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_BROLL_BROADEN": "0"}):
            self.assertEqual(broll.broaden_and_count("a b", clips(4), set(), 13, lambda q: self.fail("off"))[1], 13)

    def test_selection_with_reduced_count_gives_distinct_clips(self):
        out, count = broll.broaden_and_count("a b c", clips(5), set(), 13, lambda q: [])
        selected, _ = broll._select_distinct_candidates(out, count)
        self.assertEqual(len({c["id"] for c in selected}), 5)


if __name__ == "__main__":
    unittest.main()
