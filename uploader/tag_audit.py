"""Tag audit across every channel token in this repo, plus a targeted tag restore.

Read-only by default: for each channel it prints the newest video's id, tag count and title.
With --set-channel/--set-video/--set-tags it reads that video's full snippet, sets its tags and
writes back every field the video already has (title, description, tags, categoryId and both
language fields), then re-reads to prove the title and description did not change.
It also prints the granted OAuth scope per channel: videos.update accepts youtube, youtube.force-ssl, or youtubepartner. Scope diagnostics
report eligibility, not a successful write; the actual HTTP response remains authoritative.

nojoom's token comes from config/tokens/nojoom.enc (the repo's own consent flow, OAUTH client);
the other channels use their <PREFIX>_YOUTUBE_* secrets.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

FIELDS = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
PREFIXES = {
    "bytewatch": "BW_YOUTUBE",
    "cashcompass": "CASHCOMPASS_YOUTUBE",
    "craftbite": "CRAFTBITE_YOUTUBE",
    "focuslab": "FOCUSLAB_YOUTUBE",
    "specscope": "SPECSCOPE_YOUTUBE",
    "whyworks": "WHYWORKS_YOUTUBE",
}
TOKENS_DIR = Path(__file__).resolve().parent.parent / "config" / "tokens"
SCOPES = {}


def refresh_from_file(channel):
    path = TOKENS_DIR / (channel + ".enc")
    if not path.exists():
        return None
    with tempfile.NamedTemporaryFile("w", delete=False) as out:
        tmp = out.name
    try:
        subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
             "-pass", "env:TOKEN_STORE_KEY", "-in", str(path), "-out", tmp],
            check=True, capture_output=True)
        return Path(tmp).read_text().strip() or None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def creds(channel):
    if channel == "nojoom":
        return (os.environ.get("OAUTH_CLIENT_ID", ""), os.environ.get("OAUTH_CLIENT_SECRET", ""),
                refresh_from_file("nojoom") or os.environ.get("YOUTUBE_REFRESH", ""))
    p = PREFIXES[channel]
    # The repo's own consent flow writes config/tokens/<channel>.enc; when it exists it is the
    # newest grant, so it wins over the older <PREFIX>_YOUTUBE_REFRESH secret.
    return (os.environ.get(p + "_CLIENT_ID", ""), os.environ.get(p + "_CLIENT_SECRET", ""),
            refresh_from_file(channel) or os.environ.get(p + "_REFRESH", ""))


def access_token(channel):
    cid, secret, refresh = creds(channel)
    if not (cid and secret and refresh):
        return None, "missing credentials"
    form = urllib.parse.urlencode({"client_id": cid, "client_secret": secret,
                                   "refresh_token": refresh, "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            body = json.loads(r.read())
    except urllib.error.HTTPError as e:
        return None, "token HTTP %s %s" % (e.code, e.read().decode()[:120])
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:120]
    SCOPES[channel] = body.get("scope", "")
    return body["access_token"], None


def can_write(channel):
    granted = set((SCOPES.get(channel) or "").split())
    accepted = {"https://www.googleapis.com/auth/" + name
                for name in ("youtube", "youtube.force-ssl", "youtubepartner")}
    return bool(granted & accepted)


def call(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/" + path, data=data,
                                 method=method,
                                 headers={"Authorization": "Bearer " + token,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            err = json.loads(raw).get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            return e.code, {"msg": "%s %s" % (err.get("status", ""), reason)}
        except Exception:  # noqa: BLE001
            return e.code, {"msg": raw[:120]}


def newest_video(token):
    st, ch = call("channels?part=contentDetails,snippet&mine=true", token)
    if st != 200 or not ch.get("items"):
        return None, "channel HTTP %s" % st
    item = ch["items"][0]
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    st, pl = call("playlistItems?part=contentDetails&maxResults=1&playlistId=" + uploads, token)
    if st != 200 or not pl.get("items"):
        return None, "playlist HTTP %s" % st
    return pl["items"][0]["contentDetails"]["videoId"], item["snippet"].get("title", "")


def read_snippet(token, vid):
    st, v = call("videos?part=snippet&id=" + vid, token)
    if st != 200 or not v.get("items"):
        raise SystemExit("read failed for %s: HTTP %s" % (vid, st))
    return v["items"][0]["snippet"]


def all_videos(token):
    st, ch = call("channels?part=contentDetails&mine=true", token)
    if st != 200 or not ch.get("items"):
        return None, "channel HTTP %s" % st
    uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids = []
    page = ""
    while True:
        st, pl = call("playlistItems?part=contentDetails&maxResults=50&playlistId=" + uploads + page, token)
        if st != 200:
            return None, "playlist HTTP %s" % st
        ids += [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        nxt = pl.get("nextPageToken")
        if not nxt:
            break
        page = "&pageToken=" + nxt
    out = []
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        st, v = call("videos?part=snippet,status&id=" + ",".join(chunk), token)
        if st != 200:
            return None, "videos HTTP %s" % st
        for it in v.get("items", []):
            sn = it["snippet"]
            out.append({"id": it["id"], "tags": len(sn.get("tags") or []),
                        "title": sn.get("title", ""), "published": sn.get("publishedAt", "")[:10],
                        "privacy": (it.get("status") or {}).get("privacyStatus", "?"),
                        "publish_at": (it.get("status") or {}).get("publishAt", ""),
                        "published_full": sn.get("publishedAt", "")})
    out.sort(key=lambda r: r["published"], reverse=True)
    return out, ""


def audit():
    print("%-12s %-13s %-5s %-11s %-8s %s" % ("channel", "video", "tags", "published", "privacy", "title"))
    for name in ["nojoom"] + list(PREFIXES):
        token, err = access_token(name)
        if not token:
            print("%-12s %-13s %-5s %-11s %s" % (name, "-", "-", "-", "NO TOKEN: " + str(err)))
            continue
        print("SCOPE %s: %s" % (name, SCOPES.get(name, "?")))
        print("WRITE %s: %s" % (name, "eligible (scope only)" if can_write(name) else "missing videos.update scope"))
        rows, err = all_videos(token)
        if rows is None:
            print("%-12s %-13s %-5s %-11s %s" % (name, "-", "-", "-", err))
            continue
        for r in rows:
            print("%-12s %-13s %-5d %-11s %-8s %s" % (name, r["id"], r["tags"], r["published"], r["privacy"], r["title"][:60]))
        zero = [r for r in rows if r["tags"] == 0]
        print("SUMMARY %s total=%d zero=%d public=%d unlisted=%d private=%d" % (
            name, len(rows), len(zero),
            sum(1 for r in rows if r["privacy"] == "public"),
            sum(1 for r in rows if r["privacy"] == "unlisted"),
            sum(1 for r in rows if r["privacy"] == "private")))
        print("ZEROS %s: %s" % (name, ", ".join("%s(%s)" % (r["id"], r["privacy"]) for r in zero) or "none"))
        counts = {}
        for r in rows:
            counts[r["published"]] = counts.get(r["published"], 0) + 1
        top = sorted(counts.items(), reverse=True)[:5]
        print("BYDATE %s: %s" % (name, " ".join("%s=%d" % (d, c) for d, c in top)))
        recent = set(d for d, _ in top[:2])
        for r in rows:
            if r["published"] in recent:
                print("DAYLINE %s %s published=%s publishAt=%s %s %s" % (
                    name, r["id"], r.get("published_full") or r["published"],
                    r.get("publish_at") or "-", r["privacy"], r["title"][:60]))


def read_one(channel, vid):
    token, err = access_token(channel)
    if not token:
        raise SystemExit("no token for %s: %s" % (channel, err))
    sn = read_snippet(token, vid)
    print("video:", vid)
    print("title:", sn.get("title"))
    print("tags count:", len(sn.get("tags") or []))
    print("tags:", json.dumps(sn.get("tags") or [], ensure_ascii=False))
    print("published:", sn.get("publishedAt"))
    print("categoryId:", sn.get("categoryId"))
    print("description first 400:", (sn.get("description") or "")[:400])


def set_tags(channel, vid, token=None):
    if token is None:
        token, err = access_token(channel)
        if not token:
            raise SystemExit("no token for %s: %s" % (channel, err))
    path = Path(__file__).resolve().parent.parent / "config" / "tags" / (vid + ".json")
    if not path.exists():
        raise SystemExit("missing tag file %s - refusing to write: an empty tag list would clear this video's tags" % path)
    wanted = [t.strip() for t in json.loads(path.read_text(encoding="utf-8")) if t.strip()]
    if not wanted:
        raise SystemExit("tag file %s is empty - refusing to write" % path)
    print("scope:", SCOPES.get(channel, "?"))
    before = read_snippet(token, vid)
    body = {k: before[k] for k in FIELDS if k in before}
    print("tags file:", path.name)
    print("sending %d tags: %s" % (len(wanted), json.dumps(wanted, ensure_ascii=False)))
    body["tags"] = wanted
    st, res = call("videos?part=snippet", token, "PUT", {"id": vid, "snippet": body})
    print("raw response:", json.dumps(res, ensure_ascii=False)[:800])
    print("update HTTP", st)
    if st != 200:
        raise SystemExit("tag update failed for %s: HTTP %s" % (vid, st))
    after = read_snippet(token, vid)
    print("tags:", len(before.get("tags") or []), "->", len(after.get("tags") or []), after.get("tags"))
    print("title unchanged:", before.get("title") == after.get("title"),
          "| description unchanged:", before.get("description") == after.get("description"),
          "| categoryId:", after.get("categoryId"))


def restore_channel(channel):
    token, err = access_token(channel)
    if not token:
        raise SystemExit("no token for %s: %s" % (channel, err))
    rows, err = all_videos(token)
    if rows is None:
        raise SystemExit("cannot list %s: %s" % (channel, err))
    done = 0
    failed = []
    for r in rows:
        path = Path(__file__).resolve().parent.parent / "config" / "tags" / (r["id"] + ".json")
        if not path.exists():
            print("skip %s - no tag file" % r["id"])
            continue
        try:
            set_tags(channel, r["id"], token)
            done += 1
        except SystemExit as exc:
            print("FAILED %s: %s" % (r["id"], exc))
            failed.append(r["id"])
        except Exception as exc:  # noqa: BLE001
            print("FAILED %s: %s" % (r["id"], exc))
            failed.append(r["id"])
    print("restored %d, failed %d %s" % (done, len(failed), failed))



def analytics_probe(channel):
    """Bounded read-only capability test. Never print credentials or raw errors."""
    token, err = access_token(channel)
    if not token:
        print("TOKEN_FAILED", channel)
        raise SystemExit(1)
    print("PROBE_CHANNEL", channel)
    print("GRANTED_SCOPES", SCOPES.get(channel, "unknown"))

    def get_report(label, base, params):
        url = base + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                status, result = response.status, json.loads(response.read())
        except urllib.error.HTTPError as exc:
            status = exc.code
            try:
                result = json.loads(exc.read())
            except (ValueError, UnicodeError):
                result = {}
        except Exception:
            print(label, "TRANSPORT_FAILED")
            return 0, {}
        print(label, "HTTP", status)
        if status != 200:
            error = result.get("error", {})
            reasons = [item.get("reason", "") for item in error.get("errors", [])]
            reasons += [item.get("reason", "") for item in error.get("details", [])]
            print(label, "ERROR", json.dumps({"status": error.get("status", ""),
                  "reasons": reasons}, ensure_ascii=False))
        return status, result

    common = {"ids": "channel==MINE", "startDate": "2026-11-29", "endDate": "2026-12-05"}
    print("DATE_RANGE", common["startDate"], common["endDate"])
    status, result = get_report("ANALYTICS", "https://youtubeanalytics.googleapis.com/v2/reports",
        dict(common, metrics="views,estimatedMinutesWatched,averageViewDuration"))
    if status == 200:
        print("ANALYTICS_COLUMNS", json.dumps(result.get("columnHeaders", [])))
        print("ANALYTICS_ROWS", json.dumps(result.get("rows", [])[:10]))
        videos, error = all_videos(token)
        public = [video for video in (videos or []) if video["privacy"] == "public"]
        if public:
            video = public[0]["id"]
            print("RETENTION_VIDEO", video)
            retention_status, retention = get_report("RETENTION", "https://youtubeanalytics.googleapis.com/v2/reports",
                dict(common, dimensions="elapsedVideoTimeRatio", metrics="audienceWatchRatio,relativeRetentionPerformance",
                     filters="video==" + video))
            if retention_status == 200:
                print("RETENTION_COLUMNS", json.dumps(retention.get("columnHeaders", [])))
                print("RETENTION_ROWS", json.dumps(retention.get("rows", [])[:10]))
        else:
            print("RETENTION_SKIPPED_NO_PUBLIC_VIDEO")
    popular_status, popular = get_report("MOST_POPULAR_EG", "https://www.googleapis.com/youtube/v3/videos",
        {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": "EG", "maxResults": 5})
    if popular_status == 200:
        items = popular.get("items", [])
        print("MOST_POPULAR_COUNT", len(items))
        print("MOST_POPULAR_SAMPLE", json.dumps([{"id": item["id"], "title": item.get("snippet", {}).get("title", ""),
              "statistics": item.get("statistics", {})} for item in items], ensure_ascii=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set-channel")
    ap.add_argument("--set-video")
    ap.add_argument("--set-tags")
    ap.add_argument("--read-channel")
    ap.add_argument("--read-video")
    a = ap.parse_args()
    if a.set_channel and (a.set_tags or "").strip().upper() == "ANALYTICS":
        analytics_probe(a.set_channel)
    elif a.set_channel and a.set_video and (a.set_tags or "").strip().upper() == "READ":
        read_one(a.set_channel, a.set_video)
    elif a.set_channel and a.set_video and a.set_video.upper() == "ALL":
        restore_channel(a.set_channel)
    elif a.set_channel and a.set_video:
        set_tags(a.set_channel, a.set_video)
    elif a.read_channel and a.read_video:
        read_one(a.read_channel, a.read_video)
    else:
        audit()


if __name__ == "__main__":
    sys.exit(main())
