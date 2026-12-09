"""Append scheduled publishes to uploader/state/schedule_register.json.

One place that records every video we schedule, so nothing is scheduled in a
corner and then forgotten. Call record() AFTER the action succeeded. Nothing here
may break the caller: record() catches its own errors and only prints a warning.

Entry fields: video_id, channel, title, publish_at_utc, publish_at_cairo,
scheduled_by, recorded_at.
"""
import datetime
import json
import os

PATH = "uploader/state/schedule_register.json"


def _cairo(stamp):
    dt = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone(datetime.timedelta(hours=2))).isoformat()


def record(video_id, channel, title, publish_at, scheduled_by):
    """Add or update one entry. Returns True when the file was written."""
    try:
        if not video_id or not publish_at:
            return False
        try:
            with open(PATH, encoding="utf-8") as handle:
                reg = json.load(handle)
        except Exception:
            reg = {"version": 2, "entries": []}
        entries = reg.get("entries")
        if not isinstance(entries, list):
            entries = []
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        row = {
            "video_id": video_id,
            "channel": (channel or "").upper(),
            "title": (title or "")[:70],
            "publish_at_utc": publish_at,
            "publish_at_cairo": _cairo(publish_at),
            "scheduled_by": scheduled_by,
            "recorded_at": now,
        }
        for index, old in enumerate(entries):
            if old.get("video_id") == video_id:
                entries[index] = row
                break
        else:
            entries.append(row)
        reg["entries"] = entries
        reg["count"] = len(entries)
        reg["updated_at"] = now
        reg.setdefault(
            "rule",
            "كل جدولة جديدة لازم تتضاف هنا: video_id, channel, publish_at_utc, publish_at_cairo, scheduled_by, recorded_at",
        )
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        temp = PATH + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(reg, handle, ensure_ascii=False, indent=1)
        os.replace(temp, PATH)
        print("register: recorded %s at %s" % (video_id, publish_at))
        return True
    except Exception as exc:  # never let the register break an upload or a reschedule
        print("register: WARN could not write (%s); the action itself is unaffected" % exc)
        return False


def clear(video_id):
    """Drop one entry after its publishAt was removed. Never raises."""
    try:
        if not video_id:
            return False
        try:
            with open(PATH, encoding="utf-8") as handle:
                reg = json.load(handle)
        except Exception:
            return False
        entries = [e for e in reg.get("entries", []) if e.get("video_id") != video_id]
        if len(entries) == len(reg.get("entries", [])):
            return False
        reg["entries"] = entries
        reg["count"] = len(entries)
        reg["updated_at"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        temp = PATH + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(reg, handle, ensure_ascii=False, indent=1)
        os.replace(temp, PATH)
        print("register: cleared %s" % video_id)
        return True
    except Exception as exc:  # never let the register break the caller
        print("register: WARN could not clear (%s)" % exc)
        return False
