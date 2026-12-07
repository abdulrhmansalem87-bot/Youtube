"""Read-only audit of every video on every channel that has a token.

GET requests only. Never edits, uploads, schedules or deletes anything.

For each video it records flags:
  title_latin_digits   the title uses 0-9 instead of Arabic-Indic digits
  title_lam_digit      the title has "لـ" followed by a digit (must read "إلى")
  title_too_long       title longer than 95 characters
  title_too_short      title shorter than 10 characters
  title_no_question    no "؟" in the title (the house template asks a question)
  title_hash           a "#" in the title
  title_space          double space, or leading/trailing space
  desc_empty           description is empty
  desc_short           description shorter than 200 characters
  no_tags              no tags at all
  thumb_no_maxres      the API exposes no maxres thumbnail (proxy for a missing
                       custom thumbnail; YouTube does not report custom thumbs)
  comments_disabled    comments are turned off
  made_for_kids        marked as made for kids
  private              privacyStatus is private
  unlisted             privacyStatus is unlisted
  not_in_playlist      not in any of the channel's playlists (skipped when the
                       channel has no playlists of its own)

Result: uploader/state/audit_all.json plus a printed summary.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://www.googleapis.com/youtube/v3"
CHANNELS = [
    ("YOUTUBE", "نجوم"),
    ("BW", "ByteWatch"),
    ("CASHCOMPASS", "CashCompass"),
    ("CRAFTBITE", "CraftBite"),
    ("SPECSCOPE", "SpecScope"),
    ("FOCUSLAB", "FocusLab"),
    ("WHYWORKS", "WhyWorks"),
    ("GARAGESENSE", "GarageSense"),
    ("SCRIBBLEPALS", "Scribble Pals"),
]
MAX_VIDEOS = int(os.environ.get("MAX_VIDEOS", "500"))
ARABIC = re.compile(r"[\u0621-\u064A]")
LATIN_DIGITS = re.compile(r"[0-9]")
LAM_DIGIT = re.compile(r"لـ\s*[0-9\u0660-\u0669]")


def creds(prefix):
    cid = os.environ.get("CRED_%s_ID" % prefix, "")
    sec = os.environ.get("CRED_%s_SECRET" % prefix, "")
    ref = os.environ.get("CRED_%s_REFRESH" % prefix, "") or os.environ.get("CRED_%s_REFRESH_ALT" % prefix, "")
    if not (cid and sec and ref):
        return None
    return cid, sec, ref


def token(prefix):
    c = creds(prefix)
    if not c:
        raise RuntimeError("no credentials for prefix " + prefix)
    cid, sec, ref = c
    form = urllib.parse.urlencode(
        {"client_id": cid, "client_secret": sec, "refresh_token": ref, "grant_type": "refresh_token"}
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def get(path, params, tok):
    """(status, body). Never raises on an HTTP error."""
    url = API + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return 200, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"raw": raw[:200]}
    except Exception as e:  # noqa: BLE001
        return 0, {"raw": str(e)[:200]}


def upload_ids(tok, uploads_playlist):
    ids, page = [], None
    while len(ids) < MAX_VIDEOS:
        p = {"part": "contentDetails", "maxResults": 50, "playlistId": uploads_playlist}
        if page:
            p["pageToken"] = page
        st, body = get("/playlistItems", p, tok)
        if st != 200:
            raise RuntimeError("playlistItems HTTP %s: %s" % (st, json.dumps(body)[:200]))
        ids += [i["contentDetails"]["videoId"] for i in body.get("items", [])]
        page = body.get("nextPageToken")
        if not page:
            break
    return ids[:MAX_VIDEOS]


def videos(tok, ids):
    out = []
    for i in range(0, len(ids), 50):
        st, body = get("/videos", {"part": "snippet,status,contentDetails", "id": ",".join(ids[i:i + 50]),
                                   "maxResults": 50}, tok)
        if st != 200:
            raise RuntimeError("videos HTTP %s: %s" % (st, json.dumps(body)[:200]))
        out += body.get("items", [])
    return out


def playlist_video_ids(tok):
    """(playlist_count, set of video ids that sit in at least one playlist)."""
    st, body = get("/playlists", {"part": "id", "mine": "true", "maxResults": 50}, tok)
    if st != 200:
        return 0, set()
    playlists = [p["id"] for p in body.get("items", [])]
    ids = set()
    for pl in playlists:
        page = None
        while True:
            p = {"part": "contentDetails", "maxResults": 50, "playlistId": pl}
            if page:
                p["pageToken"] = page
            st2, b2 = get("/playlistItems", p, tok)
            if st2 != 200:
                break
            ids |= {i["contentDetails"]["videoId"] for i in b2.get("items", [])}
            page = b2.get("nextPageToken")
            if not page:
                break
    return len(playlists), ids


def comments_disabled(tok, vid):
    """True / False / None (unknown)."""
    st, body = get("/commentThreads", {"part": "id", "videoId": vid, "maxResults": 1}, tok)
    if st == 200:
        return False
    if st == 403:
        err = json.dumps(body)
        if "commentsDisabled" in err:
            return True
    return None


def flags_for(v, in_playlists, has_playlists):
    sn = v.get("snippet") or {}
    stt = v.get("status") or {}
    th = sn.get("thumbnails") or {}
    title = sn.get("title") or ""
    desc = sn.get("description") or ""
    f = []
    if LATIN_DIGITS.search(title):
        f.append("title_latin_digits")
    if LAM_DIGIT.search(title):
        f.append("title_lam_digit")
    if len(title) > 95:
        f.append("title_too_long")
    if len(title) < 10:
        f.append("title_too_short")
    if "؟" not in title:
        f.append("title_no_question")
    if "#" in title:
        f.append("title_hash")
    if "  " in title or title != title.strip():
        f.append("title_space")
    if not desc.strip():
        f.append("desc_empty")
    elif len(desc) < 200:
        f.append("desc_short")
    if not sn.get("tags"):
        f.append("no_tags")
    if "maxres" not in th:
        f.append("thumb_no_maxres")
    if stt.get("madeForKids"):
        f.append("made_for_kids")
    if stt.get("privacyStatus") == "private":
        f.append("private")
    if stt.get("privacyStatus") == "unlisted":
        f.append("unlisted")
    if has_playlists and v.get("id") not in in_playlists:
        f.append("not_in_playlist")
    return f


def main():
    out = {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "channels": [], "summary": {}, "errors": []}
    for prefix, name in CHANNELS:
        rec = {"prefix": prefix, "channel": name, "videos": []}
        try:
            tok = token(prefix)
            st, body = get("/channels", {"part": "snippet,contentDetails", "mine": "true"}, tok)
            if st != 200 or not body.get("items"):
                raise RuntimeError("channels HTTP %s: %s" % (st, json.dumps(body)[:200]))
            ch = body["items"][0]
            rec["channelId"] = ch["id"]
            rec["channelTitle"] = ch["snippet"]["title"]
            uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
            ids = upload_ids(tok, uploads)
            items = videos(tok, ids)
            n_pl, in_pl = playlist_video_ids(tok)
            rec["playlists"] = n_pl
            for v in items:
                sn = v.get("snippet") or {}
                stt = v.get("status") or {}
                fl = flags_for(v, in_pl, n_pl > 0)
                cd = comments_disabled(tok, v["id"])
                if cd is True:
                    fl.append("comments_disabled")
                rec["videos"].append({
                    "id": v["id"],
                    "title": sn.get("title") or "",
                    "privacy": stt.get("privacyStatus"),
                    "publishAt": stt.get("publishAt"),
                    "publishedAt": sn.get("publishedAt"),
                    "desc_len": len(sn.get("description") or ""),
                    "tags": len(sn.get("tags") or []),
                    "views": (v.get("statistics") or {}).get("viewCount"),
                    "flags": fl,
                })
            rec["total"] = len(rec["videos"])
        except Exception as e:  # noqa: BLE001 - one channel failing must not stop the rest
            rec["error"] = str(e)[:300]
            out["errors"].append({"channel": name, "error": rec["error"]})
        out["channels"].append(rec)

    summary = {}
    for rec in out["channels"]:
        for v in rec.get("videos", []):
            for f in v["flags"]:
                summary[f] = summary.get(f, 0) + 1
    out["summary"] = dict(sorted(summary.items(), key=lambda kv: -kv[1]))

    os.makedirs("uploader/state", exist_ok=True)
    with open("uploader/state/audit_all.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)

    print("AUDIT", out["generated_at"], "channels", len(out["channels"]), "errors", len(out["errors"]))
    for rec in out["channels"]:
        if rec.get("error"):
            print("CHANNEL", rec["channel"], "ERROR", rec["error"])
        else:
            print("CHANNEL", rec["channel"], "videos", rec["total"], "playlists", rec.get("playlists"))
    for k, v in out["summary"].items():
        print("FLAG", k, v)
    for rec in out["channels"]:
        for v in rec.get("videos", []):
            if v["flags"]:
                print("ROW", rec["channel"], v["id"], ",".join(v["flags"]))


if __name__ == "__main__":
    sys.exit(main())
