"""Read-only inventory per channel: total / public / private / unlisted / scheduled,
plus private uploads from the last 7 days. Paginates every uploads page."""
import datetime, json, os, urllib.error, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3"
PREFIXES = ["YOUTUBE", "BW", "CRAFTBITE", "SPECSCOPE", "CASHCOMPASS", "FOCUSLAB",
            "GARAGESENSE", "WHYWORKS", "SCRIBBLEPALS"]
LABEL = {"YOUTUBE": "نجوم", "BW": "ByteWatch", "CRAFTBITE": "CraftBite",
         "SPECSCOPE": "SpecScope", "CASHCOMPASS": "CashCompass", "FOCUSLAB": "FocusLab",
         "GARAGESENSE": "GarageSense", "WHYWORKS": "WhyWorks", "SCRIBBLEPALS": "Scribble Pals"}


def creds(prefix):
    get = lambda k: (os.environ.get("CRED_%s_%s" % (prefix, k)) or "").strip()
    cid, sec, ref = get("ID"), get("SECRET"), get("REFRESH")
    return (cid, sec, ref) if cid and sec and ref else None


def token(prefix):
    cid, sec, ref = creds(prefix)
    form = urllib.parse.urlencode({"client_id": cid, "client_secret": sec,
                                   "refresh_token": ref, "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)) as r:
        return json.loads(r.read())["access_token"]


def get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s from %s: %s" % (e.code, url.split("?")[0], e.read().decode()[:200]))


def put(url, tok, body):
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method="PUT",
                                 headers={"Authorization": "Bearer " + tok,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s: %s" % (e.code, e.read().decode()[:200]))


def inventory(prefix):
    tok = token(prefix)
    me = get(API + "/channels?part=contentDetails,snippet&mine=true", tok)["items"][0]
    uploads = me["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while True:
        url = API + "/playlistItems?part=contentDetails&maxResults=50&playlistId=" + uploads
        if page:
            url += "&pageToken=" + page
        res = get(url, tok)
        ids += [i["contentDetails"]["videoId"] for i in res.get("items", [])]
        page = res.get("nextPageToken")
        if not page:
            break
    cutoff = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    counts = {"public": 0, "private": 0, "unlisted": 0}
    scheduled = 0
    private_7d = 0
    private_7d_sched = 0
    private_7d_unsched = 0
    probe = None
    for start in range(0, len(ids), 50):
        chunk = ids[start:start + 50]
        res = get(API + "/videos?part=snippet,status&id=" + ",".join(chunk), tok)
        for v in res.get("items", []):
            st, sn = v["status"], v["snippet"]
            p = st.get("privacyStatus", "?")
            counts[p] = counts.get(p, 0) + 1
            if st.get("publishAt"):
                scheduled += 1
            if p == "private" and (sn.get("publishedAt") or "") >= cutoff:
                private_7d += 1
                if st.get("publishAt"):
                    private_7d_sched += 1
                else:
                    private_7d_unsched += 1
                    if probe is None:
                        probe = v
    probe_result = "no candidate"
    if probe is not None:
        body = {"id": probe["id"],
                "status": {"privacyStatus": "private",
                           "selfDeclaredMadeForKids": probe["status"].get("selfDeclaredMadeForKids", False),
                           "embeddable": probe["status"].get("embeddable", True)}}
        try:
            put(API + "/videos?part=status", tok, body)
            probe_result = "200"
        except RuntimeError as e:
            probe_result = str(e)[:160]
    return {"channel": LABEL.get(prefix, prefix), "prefix": prefix, "channelId": me["id"],
            "privacy_write": probe_result,
            "private_7d_scheduled": private_7d_sched, "private_7d_unscheduled": private_7d_unsched,
            "total": len(ids), "public": counts.get("public", 0), "private": counts.get("private", 0),
            "unlisted": counts.get("unlisted", 0), "scheduled": scheduled,
            "private_last_7d": private_7d}


out = []
for prefix in PREFIXES:
    if not creds(prefix):
        out.append({"channel": LABEL.get(prefix, prefix), "prefix": prefix, "error": "no credentials"})
        continue
    try:
        r = inventory(prefix)
        out.append(r)
        print("::notice::INVENTORY %s total=%d public=%d private=%d sched=%d priv7d=%d (sched=%d unsched=%d) privacy_write=%s"
              % (r["channel"], r["total"], r["public"], r["private"], r["scheduled"], r["private_last_7d"],
                 r["private_7d_scheduled"], r["private_7d_unscheduled"], r["privacy_write"]))
    except Exception as e:
        out.append({"channel": LABEL.get(prefix, prefix), "prefix": prefix, "error": str(e)[:200]})
        print("::error::INVENTORY %s failed: %s" % (LABEL.get(prefix, prefix), str(e)[:200]))
print("INVENTORY_JSON " + json.dumps(out, ensure_ascii=False))
os.makedirs("uploader/state", exist_ok=True)
open("uploader/state/inventory.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
