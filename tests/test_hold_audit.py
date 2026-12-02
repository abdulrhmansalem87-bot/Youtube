import os
import unittest
from unittest import mock

from newsflow import pipeline


class Req:
    def __init__(self, data=None, fn=None):
        self.data, self.fn = data, fn

    def execute(self):
        if self.fn:
            self.fn()
        return self.data


class FakeYoutube:
    """videos: id -> {"privacyStatus", "publishAt"}. update() resets publishAt like the real API does when it is omitted."""
    def __init__(self, videos, keep_publish_at=False):
        self.videos_state = videos
        self.keep = keep_publish_at
        self.updates = []

    def channels(self):
        return mock.Mock(list=lambda **k: Req({"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UP"}}}]}))

    def playlistItems(self):
        ids = list(self.videos_state)
        return mock.Mock(list=lambda **k: Req({"items": [{"contentDetails": {"videoId": i}} for i in ids]}))

    def videos(self):
        yt = self

        class V:
            def list(self, part, id):
                wanted = id.split(",")
                items = [{"id": i, "status": dict(yt.videos_state[i])} for i in wanted if i in yt.videos_state]
                return Req({"items": items})

            def update(self, part, body):
                def apply():
                    yt.updates.append(body)
                    state = yt.videos_state[body["id"]]
                    state["privacyStatus"] = body["status"]["privacyStatus"]
                    if not yt.keep and "publishAt" not in body["status"]:
                        state.pop("publishAt", None)
                return Req({}, apply)
        return V()


class HoldTests(unittest.TestCase):
    def test_hold_private_clears_the_schedule_and_confirms(self):
        yt = FakeYoutube({"a": {"privacyStatus": "private", "publishAt": "2026-12-02T17:34:00Z"}})
        self.assertTrue(pipeline.hold_private(yt, "a"))
        self.assertNotIn("publishAt", yt.updates[0]["status"])

    def test_hold_private_reports_false_if_the_schedule_survives(self):
        yt = FakeYoutube({"a": {"privacyStatus": "private", "publishAt": "2026-12-02T17:34:00Z"}}, keep_publish_at=True)
        self.assertFalse(pipeline.hold_private(yt, "a"))

    def test_audit_forces_held_public_and_scheduled_items_only(self):
        yt = FakeYoutube({
            "pub_held": {"privacyStatus": "public"},
            "sched_held": {"privacyStatus": "private", "publishAt": "2026-12-03T10:00:00Z"},
            "ok_held": {"privacyStatus": "private"},
            "pub_free": {"privacyStatus": "public"},
            "sched_free": {"privacyStatus": "private", "publishAt": "2026-12-03T10:00:00Z"},
        })
        findings = pipeline.hold_audit(yt, held={"pub_held", "sched_held", "ok_held"})
        self.assertEqual(yt.videos_state["pub_held"]["privacyStatus"], "private")
        self.assertNotIn("publishAt", yt.videos_state["sched_held"])
        self.assertEqual(yt.videos_state["pub_free"]["privacyStatus"], "public")  # not on the list: untouched
        self.assertIn("publishAt", yt.videos_state["sched_free"])  # listed in the audit, not changed
        self.assertEqual({u["id"] for u in yt.updates}, {"pub_held", "sched_held"})
        self.assertTrue(any(f["id"] == "sched_free" for f in findings))

    def test_audit_never_raises(self):
        self.assertEqual(pipeline.hold_audit(object(), held={"x"}), [])

    def test_held_ids_reads_the_env(self):
        with mock.patch.dict(os.environ, {"NEWSFLOW_HELD_IDS": "a, b,,c"}):
            self.assertEqual(pipeline.held_ids(), {"a", "b", "c"})

    def test_run_is_a_noop_when_upload_is_disabled(self):
        with mock.patch.dict(os.environ, {"YOUTUBE_UPLOAD_ENABLED": "false"}):
            self.assertEqual(pipeline.run_hold_audit(), [])


if __name__ == "__main__":
    unittest.main()
