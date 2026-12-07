"""Probe: send ONE tags update and print the raw API request/response.

Run through bulk-update.yml with script=tags_probe.py. Reads the first entry of
CHANGES_FILE, prints the snippet before, the raw PUT status/body, and the tags
the API returns afterwards. Read-only apart from that single tags PUT.
"""
import json
import os
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bulk_update import access_token  # noqa: E402

API = "https://www.googleapis.com/youtube/v3"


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
    prefix = os.environ.get("TOKEN_PREFIX", "YOUTUBE")
    tok = access_token(prefix) or ""
    print("PROBE prefix=%s token_len=%d" % (prefix, len(tok)))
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
    print("SEND snippet=%s" % json.dumps(snip, ensure_ascii=False)[:600])
    st2, b2 = call("/videos?part=snippet", tok, "PUT", {"id": vid, "snippet": snip})
    print("PUT status=%s body=%s" % (st2, b2[:900]))
    st3, b3 = call("/videos?part=snippet&id=" + vid, tok)
    try:
        after = json.loads(b3)["items"][0]["snippet"].get("tags")
    except Exception:  # noqa: BLE001
        after = "unparsed: " + b3[:300]
    print("AFTER status=%s tags=%s" % (st3, json.dumps(after, ensure_ascii=False)))
    out = {"prefix": prefix, "video_id": vid, "token_len": len(tok),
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
