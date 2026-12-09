"""Make sure a video really has the scheduled time we think it has.

Reads each entry, prints what YouTube reports before (privacy + publishAt), and
when the time is wrong or missing it sets status.publishAt to the wanted value,
keeping privacy private so the video goes public at that slot. Then it reads the
video back and reports whether the time now matches.

Plan file (env PLAN_FILE, default uploader/publish_at_plan.json):
  [{"channel": "nojoom", "id": "VIDEOID", "publish_at": "2026-12-08T11:00:00Z"}]

Nothing else is touched: no title, description, tags or privacy change.
Writes uploader/state/publish_at.json so the answer can be read from git.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

from token_store import access_token

API = "https://www.googleapis.com/youtube/v3"
STATE = "uploader/state/publish_at.json"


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
        return e.code, {"error": e.read().decode("utf-8", "replace")[:700]}
    except Exception as e:  # noqa: BLE001
        return -1, {"error": repr(e)}


def read(tok, vid):
    st, body = api("/videos?part=status&id=" + vid, tok)
    items = body.get("items") or []
    if st != 200 or not items:
        return None
    return items[0].get("status") or {}


def main():
    plan = json.load(open(os.environ.get("PLAN_FILE", "uploader/publish_at_plan.json"), encoding="utf-8"))
    out = {"plan": len(plan), "videos": []}
    tokens = {}
    for entry in plan:
        channel = (entry.get("channel") or "").lower()
        vid = entry.get("id")
        want = entry.get("publish_at")
        row = {"channel": channel, "id": vid, "wanted": want}
        out["videos"].append(row)
        if channel not in tokens:
            tokens[channel] = access_token(channel)
        tok, err = tokens[channel]
        row["token_error"] = err
        if not tok:
            continue
        before = read(tok, vid)
        if before is None:
            row["error"] = "could not read the video"
            continue
        row["before_privacy"] = before.get("privacyStatus")
        row["before_publish_at"] = before.get("publishAt")
        if before.get("privacyStatus") != "private":
            row["note"] = "not private, left alone"
            continue
        if before.get("publishAt") == want:
            row["note"] = "already correct, nothing sent"
            continue
        st, resp = api("/videos?part=status", tok, "PUT",
                       {"id": vid, "status": {"privacyStatus": "private", "publishAt": want}})
        row["put_status"] = st
        if st != 200:
            row["error"] = json.dumps(resp, ensure_ascii=False)[:700]
            continue
        for attempt in range(4):
            time.sleep(3 if attempt else 2)
            after = read(tok, vid)
            if after is None:
                row["error"] = "read-back failed"
                break
            row["after_privacy"] = after.get("privacyStatus")
            row["after_publish_at"] = after.get("publishAt")
            row["match"] = after.get("publishAt") == want
            if row["match"]:
                break
        if row.get("match"):
            try:
                from uploader.schedule_register import record as record_schedule
                record_schedule(vid, channel, "", want,
                                "uploader/set_publish_at.py (set-publish-at.yml)")
            except Exception as exc:  # the register must never break a schedule
                print("register: WARN %s" % exc)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False)[:4000])
    print("wrote " + STATE)


if __name__ == "__main__":
    main()
