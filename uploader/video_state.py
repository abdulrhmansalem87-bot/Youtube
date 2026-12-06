"""Read-only YouTube state reader.

Modes (env MODE):
  videos   VIDEOS="PREFIX:videoid,PREFIX:videoid"   full snippet/status/stats for those videos
  channel  CHANNEL="PREFIX:UCxxxx:count"            last N uploads of that channel with status + stats

GET requests only, never writes to YouTube. Result JSON goes to
uploader/state/last.json and to the GitHub step summary.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"
PARTS = "snippet,status,contentDetails,statistics,processingDetails,fileDetails"


def creds(prefix):
    cid = os.environ.get("CRED_%s_ID" % prefix, "")
    sec = os.environ.get("CRED_%s_SECRET" % prefix, "")
    ref = os.environ.get("CRED_%s_REFRESH" % prefix, "")
    if not ref:
        ref = os.environ.get("CRED_%s_REFRESH_ALT" % prefix, "")
    if not (cid and sec and ref):
        sys.exit("missing credentials for prefix %s" % prefix)
    return cid, sec, ref


def token(prefix):
    cid, sec, ref = creds(prefix)
    form = urllib.parse.urlencode(
        {"client_id": cid, "client_secret": sec, "refresh_token": ref, "grant_type": "refresh_token"}
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())["access_token"]


def get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit("HTTP %s from %s: %s" % (e.code, url.split("?")[0], e.read().decode()[:400]))


def describe(v):
    st = v.get("status") or {}
    sn = v.get("snippet") or {}
    cd = v.get("contentDetails") or {}
    stats = v.get("statistics") or {}
    thumbs = sn.get("thumbnails") or {}
    return {
        "id": v.get("id"),
        "title": sn.get("title"),
        "channelId": sn.get("channelId"),
        "channelTitle": sn.get("channelTitle"),
        "publishedAt": sn.get("publishedAt"),
        "privacyStatus": st.get("privacyStatus"),
        "uploadStatus": st.get("uploadStatus"),
        "publishAt": st.get("publishAt"),
        "madeForKids": st.get("selfDeclaredMadeForKids"),
        "embeddable": st.get("embeddable"),
        "license": st.get("license"),
        "duration": cd.get("duration"),
        "definition": cd.get("definition"),
        "views": stats.get("viewCount"),
        "likes": stats.get("likeCount"),
        "comments": stats.get("commentCount"),
        "processingStatus": (v.get("processingDetails") or {}).get("processingStatus"),
        "fileSize": (v.get("fileDetails") or {}).get("fileSize"),
        "defaultThumb": (thumbs.get("default") or {}).get("url"),
        "maxresThumb": (thumbs.get("maxres") or {}).get("url"),
        "tags": sn.get("tags") or [],
        "categoryId": sn.get("categoryId"),
        "descriptionLength": len(sn.get("description") or ""),
        "hashtagsInDescription": [w for w in (sn.get("description") or "").split() if w.startswith("#")][:20],
    }


def main():
    mode = os.environ.get("MODE", "videos").strip().lower()
    out = {"mode": mode, "videos": [], "channels": []}
    if mode == "videos":
        spec = os.environ.get("VIDEOS", "").strip()
        if not spec:
            sys.exit("VIDEOS is empty")
        by_prefix = {}
        for item in spec.split(","):
            item = item.strip()
            if not item:
                continue
            prefix, _, vid = item.partition(":")
            if not vid:
                sys.exit("bad VIDEOS item: %s" % item)
            by_prefix.setdefault(prefix.strip().upper(), []).append(vid.strip())
        for prefix, vids in by_prefix.items():
            tok = token(prefix)
            data = get(API + "/videos?part=" + PARTS + "&id=" + urllib.parse.quote(",".join(vids)), tok)
            found = [describe(v) for v in data.get("items", [])]
            out["channels"].append({"prefix": prefix, "requested": vids, "found": [f["id"] for f in found]})
            out["videos"].extend(found)
            for vid in vids:
                if vid not in [f["id"] for f in found]:
                    out["videos"].append({"id": vid, "error": "not returned by the API for prefix " + prefix})
    elif mode == "channel":
        spec = os.environ.get("CHANNEL", "").strip()
        parts = spec.split(":")
        if len(parts) != 3:
            sys.exit("CHANNEL must be PREFIX:UCxxxx:count")
        prefix, want_uc, count = parts[0].upper(), parts[1], int(parts[2])
        tok = token(prefix)
        me = get(API + "/channels?part=snippet,contentDetails&mine=true", tok).get("items", [])
        if not me:
            sys.exit("token for %s has no channel" % prefix)
        ch = me[0]
        if want_uc and ch["id"] != want_uc:
            sys.exit("refusing: token channel %s != expected %s" % (ch["id"], want_uc))
        uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
        pl = get(API + "/playlistItems?part=contentDetails&maxResults=%d&playlistId=%s" % (count, uploads), tok)
        vids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
        out["channels"].append({"prefix": prefix, "channelId": ch["id"], "title": ch["snippet"]["title"], "uploadsPlaylist": uploads})
        if vids:
            data = get(API + "/videos?part=" + PARTS + "&id=" + urllib.parse.quote(",".join(vids)), tok)
            out["videos"] = [describe(v) for v in data.get("items", [])]
    else:
        sys.exit("unknown MODE %s" % mode)

    text = json.dumps(out, indent=2, ensure_ascii=False, sort_keys=True)
    os.makedirs("uploader/state", exist_ok=True)
    with open("uploader/state/last.json", "w") as f:
        f.write(text + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("```json\n" + text + "\n```\n")
    print(text)


if __name__ == "__main__":
    main()
