"""Fill the missing details on the lane channels: tags, category and playlist membership.
Titles, descriptions, privacy and publishAt are never changed. DRY_RUN=true only reports."""
import json, os, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3/"
DRY = os.environ.get("DRY_RUN", "true").strip().lower() == "true"

# channel key, expected id, category, playlist title to use (created when the channel has none)
CHANNELS = [
    ("CRAFTBITE", "UCwNnH4H7Z7Hd3S_pSzmNHvw", "26", "مطبخ آمن"),
    ("SPECSCOPE", "UCAlm2UMRK0u4BFwCApV6MBA", "28", "مقابل"),
    ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "27", "أساسيات الفلوس"),
    ("FOCUSLAB", "UCl95NhcYMFCBpUFK0c1pdrA", "27", "تحدي تركيز"),
    ("WHYWORKS", "UCbv6yKBTDLA10tZucUWXXMA", "28", "لماذا يحدث ذلك؟"),
]

TAGS = {
    "NbgTI0GcU9w": ["سلامة الغذاء", "غسل اليدين", "مطبخ", "صحة", "توعية"],
    "AK6i3PWBuvM": ["سلامة الغذاء", "بقايا الأكل", "تخزين الطعام", "مطبخ", "توعية"],
    "PJhcNgbWFlI": ["سلامة الغذاء", "تسمم غذائي", "مطبخ", "نظافة", "توعية"],
    "pY0Cae1XsxU": ["شاشات", "زمن الاستجابة", "موبايل", "تقنية", "مواصفات"],
    "pgB7n-5lNJM": ["شاشات", "إل سي دي", "أو إل إي دي", "مقارنة", "تقنية"],
    "0_INnx0X_e8": ["تضخم", "اقتصاد", "تعليم مالي", "ادخار", "استثمار"],
    "5j8BlNMMxpc": ["فائدة مركبة", "قاعدة 72", "تعليم مالي", "استثمار", "ادخار"],
    "n6ZS51ahCiE": ["نوم", "تركيز", "صحة", "تطوير الذات", "توعية"],
    "fTWli2nGMk0": ["قاعدة 20 20 20", "صحة العين", "تعب العين", "شاشات", "تركيز"],
    "JsCvgVj2_ko": ["قوس قزح", "فيزياء", "علوم", "ضوء", "شرح علمي"],
    "sG5W7LyZ0IE": ["السماء الزرقاء", "فيزياء", "علوم", "ضوء", "شرح علمي"],
}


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
        return {"__error": "HTTP %s: %s" % (e.code, e.read().decode()[:200])}


for key, expected, cat, plname in CHANNELS:
    tok = token(key)
    ch = call(API + "channels?part=id,snippet,contentDetails&mine=true", tok)
    if "__error" in ch:
        print("ERR channel %s %s" % (key, ch["__error"]))
        continue
    c = ch["items"][0]
    if c["id"] != expected:
        print("ERR mismatch %s" % key)
        continue
    pl = call(API + "playlists?" + urllib.parse.urlencode({"part": "id,snippet", "mine": "true", "maxResults": 50}), tok)
    playlists = {p["snippet"]["title"]: p["id"] for p in pl.get("items", [])}
    pid = playlists.get(plname)
    if pid is None:
        if DRY:
            print("WOULDCREATE playlist %s %s" % (key, plname))
        else:
            made = call(API + "playlists?" + urllib.parse.urlencode({"part": "snippet,status"}), tok, method="POST",
                        body={"snippet": {"title": plname, "description": "فيديوهات القناة مرتبة"},
                              "status": {"privacyStatus": "public"}})
            if "__error" in made:
                print("ERR playlist %s %s" % (key, made["__error"]))
            else:
                pid = made["id"]
                print("CREATED playlist %s %s %s" % (key, plname, pid))
    in_pl = set()
    if pid:
        r = call(API + "playlistItems?" + urllib.parse.urlencode({"part": "contentDetails", "playlistId": pid, "maxResults": 50}), tok)
        in_pl = {i["contentDetails"]["videoId"] for i in r.get("items", [])}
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
            vid = v["id"]
            want_tags = TAGS.get(vid, [])
            need_cat = str(sn.get("categoryId")) != cat
            need_tags = want_tags and not sn.get("tags")
            need_pl = bool(pid) and vid not in in_pl
            if not (need_cat or need_tags or need_pl):
                print("OK %s %s nothing missing" % (key, vid))
                continue
            print("TODO %s %s cat %s->%s tags=%s playlist=%s title=%s" % (
                key, vid, sn.get("categoryId"), cat, "add" if need_tags else "present",
                "add" if need_pl else "present", sn["title"]))
            if DRY:
                continue
            if need_cat or need_tags:
                body_sn = {"title": sn["title"], "description": sn.get("description", ""), "categoryId": cat if need_cat else sn.get("categoryId")}
                if want_tags:
                    body_sn["tags"] = want_tags
                elif sn.get("tags"):
                    body_sn["tags"] = sn["tags"]
                resp = call(API + "videos?part=snippet", tok, method="PUT", body={"id": vid, "snippet": body_sn})
                if "__error" in resp:
                    print("ERR snippet %s %s %s" % (key, vid, resp["__error"]))
                else:
                    after = resp["snippet"]
                    print("SNIPPET %s %s cat=%s tags=%s title_kept=%s desc_kept=%s" % (
                        key, vid, after.get("categoryId"), json.dumps(after.get("tags", []), ensure_ascii=False),
                        after["title"] == sn["title"], after.get("description", "") == sn.get("description", "")))
            if need_pl:
                resp = call(API + "playlistItems?" + urllib.parse.urlencode({"part": "snippet"}), tok, method="POST",
                            body={"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}})
                if "__error" in resp:
                    print("ERR playlistitem %s %s %s" % (key, vid, resp["__error"]))
                else:
                    print("PLAYLISTED %s %s -> %s" % (key, vid, plname))
print("DONE dry=%s" % DRY)
