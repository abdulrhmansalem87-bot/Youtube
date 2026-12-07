"""Set a custom thumbnail on ONE existing video, with the cover image coming from Drive.

Used by .github/workflows/set-thumbnail.yml. Reads YT_CLIENT_ID / YT_CLIENT_SECRET /
YT_REFRESH_TOKEN (resolved by the workflow), VIDEO_ID, EXPECTED_CHANNEL_ID and
IMAGE_DRIVE_ID from the environment. The Drive read uses the workflow's workload
identity (drive-video-reader@youtube-uploader-bot-505619).

Refuses to guess: a missing video, a video on another channel, a non-image file, or a
thumbnail url that does not change after the set all stop the step with an error.
Never touches title, description, privacy or publishAt.
"""
import os
import sys

import google.auth
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload


def need(key):
    value = os.environ.get(key, "").strip()
    if not value:
        sys.exit("::error::missing " + key)
    return value


def main():
    video_id = need("VIDEO_ID")
    expected = need("EXPECTED_CHANNEL_ID")
    image_id = need("IMAGE_DRIVE_ID")

    creds = Credentials(
        None,
        refresh_token=need("YT_REFRESH_TOKEN"),
        client_id=need("YT_CLIENT_ID"),
        client_secret=need("YT_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
    )
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)

    found = youtube.videos().list(part="snippet", id=video_id).execute()
    items = found.get("items") or []
    if not items:
        sys.exit("::error::video not found: " + video_id)
    snippet = items[0]["snippet"]
    if snippet.get("channelId") != expected:
        sys.exit("::error::video is on %s, expected %s" % (snippet.get("channelId"), expected))
    before = ((snippet.get("thumbnails") or {}).get("high") or {}).get("url")
    print("video: %s | channel: %s | title: %s" % (video_id, snippet.get("channelId"), snippet.get("title")))
    print("thumb before: %s" % before)

    drive_creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/drive.readonly"])
    drive = build("drive", "v3", credentials=drive_creds, cache_discovery=False)
    meta = drive.files().get(fileId=image_id, fields="name,mimeType,size").execute()
    mime = str(meta.get("mimeType", ""))
    print("image: %s (%s, %s bytes)" % (meta.get("name"), mime, meta.get("size")))
    if not mime.startswith("image/"):
        sys.exit("::error::not an image: %r" % mime)
    path = "/tmp/cover.png" if "png" in mime else "/tmp/cover.jpg"
    with open(path, "wb") as handle:
        handle.write(drive.files().get_media(fileId=image_id).execute())
    print("downloaded %s bytes" % os.path.getsize(path))

    youtube.thumbnails().set(
        videoId=video_id,
        media_body=MediaFileUpload(path, mimetype=mime, resumable=False),
    ).execute()

    again = youtube.videos().list(part="snippet", id=video_id).execute()
    after = (((again.get("items") or [{}])[0].get("snippet") or {}).get("thumbnails") or {}).get("high", {}).get("url")
    print("thumb after: %s" % after)
    if after == before:
        sys.exit("::error::thumbnail url unchanged after set")
    print("OK")


if __name__ == "__main__":
    main()
