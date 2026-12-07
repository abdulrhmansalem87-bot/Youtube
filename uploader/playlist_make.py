"""List, create and fill one playlist per channel.

Env:
  CHANNEL_PREFIX  GARAGESENSE | BW | ... or ALL (ALL is allowed for MODE=list only)
  MODE            list | create | fill
  PLAYLIST_TITLE  exact title to create / to fill
  DRY_RUN         "1" prints the plan, "0" writes
  MAX_ADD         how many videos one fill run may add (default 50)

Reads CRED_<PREFIX>_ID / _SECRET / _REFRESH from the environment, the same names
every other workflow in this repo uses.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"
PREFIXES = ["YOUTUBE", "BW", "CRAFTBITE", "SPECSCOPE", "CASHCOMPASS", "FOCUSLAB",
            "WHYWORKS", "GARAGESENSE", "SCRIBBLEPALS"]
LABEL = {"YOUTUBE": "نجوم", "BW": "ByteWatch", "CRAFTBITE": "CraftBite",
         "SPECSCOPE": "SpecScope", "CASHCOMPASS": "CashCompass", "FOCUSLAB": "FocusLab",
         "WHYWORKS": "WhyWorks", "GARAGESENSE": "GarageSense", "SCRIBBLEPALS": "Scribble Pals"}


def api(path, tok, method="GET", body=None, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Authorization": "Bearer " + tok,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %s on %s: %s" % (e.code, path, e.read().decode()[:300]))


def token(prefix):
    get = lambda k: (os.environ.get("CRED_%s_%s" % (prefix, k)) or "").strip()
    cid, sec, ref = get("ID"), get("SECRET"), get("REFRESH")
    if not (cid and sec and ref):
        # the <PREFIX>_YOUTUBE_* names the rest of the workflows in this repo use
        alt = lambda k: (os.environ.get("%s_YOUTUBE_%s" % (prefix, k)) or "").strip()
        cid, sec = alt("CLIENT_ID"), alt("CLIENT_SECRET")
        ref = alt("REFRESH_TOKEN") or alt("REFRESH")
    if prefix == "YOUTUBE" and os.environ.get("OAUTH_CLIENT_ID"):
        # نجوم's stored token is bound to the OAUTH_* client, not the YOUTUBE_* one
        cid, sec = os.environ["OAUTH_CLIENT_ID"], os.environ.get("OAUTH_CLIENT_SECRET", "")
    if not (cid and sec and ref):
        raise RuntimeError("no credentials in the environment for %s" % prefix)
    form = urllib.parse.urlencode({
        "client_id": cid, "client_secret": sec,
        "refresh_token": ref, "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form), timeout=60) as r:
        return json.loads(r.read())["access_token"]


def my_playlists(tok):
    out, page = [], None
    while True:
        p = {"part": "snippet,contentDetails", "mine": "true", "maxResults": 50}
        if page:
            p["pageToken"] = page
        body = api("/playlists", tok, params=p)
        for it in body.get("items", []):
            out.append({"id": it["id"], "title": it["snippet"]["title"],
                        "count": (it.get("contentDetails") or {}).get("itemCount", 0)})
        page = body.get("nextPageToken")
        if not page:
            return out


def uploads(tok):
    ch = api("/channels", tok, params={"part": "contentDetails", "mine": "true"})["items"][0]
    up = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, page = [], None
    while True:
        p = {"part": "contentDetails", "playlistId": up, "maxResults": 50}
        if page:
            p["pageToken"] = page
        body = api("/playlistItems", tok, params=p)
        ids += [i["contentDetails"]["videoId"] for i in body.get("items", [])]
        page = body.get("nextPageToken")
        if not page:
            return ids


def statuses(tok, ids):
    out = {}
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        body = api("/videos", tok, params={"part": "status", "id": ",".join(chunk)})
        for v in body.get("items", []):
            out[v["id"]] = v["status"]
    return out


def playlist_ids(tok, pl):
    ids, page = [], None
    while True:
        p = {"part": "contentDetails", "playlistId": pl, "maxResults": 50}
        if page:
            p["pageToken"] = page
        body = api("/playlistItems", tok, params=p)
        ids += [i["contentDetails"]["videoId"] for i in body.get("items", [])]
        page = body.get("nextPageToken")
        if not page:
            return ids


def do_list(prefix, tok):
    pls = my_playlists(tok)
    print("%-14s %-22s playlists=%d" % (prefix, LABEL.get(prefix, prefix), len(pls)))
    for p in pls:
        print("    %-40s id=%s items=%s" % (p["title"][:40], p["id"], p["count"]))
    return [{"prefix": prefix, "label": LABEL.get(prefix, prefix), "playlists": pls}]


def do_create(prefix, tok, title, dry):
    pls = my_playlists(tok)
    same = [p for p in pls if p["title"].strip() == title.strip()]
    if same:
        print("EXISTS", prefix, "playlist", title, "id=" + same[0]["id"])
        return
    if dry:
        print("PLAN  create playlist", title, "on", prefix)
        return
    body = {"snippet": {"title": title, "description": title},
            "status": {"privacyStatus": "public"}}
    new = api("/playlists", tok, "POST", body, params={"part": "snippet,status"})
    print("CREATED", prefix, "playlist", title, "id=" + new["id"])


def do_fill(prefix, tok, title, dry, max_add):
    pls = [p for p in my_playlists(tok) if p["title"].strip() == title.strip()]
    if not pls:
        sys.exit("no playlist titled %r on %s (run MODE=create first)" % (title, prefix))
    pl = pls[0]
    have = set(playlist_ids(tok, pl["id"]))
    ups = uploads(tok)
    st = statuses(tok, [u for u in ups if u not in have])
    add = [u for u in ups if u not in have
           and (st.get(u, {}).get("privacyStatus") in ("public", "unlisted") or st.get(u, {}).get("publishAt"))]
    print("%s playlist=%s id=%s already=%d channel_videos=%d to_add=%d" % (
        prefix, title, pl["id"], len(have), len(ups), len(add)))
    if dry:
        print("PLAN  add", len(add), "videos (dry run)")
        return
    added = 0
    for vid in add[:max_add]:
        api("/playlistItems", tok, "POST", {"snippet": {"playlistId": pl["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}},
            params={"part": "snippet"})
        added += 1
    print("ADDED", prefix, added, "left", max(0, len(add) - added))


def comments_state(tok, vid):
    """ok / disabled / other:<code> for one video's comment threads."""
    try:
        api("/commentThreads", tok, params={"part": "id", "videoId": vid, "maxResults": 1})
        return "ok"
    except SystemExit:
        return "disabled"


