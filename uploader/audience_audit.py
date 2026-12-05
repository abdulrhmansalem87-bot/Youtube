"""Read-only: print description, tags, category and playlist membership for every video on the lane channels."""
import json, os, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3/"
CHANNELS = [
    ("CRAFTBITE", "UCwNnH4H7Z7Hd3S_pSzmNHvw"),
    ("SPECSCOPE", "UCAlm2UMRK0u4BFwCApV6MBA"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ"),
    ("FOCUSLAB", "UCl95NhcYMFCBpUFK0c1pdrA"),
    ("WHYWORKS", "UCbv6yKBTDLA10tZucUWXXMA"),
]


def token(key):
    i, s, r = (os.environ["CRED_%s_ID" % key], os.environ["CRED_%s_SECRET" % key],
               os.environ["CRED_%s_REFRESH" % key])
    form = urllib.parse.urlencode({"client_id": i, "client_secret": s, "refresh_token": r,
                                   "grant_type": "refresh_token"}).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)))["access_token"]


def call(url, tok):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"__error": "HTTP %s: %s" % (e.code, e.read().decode()[:200])}


for key, expected in CHANNELS:
    tok = token(key)
    ch = call(API + "channels?part=id,snippet,contentDetails&mine=true", tok)
    if "__error" in ch:
        print("ERR channel %s %s" % (key, ch["__error"]))
        continue
    c = ch["items"][0]
    if c["id"] != expected:
        print("ERR mismatch %s" % key)
        continue
    # playlists and their contents
    pl = call(API + "playlists?" + urllib.parse.urlencode({"part": "id,snippet", "mine": "true", "maxResults": 50}), tok)
    playlists = {p["id"]: p["snippet"]["title"] for p in pl.get("items", [])}
    membership = {}
    for pid in playlists:
        page = None
        while True:
            q = {"part": "contentDetails", "playlistId": pid, "maxResults": 50}
            if page:
                q["pageToken"] = page
            r = call(API + "playlistItems?" + urllib.parse.urlencode(q), tok)
            for it in r.get("items", []):
                membership.setdefault(it["contentDetails"]["videoId"], []).append(playlists[pid])
            page = r.get("nextPageToken")
            if not page:
                break
    print("PLAYLISTS %s %s" % (key, json.dumps(list(playlists.values()), ensure_ascii=False)))
    uploads = c["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while True:
        q = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            q["pageToken"] = page
        r = call(API + "playlistItems?" + urllib.parse.urlencode(q), tok)
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    for i in range(0, len(ids), 50):
        r = call(API + "videos?" + urllib.parse.urlencode({"part": "snippet,status", "id": ",".join(ids[i:i + 50])}), tok)
        for v in r.get("items", []):
            sn = v["snippet"]
            print("DET %s %s cat=%s tags=%s inplaylists=%s title=%s" % (
                key, v["id"], sn.get("categoryId"), json.dumps(sn.get("tags", []), ensure_ascii=False),
                json.dumps(membership.get(v["id"], []), ensure_ascii=False), sn["title"]))
            print("DESC %s %s %s" % (key, v["id"], json.dumps(sn.get("description", ""), ensure_ascii=False)))
