import datetime as dt
import os
from unittest import mock

from newsflow.pipeline import scheduled_publish_at


def test_off_by_default():
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("NEWSFLOW_PUBLISH_DELAY_HOURS", None)
        assert scheduled_publish_at() == ""


def test_24h_ahead_utc():
    now = dt.datetime(2026, 12, 1, 17, 26, 40, tzinfo=dt.timezone.utc)
    with mock.patch.dict(os.environ, {"NEWSFLOW_PUBLISH_DELAY_HOURS": "24"}):
        assert scheduled_publish_at(now) == "2026-12-02T17:26:00.000Z"


def test_bad_value_is_off():
    with mock.patch.dict(os.environ, {"NEWSFLOW_PUBLISH_DELAY_HOURS": "abc"}):
        assert scheduled_publish_at() == ""


def test_candidate_pool_default_and_cap():
    from newsflow.pipeline import candidate_pool_size
    with mock.patch.dict(os.environ, {"NEWSFLOW_CANDIDATE_POOL": "24"}):
        assert candidate_pool_size() == 24
    with mock.patch.dict(os.environ, {"NEWSFLOW_CANDIDATE_POOL": "999"}):
        assert candidate_pool_size() == 40
    with mock.patch.dict(os.environ, {"NEWSFLOW_CANDIDATE_POOL": "x"}):
        assert candidate_pool_size() == 0
