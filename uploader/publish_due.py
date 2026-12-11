"""Publish any video whose scheduled time has passed.
اتوقفت 11 ديسمبر لأنها بتنشر من غير أي بوابة — النشر بقى بالـpublishAt في الـinsert.

Reads uploader/schedule_table.json (a list of {channel, video_id, publish_at}),
and for every entry whose publish_at is now or in the past, sets the video to
public through the YouTube API. A video that is already public is logged and
skipped, so this never fights a publishAt that YouTube already honoured.

Environment:
  CRED_<KEY>_ID / _SECRET / _REFRESH   OAuth client per channel key
  FORCE_VIDEO   optional video id to publish now regardless of its time
Writes uploader/state/publish_log.json and prints one line per video.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://www.googleapis.com/youtube/v3"
TABLE = "uploader/schedule_table.json"
LOG = "uploader/state/publish_log.json"


def cred(key, k):
    return (os.environ.get("CRED_%s_%s" % (key, k)) or "").strip()


def token(key):
    form = urllib.parse.urlencode({
        "client_id": cred(key, "ID"), "client_secret": cred(key, "SECRET"),
        "refresh_token": cred(key, "REFRESH"), "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())["access_token"]


def call(url, tok, method="GET", body=None):
    headers = {"Authorization": "Bearer " + tok}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def main():
    now = datetime.now(timezone.utc)
    force = (os.environ.get("FORCE_VIDEO") or "").strip()
    with open(TABLE, encoding="utf-8") as f:
        table = json.load(f)
    entries = table.get("videos", table) if isinstance(table, dict) else table
    try:
        with open(LOG, encoding="utf-8") as f:
            log = json.load(f)
    except Exception:
        log = []
    changed = False
    for e in entries:
        vid = (e.get("video_id") or "").strip()
        if len(vid) < 11:  # skip rows with no video id yet
            continue
        key = (e.get("channel") or "").strip().upper()
        when = e["publish_at"]
        due = when <= now.strftime("%Y-%m-%dT%H:%M:%SZ")
        if force and force != vid:
            continue
        if not due and not force:
            continue
        row = {"ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "video_id": vid,
               "channel": key, "publish_at": when, "forced": bool(force)}
        try:
            tok = token(key)
            item = call(API + "/videos?part=status&id=" + urllib.parse.quote(vid), tok)["items"][0]
            st = item["status"]
            if (os.environ.get("DRY_RUN") or "").strip().lower() == "true":
                row["result"] = "dry run: would publish (currently %s)" % st.get("privacyStatus")
            elif st.get("privacyStatus") == "public":
                row["result"] = "already public"
            else:
                body = {"id": vid, "status": {k: st[k] for k in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids") if k in st}}
                body["status"]["privacyStatus"] = "public"
                call(API + "/videos?part=status", tok, method="PUT", body=body)
                after = call(API + "/videos?part=status&id=" + urllib.parse.quote(vid), tok)["items"][0]["status"]
                row["result"] = "published" if after.get("privacyStatus") == "public" else "still " + str(after.get("privacyStatus"))
        except Exception as exc:  # noqa: BLE001
            row["result"] = "error: %s" % str(exc)[:300]
        print("PUBLISH", json.dumps(row, ensure_ascii=False))
        log.append(row)
        changed = True
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    bad = [r for r in log if r.get("ts") == stamp and
           (str(r.get("result", "")).startswith("error") or str(r.get("result", "")).startswith("still"))]
    if changed:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=1)
    else:
        print("nothing due")
    if bad:
        print("ALERT overdue-slot-failed", json.dumps(bad, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
