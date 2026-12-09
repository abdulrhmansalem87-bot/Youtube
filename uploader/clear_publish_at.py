"""Clear the scheduled publish time of one or more private videos.

For each video id in VIDEO_IDS it keeps the title, description, category and
privacy exactly as they are and sends the update with publishAt explicitly
null, which removes the scheduled time. If the API still reports a scheduled
time after that, it sends a far-future time instead, so the video cannot
publish on its old slot and the change stays reversible.

It refuses anything that is not private, and skips (instead of stopping) an id
that is missing or on another channel, so one bad id cannot hide the rest.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request

def api(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/" + path, data=data, method=method,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        print("HTTP %s on %s: %s" % (e.code, path, e.read().decode()[:400]))
        return {}

def token():
    form = urllib.parse.urlencode({"client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
                                   "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)) as r:
        return json.loads(r.read())["access_token"]

expected = os.environ["EXPECTED_CHANNEL_ID"]
ids = [v.strip() for v in os.environ["VIDEO_IDS"].replace("\n", ",").split(",") if v.strip()]
if not ids:
    sys.exit("VIDEO_IDS is empty")
FAR = "2030-01-01T00:00:00Z"
keep = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")
tok = token()
for vid in ids:
    cur = api("videos?part=snippet,status&id=" + vid, tok)
    if not cur.get("items"):
        print("MISSING", vid, "- no such video, skipped")
        continue
    item = cur["items"][0]
    snip, st = item["snippet"], item["status"]
    if snip["channelId"] != expected:
        print("WRONG CHANNEL", vid, snip["channelId"], "- skipped")
        continue
    # Public logs: never print a title or a publish time for a video that is not public.
    print("BEFORE", vid, "privacy", st["privacyStatus"], "scheduled_time", "set" if st.get("publishAt") else "none")
    if st["privacyStatus"] != "private":
        print("SKIP", vid, "not private - refusing to touch it")
        continue
    # Send back every snippet field the video already has: a videos.update clears any
    # snippet field left out of the body, which is how a status-only edit wipes tags.
    body = {"id": vid, "snippet": {k: snip[k] for k in keep if k in snip},
            "status": {"privacyStatus": "private", "publishAt": None}}
    api("videos?part=snippet,status", tok, "PUT", body)
    back = api("videos?part=status&id=" + vid, tok)
    back = (back.get("items") or [{}])[0].get("status") or {}
    if back.get("publishAt"):
        print("STILL SET", vid, "- sending a far-future time instead")
        body["status"]["publishAt"] = FAR
        api("videos?part=snippet,status", tok, "PUT", body)
        back = api("videos?part=status&id=" + vid, tok)
        back = (back.get("items") or [{}])[0].get("status") or {}
        print("FALLBACK", vid, "privacy", back.get("privacyStatus"), "scheduled_time", back.get("publishAt") or "none")
    else:
        print("AFTER", vid, "privacy", back.get("privacyStatus"), "scheduled_time none")
    try:
        from uploader.schedule_register import clear as clear_register
        clear_register(vid)
    except Exception as exc:  # the register must never break the caller
        print("register: WARN %s" % exc)
