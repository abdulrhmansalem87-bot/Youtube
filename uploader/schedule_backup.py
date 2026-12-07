"""Dated backups of the publishing table and of what YouTube reports.

    python uploader/schedule_backup.py backup             # today's copy of the table
    python uploader/schedule_backup.py states             # today's per-channel status snapshot
    python uploader/schedule_backup.py list               # what copies exist
    python uploader/schedule_backup.py restore 2026-12-07 # put that table copy back

`backup` is a byte copy of uploader/schedule_table.json: every channel, video,
title and publish_at it holds. `states` asks YouTube for the privacy status and
publishAt of each channel's recent uploads and writes them to
uploader/backups/states_<date>.json - read only, it never changes a video, and a
channel that fails is recorded with its error instead of stopping the run.
`restore` only overwrites the table with an older copy; it never touches YouTube.
"""
import json
import os
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TABLE = "uploader/schedule_table.json"
BACKUPS = "uploader/backups"

# channel -> channel id (the uploads playlist is read from it)
CHANNEL_IDS = {
    "nojoom": "UCVblnk8Gg2eWhB5-6KN-RZw",
    "bytewatch": "UC1mu2hpYay3zg8BrhcfPnOQ",
    "cashcompass": "UC92ypg2KR1jh7OuVWyKIRpQ",
    "craftbite": "UCwNnH4H7Z7Hd3S_pSzmNHvw",
    "specscope": "UCAlm2UMRK0u4BFwCApV6MBA",
    "focuslab": "UCl95NhcYMFCBpUFK0c1pdrA",
    "whyworks": "UCbv6yKBTDLA10tZucUWXXMA",
    "garagesense": "UCF25Ed2ke-I5MjZxmAArPiA",
    "scribblepals": "UCU5Zws0aPi-WxxVCQKLVYHw",
}

API = "https://www.googleapis.com/youtube/v3/"


def rows_of(path):
    data = json.load(open(path, encoding="utf-8"))
    return data["videos"] if isinstance(data, dict) else data


def today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def backup():
    os.makedirs(BACKUPS, exist_ok=True)
    dest = os.path.join(BACKUPS, "schedule_table_%s.json" % today())
    shutil.copyfile(TABLE, dest)
    print("backup: %s (%d rows)" % (dest, len(rows_of(dest))))
    return dest


def _get(path, token, **params):
    url = API + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def _channel_states(token, channel_id):
    ch = _get("channels", token, part="contentDetails", id=channel_id)
    items = ch.get("items") or []
    if not items:
        return {"error": "channel not found for this token"}
    uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    for _ in range(2):  # two pages = the 100 newest uploads
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            params["pageToken"] = page
        pl = _get("playlistItems", token, **params)
        for it in pl.get("items") or []:
            vid = (it.get("contentDetails") or {}).get("videoId")
            if vid:
                ids.append(vid)
        page = pl.get("nextPageToken")
        if not page:
            break
    videos = []
    for i in range(0, len(ids), 50):
        vs = _get("videos", token, part="snippet,status", id=",".join(ids[i:i + 50]))
        for v in vs.get("items") or []:
            st = v.get("status") or {}
            sn = v.get("snippet") or {}
            videos.append({
                "video_id": v.get("id"),
                "title": sn.get("title"),
                "published_at": sn.get("publishedAt"),
                "privacy": st.get("privacyStatus"),
                "publish_at": st.get("publishAt"),
            })
    return {"count": len(videos), "videos": videos}


def states():
    from token_store import access_token  # noqa: WPS433 (uploader/ is on sys.path)
    os.makedirs(BACKUPS, exist_ok=True)
    out = {"taken_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "channels": {}}
    for channel, channel_id in sorted(CHANNEL_IDS.items()):
        try:
            token, err = access_token(channel)
            if not token:
                out["channels"][channel] = {"error": str(err)[:200]}
                print("%s: no token (%s)" % (channel, err))
                continue
            info = _channel_states(token, channel_id)
            out["channels"][channel] = info
            print("%s: %s" % (channel, info.get("count", info.get("error"))))
        except Exception as exc:  # one bad channel must not stop the snapshot
            out["channels"][channel] = {"error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}
            print("%s: failed %s" % (channel, exc))
    dest = os.path.join(BACKUPS, "states_%s.json" % today())
    json.dump(out, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("states: %s" % dest)
    return dest


def list_backups():
    if not os.path.isdir(BACKUPS):
        print("no backups yet")
        return
    names = sorted(n for n in os.listdir(BACKUPS) if n.endswith(".json"))
    for n in names:
        path = os.path.join(BACKUPS, n)
        if n.startswith("schedule_table_"):
            print("%s  %d rows" % (n, len(rows_of(path))))
        else:
            print(n)
    if not names:
        print("no backups yet")


def restore(day):
    src = os.path.join(BACKUPS, "schedule_table_%s.json" % day)
    if not os.path.exists(src):
        sys.exit("no backup for %s (run list)" % day)
    shutil.copyfile(TABLE, TABLE + ".before-restore")
    shutil.copyfile(src, TABLE)
    print("restored %s over %s (%d rows); previous table kept as %s.before-restore"
          % (src, TABLE, len(rows_of(TABLE)), TABLE))


def main():
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "backup").lower()
    if cmd == "backup":
        backup()
    elif cmd == "states":
        states()
    elif cmd == "list":
        list_backups()
    elif cmd == "restore":
        if len(sys.argv) < 3:
            sys.exit("restore needs a date, e.g. restore 2026-12-07")
        restore(sys.argv[2])
    else:
        sys.exit("unknown command %s (use backup, states, list or restore)" % cmd)


if __name__ == "__main__":
    main()
