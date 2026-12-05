"""Read-only publishing watchdog.

Compares config/publish_plan.json with what YouTube says about each video.
Only GET requests. Never uploads, edits, schedules, deletes or changes visibility.
Exit 1 (so GitHub emails its failure notice) when:
  - a planned publish time has passed (10+ min) and the video is not public, or
  - a future planned video is not private+scheduled for the planned time, or
  - a planned video cannot be found on the channel the token belongs to.
Environment per channel: NOJOOM_* = YT_CLIENT_ID/SECRET/REFRESH_TOKEN, BW_* the same for ByteWatch.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://www.googleapis.com/youtube/v3"
CHANNELS = {
    "nojoom": ("UCVblnk8Gg2eWhB5-6KN-RZw", "NOJOOM"),
    "bytewatch": ("UC1mu2hpYay3zg8BrhcfPnOQ", "BW"),
}


def get(url, token=None, form=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    data = urllib.parse.urlencode(form).encode() if form else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers)) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        sys.exit("HTTP %s from %s: %s" % (exc.code, url.split("?")[0], exc.read().decode()[:300]))


def token_for(prefix):
    parts = [os.environ.get(prefix + "_" + k, "").strip() for k in ("ID", "SECRET", "REFRESH")]
    if not all(parts):
        return None
    out = get("https://oauth2.googleapis.com/token", form={
        "client_id": parts[0], "client_secret": parts[1], "refresh_token": parts[2], "grant_type": "refresh_token"})
    return out["access_token"]


def parse(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def main():
    plan = json.load(open("config/publish_plan.json", encoding="utf-8"))
    now = datetime.now(timezone.utc)
    problems, notes = [], []
    by_channel = {}
    for item in plan["videos"]:
        by_channel.setdefault(item["channel"], []).append(item)
    for channel, items in by_channel.items():
        expected_id, prefix = CHANNELS[channel]
        token = token_for(prefix)
        if not token:
            problems.append("%s: no credentials, cannot check %d planned videos" % (channel, len(items)))
            continue
        mine = get(API + "/channels?part=id&mine=true", token)
        ids = [c["id"] for c in mine.get("items", [])]
        if expected_id not in ids:
            problems.append("%s: token belongs to %s, expected %s" % (channel, ids, expected_id))
            continue
        vids = {}
        keys = [i["id"] for i in items]
        for n in range(0, len(keys), 50):
            res = get(API + "/videos?part=status,snippet&id=" + ",".join(keys[n:n + 50]), token)
            for v in res.get("items", []):
                vids[v["id"]] = v
        for item in items:
            v = vids.get(item["id"])
            label = "%s %s (%s)" % (channel, item["id"], item.get("title", ""))
            if not v:
                problems.append(label + ": not found on the channel")
                continue
            if v["snippet"].get("channelId") != expected_id:
                problems.append(label + ": belongs to another channel")
                continue
            st = v["status"]
            when = parse(item["publish_at"])
            privacy = st.get("privacyStatus")
            if when + timedelta(minutes=10) <= now:
                if privacy != "public":
                    problems.append("%s: planned %s, but it is %s (missed publish)" % (label, item["publish_at"], privacy))
                else:
                    notes.append(label + ": public as planned")
            else:
                got = st.get("publishAt")
                if privacy != "private" or not got:
                    problems.append("%s: planned %s, but it is %s with no schedule" % (label, item["publish_at"], privacy))
                elif parse(got[:19] + "Z") != when:
                    problems.append("%s: scheduled %s, plan says %s" % (label, got, item["publish_at"]))
                else:
                    notes.append(label + ": scheduled " + got)
    upcoming = [i for i in plan["videos"] if now < parse(i["publish_at"]) <= now + timedelta(hours=30)]
    if not upcoming:
        print("::warning::Nothing in the plan is due in the next 30 hours.")
    for line in notes:
        print("ok:", line)
    for line in problems:
        print("::error::" + line)
    if problems:
        sys.exit(1)
    print("watchdog ok: %d planned videos match" % len(plan["videos"]))


if __name__ == "__main__":
    main()
