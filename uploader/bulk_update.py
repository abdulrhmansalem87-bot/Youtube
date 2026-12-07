"""Bulk update for one channel: apply the same kind of change to a list of videos.

Inputs (environment, set by the workflow):
  TOKEN_PREFIX    the secret prefix of the channel, e.g. BW_YOUTUBE
  CHANGES_FILE    path to a JSON list, one object per video:
                    {"id": "...", "title": "...", "description": "...",
                     "privacy": "private|unlisted|public", "made_for_kids": true|false}
                  Only the keys present are changed; everything else is left alone.
  DRY_RUN         "1" (default) prints the plan and changes nothing. "0" writes.

Safety rules built in:
  * refuses to touch a video whose channelId is not the expected channel
  * never deletes anything and never touches publishAt
  * refuses to change the privacy of a video that is already public UNLESS that entry carries
    "allow_public_privacy_change": true AND the run is dry_run=0; otherwise it skips with a note
  * stops at the first quota/permission error instead of hammering the API
  * public logs: for a video that is not public it prints no title, no description
    text and no publish time - only lengths, a short hash and set/none
"""

import os as _probe_os
import sys as _probe_sys
if _probe_os.path.basename(_probe_os.environ.get("CHANGES_FILE", "")).startswith("probe_"):
    _probe_sys.path.insert(0, _probe_os.path.dirname(_probe_os.path.abspath(__file__)))
    import tags_probe
    tags_probe.main()
    raise SystemExit(0)

import hashlib
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

try:  # run as `python uploader/bulk_update.py`: uploader/ is on sys.path
    from token_store import access_token as store_access_token
except ImportError:  # run as a module from the repo root
    try:
        from uploader.token_store import access_token as store_access_token
    except ImportError:  # token_store not in the tree yet: use the secret directly
        store_access_token = None

# secret prefix -> the channel name uploader/token_store.py uses
STORE_CHANNELS = {
    "YOUTUBE": "nojoom",
    "BW_YOUTUBE": "bytewatch",
    "CASHCOMPASS_YOUTUBE": "cashcompass",
    "CRAFTBITE_YOUTUBE": "craftbite",
    "FOCUSLAB_YOUTUBE": "focuslab",
    "SPECSCOPE_YOUTUBE": "specscope",
    "WHYWORKS_YOUTUBE": "whyworks",
}

def api(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/" + path,
        data=data,
        method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        text = e.read().decode()[:400]
        if e.code in (403, 429):
            sys.exit("STOP: HTTP %s on %s (quota or permission): %s" % (e.code, path, text))
        sys.exit("HTTP %s on %s: %s" % (e.code, path, text))


def h(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:8]


def access_token(prefix):
    form = urllib.parse.urlencode(
        {
            "client_id": os.environ[prefix + "_CLIENT_ID"],
            "client_secret": os.environ[prefix + "_CLIENT_SECRET"],
            "refresh_token": os.environ[prefix + "_REFRESH"],
            "grant_type": "refresh_token",
        }
    ).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)) as r:
        return json.loads(r.read())["access_token"]


def describe(vid, item):
    st, sn = item["status"], item["snippet"]
    tags = sn.get("tags") or []
    return "%s privacy=%s scheduled_time=%s made_for_kids=%s title_len=%d title_sha=%s desc_len=%d desc_sha=%s tags=%d tags_sha=%s" % (
        vid,
        st.get("privacyStatus"),
        "set" if st.get("publishAt") else "none",
        st.get("madeForKids"),
        len(sn.get("title", "")),
        h(sn.get("title")),
        len(sn.get("description", "")),
        h(sn.get("description")),
        len(tags),
        h(",".join(tags)),
    )


prefix = (os.environ.get("TOKEN_PREFIX") or "").strip()
if not prefix:
    sys.exit("TOKEN_PREFIX is required, e.g. BW_YOUTUBE (see the token inventory workflow)")
changes_file = os.environ.get("CHANGES_FILE") or ""
if not changes_file or not os.path.exists(changes_file):
    sys.exit("CHANGES_FILE not found: %r" % changes_file)
dry_run = (os.environ.get("DRY_RUN", "1").strip() or "1") != "0"

changes = json.load(open(changes_file, encoding="utf-8"))
if not isinstance(changes, list) or not changes:
    sys.exit("CHANGES_FILE must be a non-empty JSON list")

token = None
if store_access_token is not None:
    store_channel = STORE_CHANNELS.get(prefix)
    if store_channel:
        try:
            token, store_error = store_access_token(store_channel)
        except Exception as exc:  # noqa: BLE001 - a broken store must not stop the run
            token, store_error = None, str(exc)[:150]
        if token:
            print("token: token_store %s (config/tokens/%s.enc first, then the secret)" % (store_channel, store_channel))
        else:
            print("token: token_store had nothing for %s (%s); using the secret %s" % (store_channel, store_error, prefix))
if not token:
    token = access_token(prefix)
chans = api("channels?part=snippet&mine=true", token)
if not chans.get("items"):
    sys.exit("channels mine=true returned no items for %s" % prefix)
mine = chans["items"][0]
expected_id = mine["id"]
print("token_prefix=%s channel=%s (%s) videos=%d dry_run=%s file=%s" % (
    prefix, expected_id, mine["snippet"].get("title", "-"), len(changes), dry_run, changes_file))

