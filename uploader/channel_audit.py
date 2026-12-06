"""Read-only audit of one channel's uploads.

Prints one line per PUBLIC video with: id, title, privacy, publishAt, status
label, description length, duration, views and upload time. Videos that are not
public yet (private / scheduled / unlisted) are reported as counts only - no id,
title, publish time or description - because this repository and its Actions
logs are public. Nothing is written back to YouTube.

Inputs (env):
  CHANNEL              channel key used to pick the credential set (default: bytewatch)
  EXPECTED_CHANNEL_ID  the UC... id the token must resolve to
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

CHANNEL = (os.environ.get("CHANNEL") or "bytewatch").strip().lower()
EXPECTED = (os.environ.get("EXPECTED_CHANNEL_ID") or "UC1mu2hpYay3zg8BrhcfPnOQ").strip()
KEY = CHANNEL.upper()


def get(url, token=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers)) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %s on %s: %s" % (e.code, url, e.read().decode()[:300]))


def access_token():
    form = urllib.parse.urlencode({
        "client_id": os.environ["CRED_%s_ID" % KEY],
        "client_secret": os.environ["CRED_%s_SECRET" % KEY],
        "refresh_token": os.environ["CRED_%s_REFRESH" % KEY],
        "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)) as r:
        return json.loads(r.read())["access_token"]


def status_label(privacy, publish_at):
    if privacy == "public":
        return "public"
    if privacy == "unlisted":
        return "unlisted"
    return "scheduled" if publish_at else "private"


tok = access_token()
chan = get("https://www.googleapis.com/youtube/v3/channels?part=contentDetails,statistics&mine=true", tok)
item = chan["items"][0]
if item["id"] != EXPECTED:
    sys.exit("channel mismatch: token is %s, expected %s" % (item["id"], EXPECTED))
uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
print("CHANNEL", item["id"], CHANNEL)
print("CHANNELSTATS", json.dumps(item.get("statistics", {})))

ids, page = [], None
while True:
    url = "https://www.googleapis.com/youtube/v3/playlistItems?part=contentDetails&maxResults=50&playlistId=" + uploads
    if page:
        url += "&pageToken=" + page
    res = get(url, tok)
    ids += [i["contentDetails"]["videoId"] for i in res.get("items", [])]
    page = res.get("nextPageToken")
    if not page:
        break
print("TOTAL", len(ids))
counts = {}
for start in range(0, len(ids), 50):
    chunk = ids[start:start + 50]
    res = get("https://www.googleapis.com/youtube/v3/videos?part=snippet,status,statistics,contentDetails&id=" + ",".join(chunk), tok)
    for v in res.get("items", []):
        snip, st = v["snippet"], v["status"]
        label = status_label(st.get("privacyStatus"), st.get("publishAt"))
        if label != "public":
            counts[label] = counts.get(label, 0) + 1
            continue
        print("VIDEO", json.dumps({
            "id": v["id"],
            "title": snip.get("title"),
            "privacy": st.get("privacyStatus"),
            "publishAt": st.get("publishAt"),
            "status": label,
            "descriptionLen": len(snip.get("description") or ""),
            "duration": v.get("contentDetails", {}).get("duration"),
            "views": v.get("statistics", {}).get("viewCount"),
            "uploadedAt": snip.get("publishedAt"),
        }, ensure_ascii=False))
print("NOT_PUBLIC", json.dumps(counts, sort_keys=True))
