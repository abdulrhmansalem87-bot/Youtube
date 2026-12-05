"""Read-only audit of one channel: every upload with state, dates, views, likes, size and duration.
Prints one VIDEO line per video (json) and DUPTITLE lines for titles that appear more than once."""
import json, os, urllib.parse, urllib.request
from collections import defaultdict

KEY = os.environ.get("AUDIT_KEY", "BW")
API = "https://www.googleapis.com/youtube/v3/"


def token():
    form = urllib.parse.urlencode({
        "client_id": os.environ["%s_YOUTUBE_CLIENT_ID" % KEY],
        "client_secret": os.environ["%s_YOUTUBE_CLIENT_SECRET" % KEY],
        "refresh_token": os.environ["%s_YOUTUBE_REFRESH_TOKEN" % KEY],
        "grant_type": "refresh_token"}).encode()
    r = urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form))
    return json.load(r)["access_token"]


def api(path, tok, **params):
    url = API + path + "?" + urllib.parse.urlencode(params)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})))


tok = token()
ch = api("channels", tok, part="id,snippet,contentDetails,statistics", mine="true")["items"][0]
print("CHANNEL", ch["id"], ch["snippet"]["title"])
print("CHANNELSTATS", json.dumps(ch.get("statistics", {}), ensure_ascii=False))
uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
ids, page = [], None
while True:
    p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
    if page:
        p["pageToken"] = page
    r = api("playlistItems", tok, **p)
    ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
    page = r.get("nextPageToken")
    if not page:
        break
print("TOTAL", len(ids))
rows = []
for i in range(0, len(ids), 50):
    r = api("videos", tok, part="snippet,status,statistics,fileDetails,contentDetails", id=",".join(ids[i:i + 50]))
    for v in r.get("items", []):
        s, st = v["snippet"], v["status"]
        rows.append({
            "id": v["id"],
            "title": s["title"],
            "privacy": st.get("privacyStatus"),
            "publishAt": st.get("publishAt"),
            "uploadStatus": st.get("uploadStatus"),
            "publishedAt": s.get("publishedAt"),
            "views": v.get("statistics", {}).get("viewCount"),
            "likes": v.get("statistics", {}).get("likeCount"),
            "comments": v.get("statistics", {}).get("commentCount"),
            "duration": v.get("contentDetails", {}).get("duration"),
            "size": (v.get("fileDetails") or {}).get("fileSize"),
            "madeForKids": st.get("selfDeclaredMadeForKids"),
        })
rows.sort(key=lambda r: (r["publishedAt"] or ""))
for r in rows:
    print("VIDEO", json.dumps(r, ensure_ascii=False))
d = defaultdict(list)
for r in rows:
    d[r["title"].strip()].append(r)
for t, g in d.items():
    if len(g) > 1:
        print("DUPTITLE", json.dumps(t, ensure_ascii=False), json.dumps(g, ensure_ascii=False))