def comments_state_soft(tok, vid):
    url = API + "/commentThreads?" + urllib.parse.urlencode({"part": "id", "videoId": vid, "maxResults": 1})
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
        return "ok"
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        if "commentsDisabled" in body:
            return "disabled"
        return "http%s" % e.code


def collect_desc(prefix, tok):
    """id, title, privacy and the full description of every video on the channel."""
    ups = uploads(tok)
    out = []
    for i in range(0, len(ups), 50):
        body = api("/videos", tok, params={"part": "snippet,status", "id": ",".join(ups[i:i + 50])})
        for v in body.get("items", []):
            out.append({"id": v["id"], "title": v["snippet"]["title"],
                        "privacy": v["status"].get("privacyStatus"),
                        "publishAt": v["status"].get("publishAt"),
                        "description": v["snippet"].get("description", "")})
    for r in out:
        print("%s %-9s %s" % (r["id"], r["privacy"], r["title"][:50]))
    return out


def collect_status(prefix, tok):
    ch = api("/channels", tok, params={"part": "snippet,status", "mine": "true"})["items"][0]
    st = ch.get("status") or {}
    ups = uploads(tok)
    newest = ups[:3]
    comments = [{"video": v, "state": comments_state_soft(tok, v)} for v in newest]
    row = {"prefix": prefix, "label": LABEL.get(prefix, prefix), "channel_id": ch["id"],
           "title": ch["snippet"]["title"],
           "channel_madeForKids": st.get("madeForKids"),
           "channel_selfDeclaredMadeForKids": st.get("selfDeclaredMadeForKids"),
           "videos": len(ups), "comments_newest3": comments}
    print("%-13s %-14s id=%s channel_madeForKids=%s channel_selfDeclared=%s videos=%d comments=%s" % (
        prefix, ch["snippet"]["title"][:14], ch["id"], st.get("madeForKids"),
        st.get("selfDeclaredMadeForKids"), len(ups),
        ", ".join("%s=%s" % (c["video"], c["state"]) for c in comments)))
    return [row]


