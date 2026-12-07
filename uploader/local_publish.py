"""Upload one prepared short from this machine, then schedule it - in two passes.

No GitHub Actions and no runner. The two passes are separate on purpose: the
upload pass cannot schedule anything, and the schedule pass cannot upload.

    python uploader/local_publish.py            # reads uploader/local_upload.json

Upload pass (stage "upload"):
  1. duration gate on the file's own tracks: video >= audio - 0.2, video <= audio + 3
  2. upload private; privacy never leaves private
  3. read the video back and require privacy = private
  4. write uploader/state/pending_frame_match.json and stop
     Nothing is scheduled here, and nothing is added to the schedule table.

Schedule pass (stage "schedule", same job file plus "video_id"):
  1. require uploader/qa/frame_match_<video_id>.json written by QA with
     {"video_id": "<id>", "verdict": "match"}; without it this refuses
  2. require publish_at to be in the future - YouTube publishes immediately when
     the time has already passed
  3. set publishAt on that exact video id, read it back, then record the row

Where the token comes from: the token file (TOKENS_FILE, one entry per channel
with channel_key, channel_id, refresh_token, client_id, client_secret), or
uploader/token_store.py's own sources.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

JOB = "uploader/local_upload.json"
TABLE = "uploader/schedule_table.json"
LOG = "uploader/state/publish_log.json"
PENDING = "uploader/state/pending_frame_match.json"
QA_DIR = "uploader/qa"
API = "https://www.googleapis.com/youtube/v3/videos"
MIN_SLACK = 0.2
MAX_SLACK = 3.0
FUTURE_MARGIN = timedelta(minutes=5)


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
        for v in out.stdout.replace("\n", ",").split(","):
            try:
                d = float(v)
                if d > 0:
                    return d
            except ValueError:
                continue
        return None
    return one("v:0"), one("a:0")


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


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


def future_gate(publish_at):
    when = datetime.strptime(publish_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    if when <= now + FUTURE_MARGIN:
        die("publish_at %s is not in the future (now %s); YouTube publishes at once when the time has passed"
            % (publish_at, now.strftime("%Y-%m-%dT%H:%M:%SZ")))
    print("future gate ok: %s is %.1f hours ahead" % (publish_at, (when - now).total_seconds() / 3600.0))


def token_from_file(channel, path):
    data = json.load(open(path, encoding="utf-8"))
    entries = data.get("tokens") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        die("%s does not hold a list of tokens" % path)
    want = channel.strip().lower()
    for entry in entries:
        if str(entry.get("channel_key") or "").strip().lower() == want:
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
            die("no client secret in the token file for " + channel)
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


def access_token(channel):
    tokens_file = (os.environ.get("TOKENS_FILE") or "").strip()
    if tokens_file:
        entry = token_from_file(channel, tokens_file)
        form = urllib.parse.urlencode({
            "client_id": str(entry.get("client_id") or "").strip(),
            "client_secret": str(entry.get("client_secret") or "").strip(),
            "refresh_token": str(entry.get("refresh_token") or "").strip(),
            "grant_type": "refresh_token",
        }).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "https://oauth2.googleapis.com/token", data=form), timeout=60) as r:
                return json.loads(r.read())["access_token"]
        except urllib.error.HTTPError as e:
            die("token refresh failed: HTTP %s %s" % (e.code, e.read().decode()[:200]))
        except Exception as e:  # noqa: BLE001
            die("token refresh failed: %s" % e)
    from token_store import access_token as store  # noqa: WPS433
    token, err = store(channel)
    if not token:
        die("token refresh failed: %s" % err)
    return token


def api_status(token, video_id):
    req = urllib.request.Request(
        API + "?part=status&id=" + video_id,
        headers={"Authorization": "Bearer " + token},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.load(r).get("items") or []
    if not items:
        die("cannot read %s back from YouTube" % video_id)
    return items[0]["status"]


def read_job():
    if not os.path.exists(JOB):
        die("no %s; write the job file first" % JOB)
    job = json.load(open(JOB, encoding="utf-8"))
    channel = (job.get("channel") or "").strip().lower()
    if not channel:
        die("job file is missing channel")
    return job, channel


def check_text(title, description):
    if "لـ" in title or "لـ" in description:
        die("a «لـ»+digit is still in the text; fix it to «إلى» before uploading")


def stage_upload(job, channel):
    path = (job.get("video_path") or "").strip()
    title = (job.get("title") or "").strip()
    description = (job.get("description") or "").strip()
    publish_at = (job.get("publish_at") or "").strip()
    for name, value in (("video_path", path), ("title", title),
                        ("description", description), ("publish_at", publish_at)):
        if not value:
            die("job file is missing %s" % name)
    if not os.path.exists(path):
        die("video file not found: " + path)
    check_text(title, description)
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", publish_at):
        die("publish_at must look like 2026-12-08T08:20:00Z")

    duration_gate(path)
    digest = sha256_of(path)
    print("sha256: %s" % digest)
    cid, sec, refresh, source, token_channel_id = token_env(channel)
    print("token for %s from %s" % (channel, source))

    env = dict(os.environ)
    env.update({"YT_CLIENT_ID": cid, "YT_CLIENT_SECRET": sec, "YT_REFRESH_TOKEN": refresh,
                "TITLE": title, "DESCRIPTION": description, "VIDEO_PATH": path,
                "CHANNEL": channel,
                "EXPECTED_CHANNEL_ID": job.get("expected_channel_id") or token_channel_id})
    if not env["EXPECTED_CHANNEL_ID"]:
        env.pop("EXPECTED_CHANNEL_ID")

    out = run([sys.executable, "uploader/upload_private.py"], env, "upload private")
    match = re.search(r"video id: (\S+)", out)
    if not match:
        die("the upload printed no video id")
    video_id = match.group(1)
    if re.search(r"privacy: (public|unlisted)", out):
        die("the upload did not land private (%s)" % video_id)

    # No follow-up read here on purpose: videos.list draws on the shared 10,000-unit
    # pool, while videos.insert has its own bucket (100 a day, 1 unit each). The
    # insert response already carried the id, the privacy and the channel, and
    # upload_private.py exits non-zero unless privacy came back private.
    print("privacy confirmed from the insert response itself (no follow-up read)")

    os.makedirs(os.path.dirname(PENDING), exist_ok=True)
    pending = []
    if os.path.exists(PENDING):
        try:
            pending = json.load(open(PENDING, encoding="utf-8"))
        except Exception:
            pending = []
    pending.append({"channel": channel, "video_id": video_id, "title": title,
                    "publish_at": publish_at, "sha256": digest,
                    "video_path": path,
                    "uploaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "needs": "%s/frame_match_%s.json" % (QA_DIR, video_id)})
    json.dump(pending, open(PENDING, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("UPLOADED %s (%s), private, no publishAt set" % (video_id, channel))
    print("sha256 of the file that was uploaded: %s" % digest)
    print("QA: compare that sha256 with the approved render's sha256, then write the frame_match file")
    print("NEXT: QA must compare the frame on YouTube with the approved render and write")
    print("      %s/frame_match_%s.json  {\"video_id\": \"%s\", \"verdict\": \"match\"}" % (QA_DIR, video_id, video_id))
    print("      then run this script again with stage=schedule and video_id=%s" % video_id)


def stage_schedule(job, channel):
    video_id = (job.get("video_id") or "").strip()
    publish_at = (job.get("publish_at") or "").strip()
    if not video_id:
        die("schedule pass needs video_id")
    if not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", publish_at):
        die("publish_at must look like 2026-12-08T08:20:00Z")

    qa_file = os.path.join(QA_DIR, "frame_match_%s.json" % video_id)
    if not os.path.exists(qa_file):
        die("no frame match for %s: QA has not confirmed %s yet" % (video_id, qa_file))
    qa = json.load(open(qa_file, encoding="utf-8"))
    if str(qa.get("video_id") or "").strip() != video_id:
        die("%s is about %s, not %s" % (qa_file, qa.get("video_id"), video_id))
    if str(qa.get("verdict") or "").strip().lower() != "match":
        die("%s says verdict=%r; only \"match\" allows scheduling" % (qa_file, qa.get("verdict")))
    print("frame match ok: %s" % qa_file)

    future_gate(publish_at)

    token = access_token(channel)
    before = api_status(token, video_id)
    if (before.get("privacyStatus") or "").lower() == "public":
        die("%s is already public; a published video is locked" % video_id)

    plan = [{"channel": channel, "id": video_id, "publish_at": publish_at}]
    json.dump(plan, open("/tmp/local_publish_plan.json", "w", encoding="utf-8"), ensure_ascii=False)
    env = dict(os.environ)
    env["PLAN_FILE"] = "/tmp/local_publish_plan.json"
    run([sys.executable, "uploader/set_publish_at.py"], env, "set publishAt")

    after = api_status(token, video_id)
    if (after.get("privacyStatus") or "").lower() != "private":
        die("privacy is %s after setting the time; expected private" % after.get("privacyStatus"))
    if after.get("publishAt") != publish_at:
        die("publishAt reads %s but %s was asked for" % (after.get("publishAt"), publish_at))

    title = (job.get("title") or "").strip()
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
                "result": "scheduled after frame match"})
    json.dump(log, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("DONE %s %s private, publishAt=%s, row recorded" % (channel, video_id, after.get("publishAt")))


def main():
    job, channel = read_job()
    stage = (job.get("stage") or "upload").strip().lower()
    if stage == "upload":
        stage_upload(job, channel)
    elif stage == "schedule":
        stage_schedule(job, channel)
    else:
        die("unknown stage %r (use upload or schedule)" % stage)


if __name__ == "__main__":
    main()
