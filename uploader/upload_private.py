"""Upload one prepared video to one YouTube channel, private only.

One upload path for channels that have no render pipeline of their own.
It refuses to upload when the token resolves to a channel other than the expected
one, and it has no way to publish: privacy is always private.

Environment:
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN   the channel's OAuth client
  EXPECTED_CHANNEL_ID                                 UC... the upload must land on
  TITLE, DESCRIPTION                                  Arabic text, exactly as QA passed it
  CATEGORY_ID                                         YouTube category id, default 26
  VIDEO_PATH                                          local file, or
  DRIVE_FILE_ID                                       fetch from Drive with Application Default Credentials
                                                      (Workload Identity Federation, no stored key)
  FETCH_ONLY=true                                     stop after the fetch, upload nothing
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


def need(name):
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit("missing environment variable: %s" % name)
    return value


def access_token():
    data = urllib.parse.urlencode({
        "client_id": need("YT_CLIENT_ID"),
        "client_secret": need("YT_CLIENT_SECRET"),
        "refresh_token": need("YT_REFRESH_TOKEN"),
        "grant_type": "refresh_token",
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data)) as r:
            payload = json.load(r)
    except urllib.error.HTTPError as exc:
        sys.exit("token refresh failed: HTTP %s %s" % (exc.code, exc.read().decode()[:400]))
    return payload["access_token"]


def channel_of(token):
    """Best-effort identity pre-check.

    channels.list draws on the shared 10,000-unit read pool, while videos.insert has
    its own bucket. When the read pool is spent this returns (None, None) instead of
    stopping the upload; the insert response's channelId is then the real check.
    """
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
        headers={"Authorization": "Bearer " + token},
    )
    try:
        with urllib.request.urlopen(req) as r:
            items = json.load(r).get("items") or []
    except urllib.error.HTTPError as exc:
        print("channel pre-check skipped: channels.list HTTP %s %s" % (exc.code, exc.read().decode()[:200]))
        return None, None
    if not items:
        print("channel pre-check skipped: channels.list returned no channel for this token")
        return None, None
    return items[0]["id"], items[0]["snippet"]["title"]


def fetch_from_drive():
    """Download the video with a service account. Needs google-auth and the Drive API client."""
    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaIoBaseDownload
    except ImportError:
        sys.exit("DRIVE_FILE_ID is set but google-auth / google-api-python-client are not installed")
    import google.auth
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    file_id = need("DRIVE_FILE_ID")
    meta = service.files().get(fileId=file_id, fields="name,mimeType,size").execute()
    print("drive file: %s (%s, %s bytes)" % (meta.get("name"), meta.get("mimeType"), meta.get("size")))
    if not str(meta.get("mimeType", "")).startswith("video/"):
        sys.exit("not a video: %r" % meta.get("mimeType"))
    path = "/tmp/upload-video.mp4"
    with open(path, "wb") as handle:
        downloader = MediaIoBaseDownload(handle, service.files().get_media(fileId=file_id), chunksize=8 * 1024 * 1024)
        done = False
        while not done:
            _, done = downloader.next_chunk()
    print("downloaded %s bytes" % os.path.getsize(path))
    return path


def upload(token, video_path):
    title = need("TITLE")
    description = need("DESCRIPTION")
    meta = {
        "snippet": {"title": title, "description": description, "categoryId": os.environ.get("CATEGORY_ID") or "26"},
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": os.environ.get("MADE_FOR_KIDS", "true" if os.environ.get("CHANNEL", "").lower() == "scribblepals" else "false").lower() == "true"},
    }
    boundary = "b" + uuid.uuid4().hex
    body = b"".join([
        ("--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n" % boundary).encode(),
        json.dumps(meta, ensure_ascii=False).encode("utf-8"),
        ("\r\n--%s\r\nContent-Type: video/mp4\r\n\r\n" % boundary).encode(),
        open(video_path, "rb").read(),
        ("\r\n--%s--\r\n" % boundary).encode(),
    ])
    url = "https://www.googleapis.com/upload/youtube/v3/videos?part=snippet,status&uploadType=multipart"
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "multipart/related; boundary=%s" % boundary,
        "Content-Length": str(len(body)),
    })
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        sys.exit("upload failed: HTTP %s %s" % (exc.code, exc.read().decode()[:600]))


def main():
    token = access_token()
    expected = need("EXPECTED_CHANNEL_ID")
    channel_id, channel_title = channel_of(token)
    if channel_id:
        print("token channel: %s (%s)" % (channel_id, channel_title))
        if channel_id != expected:
            sys.exit("refusing to upload: token belongs to %s, expected %s" % (channel_id, expected))
    else:
        print("no pre-upload identity read; the insert response channelId is the check")

    video_path = os.environ.get("VIDEO_PATH", "").strip()
    if not video_path and os.environ.get("DRIVE_FILE_ID", "").strip():
        video_path = fetch_from_drive()
    if not video_path or not os.path.exists(video_path):
        sys.exit("no video file: set VIDEO_PATH or DRIVE_FILE_ID")
    if os.environ.get("FETCH_ONLY", "").strip().lower() == "true":
        print("fetch only: stopping before upload; nothing was sent to YouTube")
        return

    result = upload(token, video_path)
    video_id = result.get("id")
    status = (result.get("status") or {}).get("privacyStatus")
    landed = (result.get("snippet") or {}).get("channelId")
    print("video id: %s" % video_id)
    print("privacy: %s" % status)
    print("channel: %s" % landed)
    if landed and landed != expected:
        sys.exit("upload landed on %s but %s was expected" % (landed, expected))
    if status != "private":
        sys.exit("upload is not private (%r); stop and check the channel" % status)
    if landed != expected:
        sys.exit("uploaded to %s, expected %s" % (landed, expected))
    print("ok: https://youtube.com/shorts/%s" % video_id)
    publish_at = (os.environ.get("PUBLISH_AT") or "").strip()
    if publish_at:
        try:
            from uploader.schedule_register import record as record_schedule
            record_schedule(video_id, os.environ.get("CHANNEL", ""), os.environ.get("TITLE", ""), publish_at,
                            "uploader/upload_private.py (upload + PUBLISH_AT)")
        except Exception as exc:  # the register must never break an upload
            print("register: WARN %s" % exc)


if __name__ == "__main__":
    main()