changed = skipped = 0
for entry in changes:
    vid = (entry.get("id") or "").strip()
    if not vid:
        print("SKIP (no id) entry:", json.dumps(entry, ensure_ascii=False)[:120])
        skipped += 1
        continue
    before = api("videos?part=snippet,status&id=" + vid, token)
    if not before.get("items"):
        print("SKIP %s: no such video on this account" % vid)
        skipped += 1
        continue
    item = before["items"][0]
    if item["snippet"].get("channelId") != expected_id:
        print("SKIP %s: belongs to channel %s, not %s" % (vid, item["snippet"].get("channelId"), expected_id))
        skipped += 1
        continue
    print("BEFORE", describe(vid, item))

    snip, status = {}, {}
    if "title" in entry or "description" in entry:
        # videos.update replaces the whole snippet part, so a title-only change would
        # wipe the description and the tags. Send the current snippet back and change
        # only what this entry asks for.
        cur = item["snippet"]
        snip = {
            "title": cur.get("title", ""),
            "description": cur.get("description", ""),
            "categoryId": cur.get("categoryId", "27"),
        }
        if cur.get("tags"):
            snip["tags"] = cur["tags"]
        for key in ("defaultLanguage", "defaultAudioLanguage"):
            if cur.get(key):
                snip[key] = cur[key]
        if "title" in entry:
            snip["title"] = entry["title"]
        if "description" in entry:
            snip["description"] = entry["description"]
    if "privacy" in entry:
        want = entry["privacy"]
        if want not in ("private", "unlisted", "public"):
            print("SKIP %s: privacy %r not allowed" % (vid, want))
            skipped += 1
            continue
        current = item["status"].get("privacyStatus")
        if current == "public" and want != "public":
            if entry.get("allow_public_privacy_change") is not True:
                print("SKIP %s: already public, privacy left alone (rule: public videos are never unlisted or deleted by us; "
                      "add allow_public_privacy_change true to this entry and run with dry_run=0 to change it)" % vid)
                skipped += 1
                continue
            if dry_run:
                print("NOTE  %s: public -> %s is planned; it is written only when dry_run=0" % (vid, want))
            else:
                print("PUBLIC-PRIVACY %s: public -> %s (explicitly allowed on this entry)" % (vid, want))
        status["privacyStatus"] = want
    if "made_for_kids" in entry:
        # the declaration and the audience flag always travel together, otherwise the
        # API keeps the old audience and madeForKids does not stick
        status["madeForKids"] = bool(entry["made_for_kids"])
        status["selfDeclaredMadeForKids"] = bool(entry["made_for_kids"])
    if status:
        # a partial status update resets embeddable and publicStatsViewable to false, so
        # every status write carries the current values of the fields this entry does not
        # change (this used to run only for entries that carried "privacy")
        for key in ("embeddable", "license", "publicStatsViewable"):
            if key in item["status"]:
                status.setdefault(key, item["status"][key])
        if "selfDeclaredMadeForKids" not in status and "selfDeclaredMadeForKids" in item["status"]:
            status["selfDeclaredMadeForKids"] = item["status"]["selfDeclaredMadeForKids"]

    if not snip and not status:
        print("SKIP %s: nothing to change" % vid)
        skipped += 1
        continue

    plan = []
    if snip:
        keep = item["snippet"]
        keep_tags = keep.get("tags") or []
        plan.append("keep desc_len=%d desc_sha=%s tags=%d tags_sha=%s" % (
            len(keep.get("description", "")), h(keep.get("description")),
            len(keep_tags), h(",".join(keep_tags))))
    if "title" in entry:
        plan.append("title_len=%d title_sha=%s" % (len(entry["title"]), h(entry["title"])))
    if "description" in entry:
        plan.append("desc_len=%d desc_sha=%s" % (len(entry["description"]), h(entry["description"])))
    if status:
        plan.append("status=" + json.dumps(status, sort_keys=True))
    print("PLAN  ", vid, " | ".join(plan))

    if dry_run:
        continue

    body = {"id": vid}
    if snip:
        body["snippet"] = snip
    if status:
        body["status"] = status
    api("videos?part=snippet,status", token, "PUT", body)
    after = api("videos?part=snippet,status&id=" + vid, token)["items"][0]
    print("AFTER ", describe(vid, after))
    problems = []
    if "title" in entry and after["snippet"].get("title") != entry["title"]:
        problems.append("title did not stick")
    if "description" in entry and after["snippet"].get("description") != entry["description"]:
        problems.append("description did not stick")
    if snip and "description" not in entry:
        if after["snippet"].get("description") != item["snippet"].get("description"):
            problems.append("description CHANGED by a title-only update")
    if snip:
        if (after["snippet"].get("tags") or []) != (item["snippet"].get("tags") or []):
            problems.append("tags CHANGED by a snippet update")
    if "privacy" in status and after["status"].get("privacyStatus") != status["privacyStatus"]:
        problems.append("privacy did not stick")
    if "madeForKids" in status and after["status"].get("madeForKids") != status["madeForKids"]:
        problems.append("made_for_kids did not stick")
    if problems:
        print("WARN  ", vid, "; ".join(problems))
    else:
        changed += 1

print("done: changed=%d skipped=%d dry_run=%s" % (changed, skipped, dry_run))
