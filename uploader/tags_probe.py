"""Probe: send ONE tags update and print the raw API request and response.

Standalone on purpose (no imports from the other uploader scripts). Reads the
first entry of CHANGES_FILE, prints the snippet before, the raw PUT status and
body, and the tags the API returns afterwards, then writes
uploader/state/probe.json so the answer can be read from git.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"


def access_token():
    cid = os.environ.get("YOUTUBE_CLIENT_ID", "")
    sec = os.environ.get("YOUTUBE_CLIENT_SECRET", "")
    ref = (os.environ.get("YOUTUBE_YOUTUBE_REFRESH")
           or os.environ.get("YOUTUBE_REFRESH", ""))
    data = urllib.parse.urlencode({
        "client_id": cid, "client_secret": sec,
        "refresh_token": ref, "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token",
                                 data=data, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())["access_token"]


def call(path, tok, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + tok)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return -1, repr(e)


def main():
    tok = access_token()
    print("PROBE token_len=%d" % len(tok))
    plan = json.load(open(os.environ["CHANGES_FILE"], encoding="utf-8"))
    e = plan[0]
    vid = e["id"]
    want = e.get("tags") or []
    st, body = call("/videos?part=snippet,status&id=" + vid, tok)
    print("BEFORE status=%s body=%s" % (st, body[:600]))
    item = json.loads(body)["items"][0]
    sn = item["snippet"]
    print("BEFORE tags=%s" % json.dumps(sn.get("tags"), ensure_ascii=False))
    snip = {"title": sn.get("title", ""), "description": sn.get("description", ""),
            "categoryId": sn.get("categoryId", "27"), "tags": want}
    print("SEND %s" % json.dumps(snip, ensure_ascii=False)[:600])
    st2, b2 = call("/videos?part=snippet", tok, "PUT", {"id": vid, "snippet": snip})
    print("PUT status=%s body=%s" % (st2, b2[:900]))
    st3, b3 = call("/videos?part=snippet&id=" + vid, tok)
    try:
        after = json.loads(b3)["items"][0]["snippet"].get("tags")
    except Exception:  # noqa: BLE001
        after = "unparsed: " + b3[:300]
    print("AFTER status=%s tags=%s" % (st3, json.dumps(after, ensure_ascii=False)))
    out = {"video_id": vid, "token_len": len(tok),
           "before_tags": sn.get("tags"), "sent_tags": want,
           "before_status": st, "before_body": body[:1500],
           "put_status": st2, "put_body": b2[:1500],
           "after_status": st3, "after_tags": after}
    os.makedirs("uploader/state", exist_ok=True)
    with open("uploader/state/probe.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("wrote uploader/state/probe.json")


if __name__ == "__main__":
    main()
