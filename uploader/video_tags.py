"""Set keyword tags on already-uploaded videos, and touch nothing else.

videos.update replaces the whole snippet part, so this resends the video's current
title, description, category and language fields together with the new tags, then
reads the video back and refuses to report success unless the title, the description
and the tags all match what was intended.

Plan file shape (env TAGS_FILE, default uploader/tags_plan.json):
  {"CRAFTBITE": [{"id": "VIDEOID", "tags": ["a", "b"]}],
   "SPECSCOPE": [{"id": "VIDEOID", "tags": ["c"]}]}

DRY_RUN=1 prints the plan and writes nothing. GET and one PUT to videos?part=snippet.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"


def creds(prefix):
    cid = os.environ.get("CRED_%s_ID" % prefix, "")
    sec = os.environ.get("CRED_%s_SECRET" % prefix, "")
    ref = os.environ.get("CRED_%s_REFRESH" % prefix, "") or os.environ.get("CRED_%s_REFRESH_ALT" % prefix, "")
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


def api(path, tok, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Authorization": "Bearer " + tok}
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        sys.exit("HTTP %s from %s: %s" % (e.code, path.split("?")[0], text[:400]))


def main():
    plan_path = os.environ.get("TAGS_FILE", "uploader/tags_plan.json")
    if not os.path.exists(plan_path):
        sys.exit("plan file not found: %s" % plan_path)
    plan = json.load(open(plan_path, encoding="utf-8"))
    dry_run = (os.environ.get("DRY_RUN", "1").strip() or "1") != "0"
    result = {"plan": plan_path, "dry_run": dry_run, "channels": [], "videos": []}

    for prefix, entries in plan.items():
        tok = token(prefix)
        mine = api("/channels?part=snippet&mine=true", tok).get("items", [])
        if not mine:
            sys.exit("token for %s has no channel" % prefix)
        ch_id = mine[0]["id"]
        ch_title = mine[0]["snippet"]["title"]
        result["channels"].append({"prefix": prefix, "channelId": ch_id, "channelTitle": ch_title})
        print("token %s -> %s (%s)" % (prefix, ch_id, ch_title))

        for entry in entries:
            vid = (entry.get("id") or "").strip()
            want = [t.strip() for t in (entry.get("tags") or []) if t and t.strip()]
            row = {"id": vid, "prefix": prefix, "tags_wanted": want}
            if not vid or not want:
                row["error"] = "missing id or tags"
                result["videos"].append(row)
                continue
            joined = ",".join(want)
            row["tags_chars"] = len(joined)
            if len(joined) > 500:
                row["error"] = "tags longer than 500 characters"
                result["videos"].append(row)
                continue

            item = (api("/videos?part=snippet,status&id=" + urllib.parse.quote(vid), tok).get("items") or [None])[0]
            if not item:
                row["error"] = "video not found on this account"
                result["videos"].append(row)
                continue
            sn = item["snippet"]
            if sn.get("channelId") != ch_id:
                row["error"] = "video belongs to %s, not this channel" % sn.get("channelId")
                result["videos"].append(row)
                continue

            before = {
                "title": sn.get("title", ""),
                "description": sn.get("description", ""),
                "categoryId": sn.get("categoryId", "27"),
                "tags": sn.get("tags") or [],
                "privacyStatus": (item.get("status") or {}).get("privacyStatus"),
                "publishAt": (item.get("status") or {}).get("publishAt"),
            }
            row["before"] = {"title_len": len(before["title"]), "desc_len": len(before["description"]),
                             "tags": before["tags"], "privacyStatus": before["privacyStatus"],
                             "publishAt": before["publishAt"]}
            if before["tags"] == want:
                row["note"] = "tags already match, nothing sent"
                result["videos"].append(row)
                continue

            snip = {"title": before["title"], "description": before["description"],
                    "categoryId": before["categoryId"], "tags": want}
            for key in ("defaultLanguage", "defaultAudioLanguage"):
                if sn.get(key):
                    snip[key] = sn[key]
            row["snippet_sent"] = {"title_len": len(snip["title"]), "desc_len": len(snip["description"]),
                                   "categoryId": snip["categoryId"], "tags": want}
            if dry_run:
                row["note"] = "dry run, nothing sent"
                result["videos"].append(row)
                print("DRY %s tags=%d chars=%d" % (vid, len(want), len(joined)))
                continue

            api("/videos?part=snippet", tok, method="PUT", body={"id": vid, "snippet": snip})
            after = (api("/videos?part=snippet,status&id=" + urllib.parse.quote(vid), tok).get("items") or [None])[0]
            asn = after["snippet"]
            row["after"] = {"title_len": len(asn.get("title", "")), "desc_len": len(asn.get("description", "")),
                            "tags": asn.get("tags") or [], "privacyStatus": after["status"].get("privacyStatus"),
                            "publishAt": after["status"].get("publishAt")}
            problems = []
            if asn.get("title") != before["title"]:
                problems.append("title changed")
            if asn.get("description") != before["description"]:
                problems.append("description changed")
            if (asn.get("tags") or []) != want:
                problems.append("tags do not match what was sent")
            if after["status"].get("privacyStatus") != before["privacyStatus"]:
                problems.append("privacy changed")
            if (after["status"].get("publishAt") or "") != (before["publishAt"] or ""):
                problems.append("publishAt changed")
            row["problems"] = problems
            result["videos"].append(row)
            print("SET %s tags=%d problems=%s" % (vid, len(asn.get("tags") or []), problems or "none"))

    text = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True)
    os.makedirs("uploader/state", exist_ok=True)
    with open("uploader/state/last-tags.json", "w") as f:
        f.write(text + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("```json\n" + text + "\n```\n")
    print(text)
    if any(v.get("problems") for v in result["videos"]):
        sys.exit("read-back did not match what was intended")


if __name__ == "__main__":
    main()
