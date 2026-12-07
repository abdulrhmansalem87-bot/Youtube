"""Change only the title of existing videos, and prove the rest survived.

videos.update replaces the whole snippet part, so this resends the video's current
description, category, tags and language fields together with the new title. It
never touches status, so privacy and any scheduled time stay as they are.

Plan file (env TITLES_FILE): [{"id": "VIDEOID", "title": "..."}]
Channel (env CHANNEL, default whyworks) is resolved through uploader/token_store.py.

Reads the video back (waiting a few seconds, because the API can serve a stale
snippet right after an update) and fails if the title did not change or the
description, tags, privacy or publishAt moved. Writes uploader/state/titles.json.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

from token_store import access_token

API = "https://www.googleapis.com/youtube/v3"
STATE = "uploader/state/titles.json"
KEEP = ("description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")


def api(path, tok, method="GET", body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + tok)
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode("utf-8", "replace")[:600]}
    except Exception as e:  # noqa: BLE001
        return -1, {"error": repr(e)}


def main():
    channel = (os.environ.get("CHANNEL") or "whyworks").lower()
    expected = (os.environ.get("EXPECTED_CHANNEL_ID") or "").strip()
    plan_path = os.environ.get("TITLES_FILE") or "uploader/titles_fix_ww.json"
    out = {"channel": channel, "plan": plan_path, "videos": []}
    tok, err = access_token(channel)
    out["token_error"] = err
    if not tok:
        write(out)
        return
    plan = json.load(open(plan_path, encoding="utf-8"))
    for entry in plan:
        vid = (entry.get("id") or "").strip()
        want = (entry.get("title") or "").strip()
        row = {"id": vid, "title_len": len(want)}
        out["videos"].append(row)
        if not vid or not want:
            row["error"] = "missing id or title"
            continue
        st, cur = api("/videos?part=snippet,status&id=" + vid, tok)
        items = cur.get("items") or []
        if st != 200 or not items:
            row["error"] = "read failed: %s %s" % (st, json.dumps(cur, ensure_ascii=False)[:300])
            continue
        item = items[0]
        sn = item["snippet"]
        status = item.get("status") or {}
        if expected and sn.get("channelId") != expected:
            row["error"] = "video belongs to %s" % sn.get("channelId")
            continue
        row["before_title_len"] = len(sn.get("title") or "")
        row["privacy"] = status.get("privacyStatus")
        row["publish_at_set"] = bool(status.get("publishAt"))
        if (sn.get("title") or "") == want:
            row["note"] = "title already matches, nothing sent"
            continue
        snip = {k: sn[k] for k in KEEP if k in sn}
        snip["title"] = want
        st2, resp = api("/videos?part=snippet", tok, "PUT", {"id": vid, "snippet": snip})
        row["put_status"] = st2
        if st2 != 200:
            row["error"] = json.dumps(resp, ensure_ascii=False)[:600]
            continue
        problems = []
        for attempt in range(4):
            time.sleep(3 if attempt else 2)
            st3, back = api("/videos?part=snippet,status&id=" + vid, tok)
            items3 = back.get("items") or []
            if st3 != 200 or not items3:
                row["error"] = "read-back failed: %s" % st3
                break
            b = items3[0]
            bsn = b["snippet"]
            bst = b.get("status") or {}
            row["after_title_len"] = len(bsn.get("title") or "")
            row["after_tags"] = len(bsn.get("tags") or [])
            row["after_desc_len"] = len(bsn.get("description") or "")
            row["after_privacy"] = bst.get("privacyStatus")
            row["after_publish_at_set"] = bool(bst.get("publishAt"))
            problems = []
            if (bsn.get("title") or "") != want:
                problems.append("title did not change")
            if (bsn.get("description") or "") != (sn.get("description") or ""):
                problems.append("description changed")
            if (bsn.get("tags") or []) != (sn.get("tags") or []):
                problems.append("tags changed")
            if bst.get("privacyStatus") != status.get("privacyStatus"):
                problems.append("privacy changed")
            if bool(bst.get("publishAt")) != bool(status.get("publishAt")):
                problems.append("publishAt changed")
            if not problems:
                break
        row["problems"] = problems
    write(out)


def write(out):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False)[:4000])
    print("wrote " + STATE)


if __name__ == "__main__":
    main()
