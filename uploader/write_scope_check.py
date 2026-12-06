"""Write-permission matrix for every channel token in the repo secrets.

For each secret prefix it:
  1. calls channels?mine=true and prints the channel it belongs to
  2. takes the newest video from that channel's uploads playlist
  3. GETs the video (read check)
  4. sends videos.update with part=snippet and the video's own current values (no-op write check)

Nothing is changed: the update carries exactly the values the video already has, and the
status part (privacy, publishAt, madeForKids) is never sent. Only codes and messages are
printed, no tokens, no titles of non-public videos.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PREFIXES = [
    "YOUTUBE",
    "BW_YOUTUBE",
    "CASHCOMPASS_YOUTUBE",
    "CRAFTBITE_YOUTUBE",
    "FOCUSLAB_YOUTUBE",
    "SPECSCOPE_YOUTUBE",
    "WHYWORKS_YOUTUBE",
]
WRITABLE = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")


def access_token(prefix):
    form = urllib.parse.urlencode(
        {
            "client_id": os.environ[prefix + "_CLIENT_ID"],
            "client_secret": os.environ[prefix + "_CLIENT_SECRET"],
            "refresh_token": os.environ[prefix + "_REFRESH"],
            "grant_type": "refresh_token",
        }
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())["access_token"], None
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:200]
        return None, "token HTTP %s %s" % (e.code, body)
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:150]


def call(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/" + path,
        data=data,
        method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            j = json.loads(raw)
            err = j.get("error", {})
            msg = "%s: %s" % (err.get("status", ""), (err.get("errors") or [{}])[0].get("reason", ""))
            detail = err.get("message", "")[:120]
            return e.code, {"msg": msg, "detail": detail}
        except Exception:  # noqa: BLE001
            return e.code, {"msg": raw[:150], "detail": ""}
    except Exception as e:  # noqa: BLE001
        return 0, {"msg": str(e)[:150], "detail": ""}


rows = []
for prefix in PREFIXES:
    have = all((os.environ.get(prefix + s) or "").strip() for s in ("_CLIENT_ID", "_CLIENT_SECRET", "_REFRESH"))
    if not have:
        rows.append((prefix, "-", "NO TOKEN", "-", "no credentials in secrets"))
        continue
    tok, terr = access_token(prefix)
    if not tok:
        rows.append((prefix, "-", "TOKEN FAIL", "-", terr or ""))
        continue
    st, ch = call("channels?part=snippet,contentDetails&mine=true", tok)
    if st != 200 or not ch.get("items"):
        rows.append((prefix, "-", "CHANNEL FAIL", "-", json.dumps(ch, ensure_ascii=False)[:120]))
        continue
    item = ch["items"][0]
    cid = item["id"]
    ctitle = item["snippet"].get("title", "-")
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    print("== %s -> %s (%s)" % (prefix, cid, ctitle))

    st, pl = call("playlistItems?part=contentDetails&maxResults=1&playlistId=" + uploads, tok)
    vid = None
    if st == 200 and pl.get("items"):
        vid = pl["items"][0]["contentDetails"]["videoId"]
    if not vid:
        rows.append((prefix, ctitle, "READ FAIL (no video: HTTP %s)" % st, "-", ""))
        continue

    st_r, v = call("videos?part=snippet,status&id=" + vid, tok)
    read = "200" if st_r == 200 else str(st_r)
    if st_r != 200 or not v.get("items"):
        rows.append((prefix, ctitle, read, "-", "GET video: " + v.get("msg", "")[:80]))
        continue
    snip = v["items"][0]["snippet"]
    body_snip = {k: snip[k] for k in WRITABLE if k in snip}
    st_w, w = call("videos?part=snippet", tok, "PUT", {"id": vid, "snippet": body_snip})
    write = "200" if st_w == 200 else str(st_w)
    msg = "" if st_w == 200 else "%s %s" % (w.get("msg", ""), w.get("detail", ""))
    print("   video=%s read=%s write=%s %s" % (vid, read, write, msg))
    rows.append((prefix, ctitle, read, write, msg.strip()))

print()
head = ("secret prefix", "channel", "read", "write", "message")
w = [max(len(str(r[i])) for r in rows + [head]) for i in range(5)]
print(" | ".join(h.ljust(w[i]) for i, h in enumerate(head)))
print("-+-".join("-" * x for x in w))
for r in rows:
    print(" | ".join(str(c).ljust(w[i]) for i, c in enumerate(r)))
