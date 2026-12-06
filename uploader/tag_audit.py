"""Tag audit across every channel token in this repo, plus a targeted tag restore.

Read-only by default: for each channel it prints the newest video's id, tag count and title.
With --set-channel/--set-video/--set-tags it reads that video's full snippet, sets its tags and
writes back every field the video already has (title, description, tags, categoryId and both
language fields), then re-reads to prove the title and description did not change.

nojoom's token comes from config/tokens/nojoom.enc (the repo's own consent flow, OAUTH client);
the other channels use their <PREFIX>_YOUTUBE_* secrets.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

FIELDS = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
PREFIXES = {
    "bytewatch": "BW_YOUTUBE",
    "cashcompass": "CASHCOMPASS_YOUTUBE",
    "craftbite": "CRAFTBITE_YOUTUBE",
    "focuslab": "FOCUSLAB_YOUTUBE",
    "specscope": "SPECSCOPE_YOUTUBE",
    "whyworks": "WHYWORKS_YOUTUBE",
}
TOKENS_DIR = Path(__file__).resolve().parent.parent / "config" / "tokens"


def refresh_from_file(channel):
    path = TOKENS_DIR / (channel + ".enc")
    if not path.exists():
        return None
    with tempfile.NamedTemporaryFile("w", delete=False) as out:
        tmp = out.name
    try:
        subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
             "-pass", "env:TOKEN_STORE_KEY", "-in", str(path), "-out", tmp],
            check=True, capture_output=True)
        return Path(tmp).read_text().strip() or None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def creds(channel):
    if channel == "nojoom":
        return (os.environ.get("OAUTH_CLIENT_ID", ""), os.environ.get("OAUTH_CLIENT_SECRET", ""),
                refresh_from_file("nojoom") or os.environ.get("YOUTUBE_REFRESH", ""))
    p = PREFIXES[channel]
    return (os.environ.get(p + "_CLIENT_ID", ""), os.environ.get(p + "_CLIENT_SECRET", ""),
            os.environ.get(p + "_REFRESH", ""))


def access_token(channel):
    cid, secret, refresh = creds(channel)
    if not (cid and secret and refresh):
        return None, "missing credentials"
    form = urllib.parse.urlencode({"client_id": cid, "client_secret": secret,
                                   "refresh_token": refresh, "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())["access_token"], None
    except urllib.error.HTTPError as e:
        return None, "token HTTP %s %s" % (e.code, e.read().decode()[:120])
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:120]


def call(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/" + path, data=data,
                                 method=method,
                                 headers={"Authorization": "Bearer " + token,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            err = json.loads(raw).get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            return e.code, {"msg": "%s %s" % (err.get("status", ""), reason)}
        except Exception:  # noqa: BLE001
            return e.code, {"msg": raw[:120]}


def newest_video(token):
    st, ch = call("channels?part=contentDetails,snippet&mine=true", token)
    if st != 200 or not ch.get("items"):
        return None, "channel HTTP %s" % st
    item = ch["items"][0]
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    st, pl = call("playlistItems?part=contentDetails&maxResults=1&playlistId=" + uploads, token)
    if st != 200 or not pl.get("items"):
        return None, "playlist HTTP %s" % st
    return pl["items"][0]["contentDetails"]["videoId"], item["snippet"].get("title", "")


def read_snippet(token, vid):
    st, v = call("videos?part=snippet&id=" + vid, token)
    if st != 200 or not v.get("items"):
        raise SystemExit("read failed for %s: HTTP %s" % (vid, st))
    return v["items"][0]["snippet"]


def audit():
    print("%-12s %-13s %-5s %s" % ("channel", "video", "tags", "title"))
    for name in ["nojoom"] + list(PREFIXES):
        token, err = access_token(name)
        if not token:
            print("%-12s %-13s %-5s %s" % (name, "-", "-", "NO TOKEN: " + str(err)))
            continue
        vid, ctitle = newest_video(token)
        if not vid:
            print("%-12s %-13s %-5s %s" % (name, "-", "-", ctitle))
            continue
        snip = read_snippet(token, vid)
        print("%-12s %-13s %-5d %s" % (name, vid, len(snip.get("tags") or []), snip.get("title", "")[:60]))


def set_tags(channel, vid, tags):
    token, err = access_token(channel)
    if not token:
        raise SystemExit("no token for %s: %s" % (channel, err))
    before = read_snippet(token, vid)
    body = {k: before[k] for k in FIELDS if k in before}
    body["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    st, res = call("videos?part=snippet", token, "PUT", {"id": vid, "snippet": body})
    print("update HTTP", st, res.get("msg", ""))
    after = read_snippet(token, vid)
    print("tags:", len(before.get("tags") or []), "->", len(after.get("tags") or []), after.get("tags"))
    print("title unchanged:", before.get("title") == after.get("title"),
          "| description unchanged:", before.get("description") == after.get("description"),
          "| categoryId:", after.get("categoryId"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set-channel")
    ap.add_argument("--set-video")
    ap.add_argument("--set-tags")
    a = ap.parse_args()
    if a.set_channel and a.set_video and a.set_tags:
        set_tags(a.set_channel, a.set_video, a.set_tags)
    else:
        audit()


if __name__ == "__main__":
    sys.exit(main())
