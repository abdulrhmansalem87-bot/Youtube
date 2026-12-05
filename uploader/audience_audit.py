"""Audit the audience setting on every video of the wired channels, and fix made-for-kids
except on Scribble Pals. DRY_RUN=true only reports. Privacy, publishAt and the other status
fields are preserved and read back after every change."""
import json, os, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3/"
CHANNELS = [
    ("CRAFTBITE", "UCwNnH4H7Z7Hd3S_pSzmNHvw"),
    ("SPECSCOPE", "UCAlm2UMRK0u4BFwCApV6MBA"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ"),
    ("FOCUSLAB", "UCl95NhcYMFCBpUFK0c1pdrA"),
    ("GARAGESENSE", "UCF25Ed2ke-I5MjZxmAArPiA"),
    ("WHYWORKS", "UCbv6yKBTDLA10tZucUWXXMA"),
    ("SCRIBBLEPALS", "UCU5Zws0aPi-WxxVCQKLVYHw"),
    ("BW", "UC1mu2hpYay3zg8BrhcfPnOQ"),
]
SKIP_FIX = {"SCRIBBLEPALS"}
DRY = os.environ.get("DRY_RUN", "false").strip().lower() == "true"


def creds(key):
    if key == "BW":
        return (os.environ["BW_YOUTUBE_CLIENT_ID"], os.environ["BW_YOUTUBE_CLIENT_SECRET"],
                os.environ["BW_YOUTUBE_REFRESH_TOKEN"])
    return (os.environ["CRED_%s_ID" % key], os.environ["CRED_%s_SECRET" % key],
            os.environ["CRED_%s_REFRESH" % key])


def token(key):
    i, s, r = creds(key)
    form = urllib.parse.urlencode({"client_id": i, "client_secret": s, "refresh_token": r,
                                   "grant_type": "refresh_token"}).encode()
    return json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)))["access_token"]


def call(url, tok, method="GET", body=None):
    h = {"Authorization": "Bearer " + tok}
    d = None
    if body is not None:
        d = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=d, headers=h, method=method)) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"__error": "HTTP %s: %s" % (e.code, e.read().decode()[:300])}


fixed = 0
seen = 0
for key, expected in CHANNELS:
    try:
        tok = token(key)
    except Exception as e:
        print("ERR token %s %s" % (key, e))
        continue
    ch = call(API + "channels?part=id,snippet,contentDetails&mine=true", tok)
    if "__error" in ch or not ch.get("items"):
        print("ERR channel %s %s" % (key, ch.get("__error")))
        continue
    c = ch["items"][0]
    if c["id"] != expected:
        print("ERR channel mismatch %s token=%s expected=%s" % (key, c["id"], expected))
        continue
    print("CHANNEL %s %s" % (key, c["snippet"]["title"]))
    uploads = c["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while True:
        p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if page:
            p["pageToken"] = page
        r = call(API + "playlistItems?" + urllib.parse.urlencode(p), tok)
        ids += [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        page = r.get("nextPageToken")
        if not page:
            break
    for i in range(0, len(ids), 50):
        r = call(API + "videos?" + urllib.parse.urlencode({"part": "snippet,status", "id": ",".join(ids[i:i + 50])}), tok)
        for v in r.get("items", []):
            seen += 1
            st, sn = v["status"], v["snippet"]
            mfk = st.get("madeForKids")
            decl = st.get("selfDeclaredMadeForKids")
            print("AUDIT %s %s mfk=%s decl=%s privacy=%s publishAt=%s title=%s" % (
                key, v["id"], mfk, decl, st.get("privacyStatus"), st.get("publishAt"), sn["title"]))
            if mfk is not True and decl is not True:
                continue
            if key in SKIP_FIX:
                print("SKIP %s %s (Scribble Pals left as is)" % (key, v["id"]))
                continue
            if DRY:
                print("WOULDFIX %s %s" % (key, v["id"]))
                continue
            status = {k: st[k] for k in ("embeddable", "license", "publicStatsViewable", "privacyStatus") if k in st}
            if st.get("publishAt"):
                status["publishAt"] = st["publishAt"]
            status["selfDeclaredMadeForKids"] = False
            resp = call(API + "videos?part=status", tok, method="PUT", body={"id": v["id"], "status": status})
            if "__error" in resp:
                print("ERR fix %s %s %s" % (key, v["id"], resp["__error"]))
                continue
            back = call(API + "videos?" + urllib.parse.urlencode({"part": "status", "id": v["id"]}), tok)
            b = back["items"][0]["status"]
            ok = (b.get("privacyStatus") == st.get("privacyStatus") and b.get("publishAt") == st.get("publishAt"))
            print("FIXED %s %s mfk=%s decl=%s privacy=%s publishAt=%s state_preserved=%s" % (
                key, v["id"], b.get("madeForKids"), b.get("selfDeclaredMadeForKids"),
                b.get("privacyStatus"), b.get("publishAt"), ok))
            fixed += 1
print("SUMMARY seen=%d fixed=%d dry=%s" % (seen, fixed, DRY))