STATE = "uploader/state/playlists.json"


def save_state(rows):
    import datetime
    path = STATE
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "rows": rows}, f, ensure_ascii=False, indent=1)
    print("state written:", path, "rows", len(rows))


def fill_all(prefix, tok, dry, max_add):
    """Fill the channel's single existing playlist with its public and scheduled videos."""
    pls = my_playlists(tok)
    if len(pls) != 1:
        print("%s: %d playlists, skipped (needs exactly one)" % (prefix, len(pls)))
        return [{"prefix": prefix, "label": LABEL.get(prefix, prefix), "playlists": pls, "added": 0, "skipped": True}]
    pl = pls[0]
    have = set(playlist_ids(tok, pl["id"]))
    ups = uploads(tok)
    missing = [u for u in ups if u not in have]
    st = statuses(tok, missing)
    add = [u for u in missing
           if st.get(u, {}).get("privacyStatus") in ("public", "unlisted") or st.get(u, {}).get("publishAt")]
    print("%s playlist=%s already=%d channel=%d to_add=%d" % (prefix, pl["title"], len(have), len(ups), len(add)))
    added = 0
    if not dry:
        for vid in add[:max_add]:
            api("/playlistItems", tok, "POST",
                {"snippet": {"playlistId": pl["id"], "resourceId": {"kind": "youtube#video", "videoId": vid}}},
                params={"part": "snippet"})
            added += 1
    return [{"prefix": prefix, "label": LABEL.get(prefix, prefix), "playlist": pl["title"],
             "playlist_id": pl["id"], "before": len(have), "added": added, "planned": len(add)}]


def main():
    mode = (os.environ.get("MODE") or "list").strip().lower()
    prefix = (os.environ.get("CHANNEL_PREFIX") or "").strip().upper()
    if prefix.endswith("_YOUTUBE"):
        prefix = prefix[: -len("_YOUTUBE")]
    title = (os.environ.get("PLAYLIST_TITLE") or "").strip()
    dry = (os.environ.get("DRY_RUN", "1").strip() or "1") != "0"
    max_add = int((os.environ.get("MAX_ADD") or "50").strip() or "50")
    if not prefix:
        sys.exit("CHANNEL_PREFIX is required")
    targets = PREFIXES if prefix == "ALL" else [prefix]
    if prefix == "ALL" and mode not in ("list", "status", "desc", "fill_all"):
        sys.exit("CHANNEL_PREFIX=ALL is only for MODE=list")
    if mode in ("create", "fill") and not title:
        sys.exit("PLAYLIST_TITLE is required for MODE=%s" % mode)
    rows = []
    for p in targets:
        try:
            tok = token(p)
        except Exception as exc:  # noqa: BLE001 - one dead token must not stop the others
            print("FAILED %s: token %s" % (p, str(exc)[:120]))
            rows.append({"prefix": p, "label": LABEL.get(p, p), "error": "token: " + str(exc)[:150]})
            if mode in ("status", "desc", "list", "fill_all"):
                save_state(rows)
            continue
        try:
            rows += do_channel(mode, p, tok, title, dry, max_add)
        except SystemExit as exc:  # a channel that dies must not lose the others
            print("FAILED %s: %s" % (p, exc))
            rows.append({"prefix": p, "label": LABEL.get(p, p), "error": str(exc)[:200]})
        if mode in ("status", "desc", "list", "fill_all"):
            save_state(rows)
    if mode in ("status", "desc", "list", "fill_all"):
        save_state(rows)


def do_channel(mode, p, tok, title, dry, max_add):
    rows = []
    if True:
        if mode == "status":
            rows += collect_status(p, tok)
        elif mode == "desc":
            rows += collect_desc(p, tok)
        elif mode == "list":
            rows += do_list(p, tok)
        elif mode == "create":
            do_create(p, tok, title, dry)
        elif mode == "fill_all":
            rows += fill_all(p, tok, dry, max_add)
        elif mode == "fill":
            do_fill(p, tok, title, dry, max_add)
        else:
            sys.exit("MODE must be list, status, desc, create, fill or fill_all")
    return rows


main()
