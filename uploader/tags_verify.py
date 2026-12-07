"""Read a video's real tags back from YouTube, with patience.

The API can serve a stale snippet for a short while right after an update, so a
single read straight after a write says "no tags" for tags that were saved. This
reads the same video again (a few seconds apart) before it reports nothing, and
never writes anything.

Plan file shape (env VERIFY_FILE, default uploader/verify_tags.json):
  [{"channel": "garagesense", "ids": ["VIDEOID", "VIDEOID"]},
   {"channel": "scribblepals", "ids": ["VIDEOID"]}]

Writes uploader/state/tags_verify.json with every answer, so the result can be
read from git instead of the log.
"""
import json
import os
import time
import traceback
import urllib.error
import urllib.request

from token_store import access_token

API = "https://www.googleapis.com/youtube/v3"
STATE = "uploader/state/tags_verify.json"
TRIES = 3
WAIT = 8


def get(path, tok):
    req = urllib.request.Request(API + path)
    req.add_header("Authorization", "Bearer " + tok)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return -1, repr(e)


def read_video(tok, vid):
    """(status, snippet dict or None, error) - reads until the call itself works."""
    st, body = get("/videos?part=snippet,status&id=" + vid, tok)
    if st != 200:
        return st, None, body[:400]
    items = json.loads(body).get("items") or []
    if not items:
        return st, None, "no such video on this channel"
    return st, items[0], None


def main():
    out = {"plan": os.environ.get("VERIFY_FILE", "uploader/verify_tags.json"), "channels": []}
    try:
        plan = json.load(open(out["plan"], encoding="utf-8"))
        if isinstance(plan, dict):
            plan = [{"channel": k, "ids": v} for k, v in plan.items()]
        for group in plan:
            channel = (group.get("channel") or "").lower()
            tok, err = access_token(channel)
            row = {"channel": channel, "token_error": err, "videos": []}
            out["channels"].append(row)
            if not tok:
                continue
            ids = list(group.get("ids") or [])
            if group.get("from_schedule"):
                # take every video id the publish table lists for that channel code
                table = json.load(open("uploader/schedule_table.json", encoding="utf-8"))
                code = group["from_schedule"]
                ids += [r["video_id"] for r in table.get("videos", []) if r.get("channel") == code]
            for vid in ids:
                v = {"id": vid}
                row["videos"].append(v)
                for attempt in range(TRIES):
                    st, item, error = read_video(tok, vid)
                    v["read_status"] = st
                    if error:
                        v["error"] = error
                        break
                    sn = item.get("snippet") or {}
                    status = item.get("status") or {}
                    v["channel_id"] = sn.get("channelId")
                    v["privacy"] = status.get("privacyStatus")
                    v["publish_at"] = status.get("publishAt")
                    v["title_len"] = len(sn.get("title") or "")
                    v["desc_len"] = len(sn.get("description") or "")
                    v["tags"] = sn.get("tags") or []
                    v["tag_count"] = len(v["tags"])
                    v.pop("error", None)
                    if v["tags"]:
                        break
                    if attempt + 1 < TRIES:
                        time.sleep(WAIT)
    except Exception:  # noqa: BLE001
        out["exception"] = traceback.format_exc()[-2000:]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False)[:4000])
    print("wrote " + STATE)


if __name__ == "__main__":
    main()
