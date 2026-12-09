"""Set the publish time of one PRIVATE video, after its frame match has passed.

This is the only step that can make a video go public, and it can only do it later,
at a time you name, on a video that already exists as Private. It never sets
privacy to public directly. Upload stays a separate, always-private step.

Environment:
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN   the channel's OAuth client
  EXPECTED_CHANNEL_ID   UC... the token must belong to
  VIDEO_ID              the video to schedule
  PUBLISH_AT            RFC 3339 UTC time, e.g. 2026-12-05T20:00:00Z
  FRAME_MATCH           must be exactly PASS (set by the person who ran the frame match)
  DRY_RUN=true          check everything, print the request, send nothing
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://www.googleapis.com/youtube/v3"


def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit("missing environment variable: %s" % name)
    return value


def call(url, token=None, method="GET", body=None, form=None):
    headers = {}
    data = None
    if token:
        headers["Authorization"] = "Bearer " + token
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method)) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        sys.exit("HTTP %s from %s: %s" % (exc.code, url.split("?")[0], exc.read().decode()[:500]))


def main():
    if os.environ.get("FRAME_MATCH", "").strip() != "PASS":
        sys.exit("refusing: frame_match must be PASS (the frame match has to pass before a publish time is set)")
    expected = need("EXPECTED_CHANNEL_ID")
    video_id = need("VIDEO_ID")
    publish_at = need("PUBLISH_AT")
    when = datetime.strptime(publish_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if when < datetime.now(timezone.utc) + timedelta(minutes=15):
        sys.exit("refusing: publish time %s is less than 15 minutes from now" % publish_at)

    token = call("https://oauth2.googleapis.com/token", method="POST", form={
        "client_id": need("YT_CLIENT_ID"), "client_secret": need("YT_CLIENT_SECRET"),
        "refresh_token": need("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})["access_token"]
    chan = call(API + "/channels?part=id,snippet&mine=true", token)["items"][0]
    print("token channel: %s (%s)" % (chan["id"], chan["snippet"]["title"]))
    if chan["id"] != expected:
        sys.exit("refusing: token belongs to %s, expected %s" % (chan["id"], expected))

    items = call(API + "/videos?part=status,snippet&id=" + urllib.parse.quote(video_id), token).get("items", [])
    if not items:
        sys.exit("video %s not found on this channel" % video_id)
    video = items[0]
    if video["snippet"]["channelId"] != expected:
        sys.exit("refusing: video belongs to %s" % video["snippet"]["channelId"])
    st = video["status"]
    print("video: %s | privacy=%s upload=%s publishAt=%s" % (video_id, st.get("privacyStatus"), st.get("uploadStatus"), st.get("publishAt")))
    if st.get("privacyStatus") != "private":
        sys.exit("refusing: video is %s, only a private video can be scheduled" % st.get("privacyStatus"))
    if st.get("uploadStatus") != "processed":
        sys.exit("refusing: upload status is %s, wait until it is processed" % st.get("uploadStatus"))

    status = {k: st[k] for k in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids") if k in st}
    status["privacyStatus"] = "private"
    status["publishAt"] = publish_at
    body = {"id": video_id, "status": status}
    if os.environ.get("DRY_RUN", "").strip().lower() == "true":
        print("dry run, nothing sent. Would set:", json.dumps(status))
        return
    call(API + "/videos?part=status", token, method="PUT", body=body)
    after = {}
    for attempt in range(1, 4):
        after = call(API + "/videos?part=status&id=" + urllib.parse.quote(video_id), token)["items"][0]["status"]
        print("read back (attempt %d): privacy=%s publishAt=%s" % (attempt, after.get("privacyStatus"), after.get("publishAt")))
        if after.get("privacyStatus") == "private" and after.get("publishAt"):
            break
        if attempt < 3:
            time.sleep(5)
    if after.get("privacyStatus") != "private" or not after.get("publishAt"):
        sys.exit("read-back does not show a private video with a publish time")
    print("ok: %s is scheduled for %s" % (video_id, after["publishAt"]))
    try:
        from uploader.schedule_register import record as record_schedule
        record_schedule(video_id, chan["snippet"]["title"], video["snippet"].get("title", ""),
                        after["publishAt"], "uploader/schedule_video.py (schedule-nojoom.yml)")
    except Exception as exc:  # the register must never break a schedule
        print("register: WARN %s" % exc)


if __name__ == "__main__":
    main()
