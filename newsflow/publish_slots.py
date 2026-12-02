"""Spread scheduled publishing across the day: distinct, non-round Cairo minutes, 2-3 h apart where possible,
every item at least 24 h after its upload, never two in the same minute.

Pure planning (no network). `taken` is the set of already scheduled publishAt times (RFC3339 UTC strings or
datetimes) read from the channel; if that read fails the caller passes an empty set and the item id picks the
minute, so a collision is still very unlikely.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CAIRO = ZoneInfo("Africa/Cairo")
# Cairo local times inside the two windows (about 13:00-15:00 and 19:00-22:00), deliberately not on the hour.
DAY_SLOTS = ("13:07", "14:41", "19:09", "20:23", "21:17", "21:53")
MIN_AFTER_UPLOAD = timedelta(hours=24)
GAP_PASSES_MINUTES = (120, 60, 0)  # prefer 2 h+ apart, then 1 h+, then just a free minute


def _to_utc(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _candidates(start_utc: datetime, days: int = 14):
    start_local = start_utc.astimezone(CAIRO)
    for offset in range(days + 1):
        day = (start_local + timedelta(days=offset)).date()
        for slot in DAY_SLOTS:
            hour, minute = (int(x) for x in slot.split(":"))
            local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=CAIRO)
            utc = local.astimezone(timezone.utc)
            if utc >= start_utc:
                yield utc


def plan_publish_at(upload_utc: datetime, taken=(), item_id: str = "") -> str:
    """Return the RFC3339 UTC publishAt for one item (>= 24 h after upload, unique minute)."""
    upload = _to_utc(upload_utc) or datetime.now(timezone.utc)
    taken_utc = sorted(t for t in (_to_utc(x) for x in taken) if t)
    taken_minutes = {t.replace(second=0, microsecond=0) for t in taken_utc}
    earliest = upload + MIN_AFTER_UPLOAD
    for gap in GAP_PASSES_MINUTES:
        for cand in _candidates(earliest):
            if cand in taken_minutes:
                continue
            if gap and any(abs((cand - t).total_seconds()) < gap * 60 for t in taken_utc):
                continue
            return cand.strftime("%Y-%m-%dT%H:%M:00.000Z")
    # every slot for two weeks is taken: id-hashed free minute inside the first evening window
    seed = int(hashlib.sha256((item_id or "x").encode()).hexdigest()[:6], 16)
    cand = earliest.replace(second=0, microsecond=0)
    for step in range(1, 24 * 60):
        trial = cand + timedelta(minutes=(seed + step * 7) % (24 * 60))
        if trial not in taken_minutes:
            return trial.strftime("%Y-%m-%dT%H:%M:00.000Z")
    return cand.strftime("%Y-%m-%dT%H:%M:00.000Z")


def fetch_taken_publish_times(youtube, limit: int = 100) -> list[str]:
    """Best effort: publishAt of recent uploads on the authorised channel (about 3 quota units). [] on any error."""
    try:
        channel = youtube.channels().list(part="contentDetails", mine=True).execute()
        uploads = channel["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        items = youtube.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=min(limit, 50)).execute()
        ids = [i["contentDetails"]["videoId"] for i in items.get("items", [])]
        if not ids:
            return []
        videos = youtube.videos().list(part="status", id=",".join(ids)).execute()
        return [v["status"]["publishAt"] for v in videos.get("items", []) if v.get("status", {}).get("publishAt")]
    except Exception:  # noqa: BLE001 - planning must never block an upload
        return []
