"""Probe: send ONE tags update and print the raw API request and response.

Standalone on purpose (only uploader/token_store.py, which is the one place a
token comes from). Reads the first entry of CHANGES_FILE, prints the snippet
before, the raw PUT status and body, and the tags the API returns afterwards,
then writes uploader/state/probe.json so the answer can be read from git.

Any failure is written to that file too, so a failed run still answers the
question instead of only printing a traceback in the log.

It never blanks a video: if the video already has tags, the probe sends those
same tags back (a no-op write). Only a video with no tags gets the plan's tags,
which is the case the probe is meant to test.
"""
import json
import os
import traceback
import urllib.error
import urllib.request

from token_store import access_token

API = "https://www.googleapis.com/youtube/v3"
STATE = "uploader/state/probe.json"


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


def write(out):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("PROBE RESULT " + json.dumps(out, ensure_ascii=False)[:3000])
    print("wrote " + STATE)


def main():
    out = {"video_id": None, "channel": None}
    try:
        plan = json.load(open(os.environ["CHANGES_FILE"], encoding="utf-8"))
        e = plan[0]
        vid = e["id"]
        channel = (e.get("channel") or os.environ.get("PROBE_CHANNEL") or "nojoom").lower()
        out["video_id"] = vid
        out["channel"] = channel

        tok, err = access_token(channel)
        out["token_error"] = err
        out["token_len"] = len(tok) if tok else 0
        if not tok:
            write(out)
            return

        st, body = call("/videos?part=snippet,status&id=" + vid, tok)
        out["before_status"] = st
        out["before_body"] = body[:1500]
        if st != 200:
            write(out)
            return
        sn = json.loads(body)["items"][0]["snippet"]
        cur = sn.get("tags") or []
        out["before_tags"] = cur

        if cur:
            want = cur
            out["mode"] = "resend the tags the video already has (no content change)"
        else:
            want = e.get("tags") or []
            out["mode"] = "video has no tags: sending the plan's tags"
        out["sent_tags"] = want

        snip = {"title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "categoryId": sn.get("categoryId", "27"),
                "tags": want}
        st2, b2 = call("/videos?part=snippet", tok, "PUT", {"id": vid, "snippet": snip})
        out["put_status"] = st2
        out["put_body"] = b2[:1500]

        st3, b3 = call("/videos?part=snippet&id=" + vid, tok)
        out["after_status"] = st3
        try:
            out["after_tags"] = json.loads(b3)["items"][0]["snippet"].get("tags")
        except Exception:  # noqa: BLE001
            out["after_tags"] = "unparsed: " + b3[:400]
    except Exception:  # noqa: BLE001
        out["exception"] = traceback.format_exc()[-2000:]
    write(out)


if __name__ == "__main__":
    main()
