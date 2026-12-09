"""Set a custom thumbnail on the video this workflow just uploaded.

Runs after the upload step, in the same job, with the same credentials the workflow
already resolved into YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN.

It finds the video by exact title in the channel's own uploads playlist (so it does not
depend on the uploader printing a video id), then calls thumbnails.set with the image at
THUMBNAIL_PATH, then reads the video back and prints the thumbnail URL before and after.

Refuses to guess: no title match, more than one match, wrong channel, or a missing image
all stop the step with a clear error instead of picking something.

Scopes: thumbnails.set needs youtube.upload or youtube.force-ssl on the refresh token.
If the token lacks it the API answers 403 and this prints that reason.
"""
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3/"


def die(msg):
    print("::error::" + msg)
    sys.exit(1)


def post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def access_token():
    client_id = os.environ.get("YT_CLIENT_ID", "")
    client_secret = os.environ.get("YT_CLIENT_SECRET", "")
    refresh = os.environ.get("YT_REFRESH_TOKEN", "")
    if not (client_id and client_secret and refresh):
        die("YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN are empty; run this after the credentials step")
    out = post_form(TOKEN_URL, {"client_id": client_id, "client_secret": client_secret,
                                "refresh_token": refresh, "grant_type": "refresh_token"})
    token = out.get("access_token")
    if not token:
        die("no access_token in the refresh response: %s" % str(out)[:200])
    print("scope: %s" % out.get("scope", "(not reported)"))
    return token


def call(path, token, method="GET", body=None, raw=None, content_type="application/json"):
    url = API + path
    data = None
    headers = {"Authorization": "Bearer " + token}
    if raw is not None:
        data = raw
        headers["Content-Type"] = content_type
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            err = json.loads(text).get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            return e.code, {"msg": "%s %s" % (err.get("status", ""), reason), "raw": text[:400]}
        except Exception:  # noqa: BLE001
            return e.code, {"msg": text[:400]}


def main():
    title = os.environ.get("TITLE", "").strip()
    expected = os.environ.get("EXPECTED_CHANNEL_ID", "").strip()
    image_path = os.environ.get("THUMBNAIL_PATH", "").strip()
    video_id_env = os.environ.get("VIDEO_ID", "").strip()
    if not title and not video_id_env:
        die("TITLE is empty and VIDEO_ID is not set")
    if not image_path:
        die("THUMBNAIL_PATH is empty; nothing to set")
    if not os.path.exists(image_path):
        die("thumbnail file not found: %s" % image_path)
    mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
    if mime not in ("image/jpeg", "image/png"):
        die("thumbnail must be jpg or png, got %s" % mime)
    with open(image_path, "rb") as fh:
        image = fh.read()
    if len(image) > 2 * 1024 * 1024:
        die("thumbnail is %d bytes; YouTube's limit is 2 MB" % len(image))

    token = access_token()

    if video_id_env:
        # The upload step already printed this id from the videos.insert response, and
        # that response's channelId was checked against EXPECTED_CHANNEL_ID there. Using
        # it skips channels.list + playlistItems.list + videos.list: 3 units of the shared
        # 10,000-unit pool per video, for an id we already hold.
        vid = video_id_env
        before = {}
        print("video: %s (id from the upload step; no lookup)" % vid)
        print("thumbnail before: (not read; skipped to save pool units)")
    else:
        st, ch = call("channels?part=contentDetails,snippet&mine=true", token)
        if st != 200 or not ch.get("items"):
            die("cannot read own channel: HTTP %s %s" % (st, ch.get("msg", "")))
        me = ch["items"][0]
        channel_id = me["id"]
        if expected and channel_id != expected:
            die("token belongs to %s, expected %s; refusing" % (channel_id, expected))
        uploads = me["contentDetails"]["relatedPlaylists"]["uploads"]

        st, pl = call("playlistItems?part=contentDetails&maxResults=5&playlistId=" + uploads, token)
        if st != 200:
            die("cannot list uploads: HTTP %s %s" % (st, pl.get("msg", "")))
        ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        if not ids:
            die("no uploads on %s" % channel_id)

        st, vids = call("videos?part=snippet&id=" + ",".join(ids), token)
        if st != 200:
            die("cannot read recent videos: HTTP %s %s" % (st, vids.get("msg", "")))
        matches = [v for v in vids.get("items", []) if v["snippet"].get("title", "").strip() == title]
        if len(matches) != 1:
            titles = [v["snippet"].get("title", "") for v in vids.get("items", [])]
            die("expected exactly one recent video titled %r, found %d. Recent titles: %s"
                % (title, len(matches), titles))
        video = matches[0]
        vid = video["id"]
        before = (video["snippet"].get("thumbnails") or {})
        print("video: %s" % vid)
        print("thumbnail before: %s" % json.dumps({k: v.get("url") for k, v in before.items()}, ensure_ascii=False))

    st, res = call("thumbnails/set?videoId=" + vid, token, "POST", raw=image, content_type=mime)
    print("thumbnails.set HTTP %s %s" % (st, res.get("msg", "")))
    if st != 200:
        die("thumbnails.set failed: %s" % json.dumps(res, ensure_ascii=False)[:400])

    st, after_v = call("videos?part=snippet&id=" + vid, token)
    if st != 200:
        die("cannot read the video back: HTTP %s" % st)
    after = (after_v["items"][0]["snippet"].get("thumbnails") or {})
    print("thumbnail after: %s" % json.dumps({k: v.get("url") for k, v in after.items()}, ensure_ascii=False))
    if before:
        before_urls = {v.get("url") for v in before.values()}
        after_urls = {v.get("url") for v in after.values()}
        print("changed:", before_urls != after_urls)
    else:
        print("changed: (before not read)")


if __name__ == "__main__":
    main()
