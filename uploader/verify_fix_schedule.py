"""Check one PRIVATE upload against its Drive source, fix description line breaks, then set its publish time.

Checks (any failure stops before anything is changed):
  token channel == EXPECTED_CHANNEL_ID, video belongs to that channel, video is private and processed,
  uploaded file size == Drive source size, uploaded duration within 1.0 s of the source render (ffprobe).
Then: description re-split into title / source / disclaimer / hashtags lines (text unchanged),
and privacyStatus=private plus publishAt. It never sets a video public directly.
This is a size-and-duration check only. Frames are not viewed.
"""
import json, os, re, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

API = "https://www.googleapis.com/youtube/v3"


def need(n):
    v = os.environ.get(n, "").strip()
    if not v:
        sys.exit("missing environment variable: %s" % n)
    return v


def call(url, token=None, method="GET", body=None, form=None):
    h, d = {}, None
    if token:
        h["Authorization"] = "Bearer " + token
    if body is not None:
        d = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    if form is not None:
        d = urllib.parse.urlencode(form).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=d, headers=h, method=method)) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %s from %s: %s" % (e.code, url.split("?")[0], e.read().decode()[:500]))


def iso_seconds(s):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", s)
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3) or 0)


def mp4_duration(path):
    data = open(path, "rb").read()
    i = data.find(b"mvhd")
    if i < 0:
        sys.exit("cannot read source duration (no mvhd box)")
    ver = data[i + 4]
    if ver == 1:
        ts = int.from_bytes(data[i + 24:i + 28], "big"); dur = int.from_bytes(data[i + 28:i + 36], "big")
    else:
        ts = int.from_bytes(data[i + 16:i + 20], "big"); dur = int.from_bytes(data[i + 20:i + 24], "big")
    return dur / ts


def drive_source():
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload
    import google.auth
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    svc = build("drive", "v3", credentials=creds, cache_discovery=False)
    fid = need("DRIVE_FILE_ID")
    meta = svc.files().get(fileId=fid, fields="name,size").execute()
    path = "/tmp/src.mp4"
    with open(path, "wb") as f:
        dl = MediaIoBaseDownload(f, svc.files().get_media(fileId=fid), chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = dl.next_chunk()
    out = mp4_duration(path)
    return int(meta["size"]), float(out), meta["name"]


def reflow(title, desc):
    if "\n" in desc:
        return desc
    d = desc.strip()
    if not d.startswith(title):
        sys.exit("refusing: description does not start with the title, will not guess its layout")
    rest = d[len(title):].strip()
    m = re.match(r"(المصدر:\s*\S+)\s*(.*?)\s*(#.*)$", rest, re.S)
    if not m:
        sys.exit("refusing: could not split description into source / disclaimer / hashtags")
    out = "\n".join([title, m.group(1), m.group(2), m.group(3)])
    if re.sub(r"\s+", " ", out) != re.sub(r"\s+", " ", d):
        sys.exit("refusing: reflow would change the text")
    return out


def main():
    expected, vid, publish_at = need("EXPECTED_CHANNEL_ID"), need("VIDEO_ID"), need("PUBLISH_AT")
    when = datetime.strptime(publish_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if when < datetime.now(timezone.utc) + timedelta(minutes=15):
        sys.exit("refusing: publish time less than 15 minutes ahead")
    token = call("https://oauth2.googleapis.com/token", method="POST", form={
        "client_id": need("YT_CLIENT_ID"), "client_secret": need("YT_CLIENT_SECRET"),
        "refresh_token": need("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"})["access_token"]
    ch = call(API + "/channels?part=id,snippet&mine=true", token)["items"][0]
    print("token channel: %s (%s)" % (ch["id"], ch["snippet"]["title"]))
    if ch["id"] != expected:
        sys.exit("refusing: token channel mismatch")
    items = call(API + "/videos?part=snippet,status,contentDetails,fileDetails,processingDetails&id=" + urllib.parse.quote(vid), token).get("items", [])
    if not items:
        sys.exit("video not found on this channel")
    v = items[0]
    if v["snippet"]["channelId"] != expected:
        sys.exit("refusing: video belongs to another channel")
    st = v["status"]
    print("video %s: privacy=%s upload=%s publishAt=%s" % (vid, st.get("privacyStatus"), st.get("uploadStatus"), st.get("publishAt")))
    if st.get("privacyStatus") != "private" or st.get("uploadStatus") != "processed":
        sys.exit("MISMATCH: video must be private and processed")
    fd = v.get("fileDetails") or {}
    up_size = int(fd.get("fileSize", -1))
    up_dur = iso_seconds(v["contentDetails"]["duration"])
    src_size, src_dur, name = drive_source()
    print("source %s: %d bytes, %.2f s" % (name, src_size, src_dur))
    print("uploaded: %d bytes, %.2f s, processing=%s" % (up_size, up_dur, (v.get("processingDetails") or {}).get("processingStatus")))
    if up_size != src_size:
        sys.exit("MISMATCH: uploaded size %d != source size %d" % (up_size, src_size))
    if abs(up_dur - src_dur) > 1.0:
        sys.exit("MISMATCH: duration differs by %.2f s" % abs(up_dur - src_dur))
    print("CHECK PASS: size equal, duration within 1.0 s, channel correct (size and duration only, frames not viewed)")

    sn = v["snippet"]
    new_desc = reflow(sn["title"], sn.get("description", ""))
    print("new description:\n" + new_desc)
    if os.environ.get("DRY_RUN", "").strip().lower() == "true":
        print("dry run, nothing sent"); return
    snippet = {"title": sn["title"], "description": new_desc, "categoryId": sn["categoryId"]}
    for k in ("tags", "defaultLanguage", "defaultAudioLanguage"):
        if k in sn:
            snippet[k] = sn[k]
    call(API + "/videos?part=snippet", token, method="PUT", body={"id": vid, "snippet": snippet})
    status = {k: st[k] for k in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids") if k in st}
    status.update({"privacyStatus": "private", "publishAt": publish_at})
    print("sending status:", json.dumps(status))
    resp = call(API + "/videos?part=status", token, method="PUT", body={"id": vid, "status": status})
    print("response status:", json.dumps(resp.get("status")))
    a = call(API + "/videos?part=snippet,status&id=" + urllib.parse.quote(vid), token)["items"][0]
    print("read back: privacy=%s publishAt=%s title=%s" % (a["status"]["privacyStatus"], a["status"].get("publishAt"), a["snippet"]["title"]))
    print("read back description:\n" + a["snippet"]["description"])
    if a["status"]["privacyStatus"] != "private" or not a["status"].get("publishAt"):
        sys.exit("read-back does not show private plus publish time")
    print("ok: scheduled for %s" % a["status"]["publishAt"])
    try:
        from uploader.schedule_register import record as record_schedule
        record_schedule(vid, ch["snippet"]["title"], a["snippet"].get("title", ""),
                        a["status"]["publishAt"], "uploader/verify_fix_schedule.py (verify-fix-schedule.yml)")
    except Exception as exc:  # the register must never break a schedule
        print("register: WARN %s" % exc)


if __name__ == "__main__":
    main()
