"""Inventory every video on the seven lane channels, read the audience setting and the comment
state, and clear made-for-kids except on Scribble Pals. Privacy and publishAt are preserved and
read back. DRY_RUN=true only reports."""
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
]
SKIP_FIX = {"SCRIBBLEPALS"}
DRY = os.environ.get("DRY_RUN", "true").strip().lower() == "true"


def token(key):
    i, s, r = (os.environ["CRED_%s_ID" % key], os.environ["CRED_%s_SECRET" % key],
               os.environ["CRED_%s_REFRESH" % key])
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


def comments_state(tok, vid):
    r = call(API + "commentThreads?" + urllib.parse.urlencode({"part": "id", "videoId": vid, "maxResults": 1}), tok)
    if "__error" in r:
        e = r["__error"]
        if "commentsDisabled" in e or "403" in e:
            return "closed"
        return "unknown"
    return "open"


vids_total = 0
fixed = 0
for key, expected in CHANNELS:
    try:
        tok = token(key)
    except Exception as e:
        print("ERR token %s %s" % (key, str(e)[:120]))
        continue
    ch = call(API + "channels?part=id,snippet,contentDetails&mine=true", tok)
    if "__error" in ch or not ch.get("items"):
        print("ERR channel %s %s" % (key, str(ch.get("__error"))[:150]))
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
        r = call(API + "videos?" + urllib.parse.urlencode({"part": "snippet,status,statistics", "id": ",".join(ids[i:i + 50])}), tok)
        for v in r.get("items", []):
            vids_total += 1
            st, sn = v["status"], v["snippet"]
            mfk, decl = st.get("madeForKids"), st.get("selfDeclaredMadeForKids")
            cs = comments_state(tok, v["id"])
            print("INV %s %s privacy=%s publishAt=%s published=%s mfk=%s decl=%s comments=%s views=%s title=%s" % (
                key, v["id"], st.get("privacyStatus"), st.get("publishAt"), sn.get("publishedAt"),
                mfk, decl, cs, v.get("statistics", {}).get("viewCount"), sn["title"]))
            if mfk is not True and decl is not True:
                continue
            if key in SKIP_FIX:
                print("SKIP %s %s scribble pals left as is" % (key, v["id"]))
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
            back = call(API + "videos?" + urllib.parse.urlencode({"part": "status", "id": v["id"]}), tok)["items"][0]["status"]
            cs2 = comments_state(tok, v["id"])
            ok = back.get("privacyStatus") == st.get("privacyStatus") and back.get("publishAt") == st.get("publishAt")
            print("FIXED %s %s old_mfk=%s new_decl=%s privacy=%s publishAt=%s state_preserved=%s comments_after=%s" % (
                key, v["id"], mfk, back.get("selfDeclaredMadeForKids"), back.get("privacyStatus"),
                back.get("publishAt"), ok, cs2))
            fixed += 1
print("SUMMARY videos=%d fixed=%d dry=%s" % (vids_total, fixed, DRY))
