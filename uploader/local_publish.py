"""Upload one prepared short from this machine and give it its publish time.

Runs the same steps the workflows run, but locally: no GitHub Actions and no
runner. One command, one video, and it stops at the first thing that is wrong.

    python uploader/local_publish.py            # reads uploader/local_upload.json

The job file holds a single video:

    {"channel": "cashcompass",
     "video_path": "/downloads/cashcompass_0800_d8.mp4",
     "title": "...", "description": "...",
     "publish_at": "2026-12-08T08:20:00Z"}

Where the token comes from (uploader/token_store.py decides):
  config/tokens/<channel>.enc + OAUTH_CLIENT_ID / OAUTH_CLIENT_SECRET, or
  <PREFIX>_CLIENT_ID / <PREFIX>_CLIENT_SECRET / <PREFIX>_REFRESH in the environment.

Order, and it stops at the first failure:
  1. duration gate on the file's own tracks: video >= audio - 0.2 and video <= audio + 3
  2. upload private (uploader/upload_private.py); privacy never leaves private
  3. set the publish time after the upload (uploader/set_publish_at.py)
  4. read the video back and require privacy private and publishAt exactly right
  5. append the row to uploader/schedule_table.json and a line to the publish log

It never changes a video that is already public, and it never sets publishAt at
upload time.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

JOB = "uploader/local_upload.json"
TABLE = "uploader/schedule_table.json"
LOG = "uploader/state/publish_log.json"
API = "https://www.googleapis.com/youtube/v3/videos"
MIN_SLACK = 0.2   # video may be this much shorter than the audio
MAX_SLACK = 3.0   # and this much longer


def die(msg):
    sys.exit("STOP: " + msg)


def probe_durations(path):
    def one(kind):
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", kind,
             "-show_entries", "stream=duration", "-of", "csv=p=0", path],
            capture_output=True, text=True,
        )
        if out.returncode != 0:
            return None
        vals = [v for v in out.stdout.replace("\n", ",").split(",") if v.strip()]
        for v in vals:
            try:
                d = float(v)
                if d > 0:
                    return d
            except ValueError:
                continue
        return None
    return one("v:0"), one("a:0")


def duration_gate(path):
    video, audio = probe_durations(path)
    if video is None:
        die("no video stream duration in %s" % os.path.basename(path))
    if audio is None:
        die("%s has no audio stream, so the video/audio gate cannot be checked" % os.path.basename(path))
    if video < audio - MIN_SLACK or video > audio + MAX_SLACK:
        die("duration gate: video %.2fs vs audio %.2fs (allowed %.1f to +%.1f)"
            % (video, audio, audio - MIN_SLACK, audio + MAX_SLACK))
    print("duration gate ok: video %.2fs, audio %.2fs" % (video, audio))


def token_from_file(channel, path):
    """One entry from the token file the consent flow wrote (youtube_tokens.json).

    Keys it understands, per entry: channel_key, channel_id, refresh_token,
    client_id, and client_secret when the file carries it.
    """
    data = json.load(open(path, encoding="utf-8"))
    entries = data.get("tokens") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        die("%s does not hold a list of tokens" % path)
    want = channel.strip().lower()
    for entry in entries:
        key = str(entry.get("channel_key") or "").strip().lower()
        if key == want:
            return entry
    for entry in entries:
        key = str(entry.get("channel_key") or "").strip().lower()
        if want in key or key in want:
            return entry
    die("no token entry for %s in %s (found %s)"
        % (channel, path, ", ".join(str(e.get("channel_key")) for e in entries)))


def token_env(channel):
    tokens_file = (os.environ.get("TOKENS_FILE") or "").strip()
    if tokens_file:
        entry = token_from_file(channel, tokens_file)
        refresh = str(entry.get("refresh_token") or "").strip()
        cid = str(entry.get("client_id") or "").strip()
        sec = (str(entry.get("client_secret") or "").strip()
               or (os.environ.get("OAUTH_CLIENT_SECRET") or "").strip())
        if not refresh or not cid:
            die("the token entry for %s is missing refresh_token or client_id" % channel)
        if not sec:
            die("no client secret: put client_secret in the token file or OAUTH_CLIENT_SECRET in the environment")
        return cid, sec, refresh, "tokens file", str(entry.get("channel_id") or "").strip()
    from token_store import CHANNELS, _refresh_and_source  # noqa: WPS433
    refresh, source = _refresh_and_source(channel)
    if not refresh:
        die("no token for %s: run the OAuth flow first" % channel)
    if source == "file":
        cid = (os.environ.get("OAUTH_CLIENT_ID") or "").strip()
        sec = (os.environ.get("OAUTH_CLIENT_SECRET") or "").strip()
        if not cid or not sec:
            die("the .enc token needs OAUTH_CLIENT_ID and OAUTH_CLIENT_SECRET")
    else:
        prefix = CHANNELS[channel]
        cid = (os.environ.get(prefix + "_CLIENT_ID") or "").strip()
        sec = (os.environ.get(prefix + "_CLIENT_SECRET") or "").strip()
        if not cid or not sec:
            die("no client id/secret for " + prefix)
    return cid, sec, refresh, source, ""


def run(cmd, env, label):
    print("--- %s" % label)
    out = subprocess.run(cmd, env=env, capture_output=True, text=True)
    tail = (out.stdout or "") + (out.stderr or "")
    print(tail.strip()[-1500:])
    if out.returncode != 0:
        die("%s failed (exit %s)" % (label, out.returncode))
    return tail


def video_status(token, video_id):
    req = urllib.request.Request(
        API + "?part=status&id=" + video_id,
        headers={"Authorization": "Bearer " + token},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.load(r).get("items") or []
    if not items:
        die("cannot read %s back from YouTube" % video_id)
    return items[0]["status"]


def access_token(channel):
    from token_store import access_token as store  # noqa: WPS433
    token, err = store(channel)
    if not token:
        die("token refresh failed: %s" % err)
    return token


def record(channel, video_id, title, publish_at):
    table = json.load(open(TABLE, encoding="utf-8"))
    rows = table["videos"] if isinstance(table, dict) else table
    rows.append({"channel": channel.upper(), "video_id": video_id,
                 "title": title, "publish_at": publish_at})
    json.dump(table, open(TABLE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    try:
        log = json.load(open(LOG, encoding="utf-8"))
    except Exception:
        log = []
    log.append({"ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "video_id": video_id, "channel": channel.upper(),
                "publish_at": publish_at, "forced": False,
                "result": "uploaded private, publishAt set"})
    json.dump(log, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("recorded %s in %s and %s" % (video_id, TABLE, LOG))


def main():
    if not os.path.exists(JOB):
        die("no %s; write the job file first" % JOB)
    job = json.load(open(JOB, encoding="utf-8"))
    channel = (job.get("channel") or "").strip().lower()
    path = (job.get("video_path") or "").strip()
    title = (job.get("title") or "").strip()
    description = (job.get("description") or "").strip()
    publish_at = (job.get("publish_at") or "").strip()
    for name, value in (("channel", channel), ("video_path", path), ("title", title),
                        ("description", description), ("publish_at", publish_at)):
        if not value:
            die("job file is missing %s" % name)
    if not os.path.exists(path):
        die("video file not found: " + path)
    if "لـ" in title or "لـ" in description:
        die("a «لـ»+digit is still in the text; fix it to «إلى» before uploading")
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", publish_at):
        die("publish_at must look like 2026-12-08T08:20:00Z")

    duration_gate(path)
    cid, sec, refresh, source, token_channel_id = token_env(channel)
    print("token for %s from %s" % (channel, source))

    env = dict(os.environ)
    env.update({"YT_CLIENT_ID": cid, "YT_CLIENT_SECRET": sec, "YT_REFRESH_TOKEN": refresh,
                "TITLE": title, "DESCRIPTION": description, "VIDEO_PATH": path,
                "CHANNEL": channel, "EXPECTED_CHANNEL_ID": job.get("expected_channel_id") or token_channel_id})
    if not env["EXPECTED_CHANNEL_ID"]:
        env.pop("EXPECTED_CHANNEL_ID")

    out = run([sys.executable, "uploader/upload_private.py"], env, "upload private")
    match = re.search(r"video id: (\S+)", out)
    if not match:
        die("the upload printed no video id")
    video_id = match.group(1)
    if re.search(r"privacy: (public|unlisted)", out):
        die("the upload did not land private (%s)" % video_id)

    token = access_token(channel)
    before = video_status(token, video_id)
    if (before.get("privacyStatus") or "").lower() == "public":
        die("%s is already public; a published video is locked" % video_id)

    plan = [{"channel": channel, "id": video_id, "publish_at": publish_at}]
    json.dump(plan, open("/tmp/local_publish_plan.json", "w", encoding="utf-8"), ensure_ascii=False)
    env2 = dict(os.environ)
    env2["PLAN_FILE"] = "/tmp/local_publish_plan.json"
    run([sys.executable, "uploader/set_publish_at.py"], env2, "set publishAt")

    after = video_status(token, video_id)
    if (after.get("privacyStatus") or "").lower() != "private":
        die("privacy is %s after setting the time; expected private" % after.get("privacyStatus"))
    if after.get("publishAt") != publish_at:
        die("publishAt reads %s but %s was asked for" % (after.get("publishAt"), publish_at))

    record(channel, video_id, title, publish_at)
    print("DONE %s %s privacy=private publishAt=%s" % (channel, video_id, after.get("publishAt")))


if __name__ == "__main__":
    main()
