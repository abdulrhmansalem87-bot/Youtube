"""Read-only per-video stats for one channel.

Prints one JSON line per PUBLIC upload only: id, title, privacy, publishAt,
status label, views, likes, comments, duration, publishedAt.
Anything not public yet (private / scheduled / unlisted) is reported as counts
only - no ids, titles or publish times - because the repo and its Actions logs
are public. Never writes to YouTube.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3"
CHANNELS = {
    "nojoom": ("UCVblnk8Gg2eWhB5-6KN-RZw", "NOJOOM"),
    "bytewatch": ("UC1mu2hpYay3zg8BrhcfPnOQ", "BW"),
    "cashcompass": ("UC92ypg2KR1jh7OuVWyKIRpQ", "CASHCOMPASS"),
}

def get(url, token=None, form=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    data = urllib.parse.urlencode(form).encode() if form else None
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers)) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %s on %s: %s" % (e.code, url.split("?")[0], e.read().decode()[:300]))

def token_for(prefix):
    parts = [os.environ.get(prefix + "_" + k, "").strip() for k in ("ID", "SECRET", "REFRESH")]
    if not all(parts):
        sys.exit("missing credentials for " + prefix)
    return get("https://oauth2.googleapis.com/token", form={
        "client_id": parts[0], "client_secret": parts[1], "refresh_token": parts[2],
        "grant_type": "refresh_token"})["access_token"]

channel = (os.environ.get("CHANNEL") or "").strip().lower()
expected, prefix = CHANNELS[channel]
if os.environ.get("EXPECTED_CHANNEL_ID") and os.environ["EXPECTED_CHANNEL_ID"].strip() != expected:
    sys.exit("expected id does not match " + channel)
tok = token_for(prefix)
mine = get(API + "/channels?part=id&mine=true", tok)
ids = [c["id"] for c in mine.get("items", [])]
if expected not in ids:
    sys.exit("token belongs to %s, expected %s" % (ids, expected))
playlist = "UU" + expected[2:]
items, page = [], ""
while True:
    url = API + "/playlistItems?part=snippet&maxResults=50&playlistId=" + playlist
    if page:
        url += "&pageToken=" + page
    res = get(url, tok)
    items.extend(res.get("items", []))
    page = res.get("nextPageToken") or ""
    if not page:
        break
vids = [(i["snippet"]["resourceId"]["videoId"], i["snippet"].get("publishedAt")) for i in items]
print("CHANNEL %s %s TOTAL %d" % (expected, channel, len(vids)))
counts = {}
for n in range(0, len(vids), 50):
    chunk = [v for v, _ in vids[n:n + 50]]
    res = get(API + "/videos?part=snippet,status,statistics,contentDetails&id=" + ",".join(chunk), tok)
    for v in res.get("items", []):
        st, snip, stats, cd = v["status"], v["snippet"], v.get("statistics", {}), v.get("contentDetails", {})
        privacy = st.get("privacyStatus")
        publish_at = st.get("publishAt")
        if privacy == "public":
            label = "public"
        elif publish_at:
            label = "scheduled"
        elif privacy == "unlisted":
            label = "unlisted"
        else:
            label = "private"
        if label != "public":
            counts[label] = counts.get(label, 0) + 1
            continue
        print("VIDEO " + json.dumps({
            "id": v["id"], "title": snip.get("title"), "privacy": privacy,
            "publishAt": publish_at, "status": label,
            "views": stats.get("viewCount", "0"), "likes": stats.get("likeCount", "0"),
            "comments": stats.get("commentCount", "0"), "duration": cd.get("duration"),
            "publishedAt": snip.get("publishedAt")}, ensure_ascii=False))
print("NOT_PUBLIC " + json.dumps(counts, sort_keys=True))
