import unittest
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from newsflow import publish_slots as ps

CAIRO = ZoneInfo("Africa/Cairo")
UP = datetime(2026, 12, 2, 13, 0, tzinfo=timezone.utc)  # 15:00 Cairo


def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class PublishSlotTests(unittest.TestCase):
    def test_at_least_24h_after_upload_and_in_windows(self):
        s = _dt(ps.plan_publish_at(UP))
        self.assertGreaterEqual(s - UP, timedelta(hours=24))
        local = s.astimezone(CAIRO)
        self.assertTrue(13 <= local.hour < 15 or 19 <= local.hour < 22, local)
        self.assertNotEqual(local.minute, 0)

    def test_fourteen_items_never_share_a_minute_and_all_after_24h(self):
        taken, out = [], []
        for i in range(14):
            nxt = ps.plan_publish_at(UP + timedelta(minutes=i), taken, f"v{i}")
            taken.append(nxt)
            out.append(_dt(nxt))
        self.assertEqual(len(set(out)), 14)
        for i, s in enumerate(out):
            self.assertGreaterEqual(s - (UP + timedelta(minutes=i)), timedelta(hours=24))

    def test_prefers_two_hours_apart(self):
        first = _dt(ps.plan_publish_at(UP))
        second = _dt(ps.plan_publish_at(UP, [first.strftime("%Y-%m-%dT%H:%M:00.000Z")]))
        self.assertGreaterEqual((second - first).total_seconds(), 7200)

    def test_exhausted_slots_still_unique(self):
        taken = []
        for i in range(120):
            taken.append(ps.plan_publish_at(UP, taken, f"id{i}"))
        self.assertEqual(len(set(taken)), len(taken))

    def test_fetch_failure_returns_empty(self):
        class Boom:
            def channels(self):
                raise RuntimeError("quota")
        self.assertEqual(ps.fetch_taken_publish_times(Boom()), [])


if __name__ == "__main__":
    unittest.main()
