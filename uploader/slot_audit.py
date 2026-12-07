"""Which slots of the day actually have a video, and which are missing.

The channel folders are the reference: every channel has three slots a day -
04:00, 12:00 and 20:00 Cairo. This reads uploader/schedule_table.json and writes
uploader/slot_grid.json with one row per channel, day and slot:

    filled   a row exists and carries a video id
    empty    a row exists but has no video id (nothing to publish)
    missing  no row at all for that slot
    offgrid  a row exists at a time that is not one of the three slots

Read only: it never edits the table, never calls YouTube, and never publishes.
"""
import json
import os
from datetime import datetime, timedelta, timezone

TABLE = "uploader/schedule_table.json"
OUT = "uploader/slot_grid.json"
CAIRO = timezone(timedelta(hours=2))
SLOTS = ["04:00", "12:00", "20:00"]
CHANNELS = ["YOUTUBE", "BW", "CASHCOMPASS", "CRAFTBITE", "SPECSCOPE",
            "FOCUSLAB", "WHYWORKS", "GARAGESENSE", "SCRIBBLEPALS"]


def rows_of(path):
    data = json.load(open(path, encoding="utf-8"))
    return data["videos"] if isinstance(data, dict) else data


def main():
    rows = rows_of(TABLE)
    cells = {}
    for r in rows:
        pa = (r.get("publish_at") or "").strip()
        if not pa:
            cells.setdefault((r.get("channel"), "no-date"), {})["no-time"] = r
            continue
        dt = datetime.strptime(pa, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(CAIRO)
        cells.setdefault((r.get("channel"), dt.strftime("%Y-%m-%d")), {})[dt.strftime("%H:%M")] = r

    days = sorted({d for (_, d) in cells if d != "no-date"})
    grid, summary = [], {}
    for day in days:
        for ch in CHANNELS:
            have = cells.get((ch, day), {})
            for slot in SLOTS:
                r = have.get(slot)
                if r is None:
                    state = "missing"
                elif r.get("video_id"):
                    state = "filled"
                else:
                    state = "empty"
                grid.append({
                    "channel": ch, "day": day, "slot": slot, "state": state,
                    "video_id": (r or {}).get("video_id") or None,
                    "title": (r or {}).get("title"),
                })
            for t in sorted(have):
                if t in SLOTS:
                    continue
                r = have[t]
                grid.append({
                    "channel": ch, "day": day, "slot": t, "state": "offgrid",
                    "video_id": r.get("video_id") or None, "title": r.get("title"),
                })
    for row in grid:
        key = row["state"]
        summary[key] = summary.get(key, 0) + 1

    out = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "slots_per_day": SLOTS,
        "timezone": "Africa/Cairo",
        "summary": summary,
        "grid": grid,
    }
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("wrote %s: %s" % (OUT, summary))
    for day in days:
        miss = [r["channel"] + " " + r["slot"] for r in grid if r["day"] == day and r["state"] in ("missing", "empty")]
        if miss:
            print("%s: %d slots without a video" % (day, len(miss)))


if __name__ == "__main__":
    main()
