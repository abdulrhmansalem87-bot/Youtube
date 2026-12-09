"""List and reschedule already-uploaded videos (status.publishAt only).

MODE=list   walk every channel that has credentials and list its newest videos with
            privacy, publishAt and uploadStatus. Writes uploader/state/last.json.
MODE=apply  read a plan file and set publishAt on the videos it names, keeping
            privacy private so the video goes public at the slot. Reads every video
            back and reports any mismatch. Writes uploader/state/last-reschedule.json.

Plan file shape (env PLAN_FILE, default uploader/reschedule_plan.json):
  {"CASHCOMPASS": [{"id": "VIDEOID", "publish_at": "2026-12-06T09:00:00Z"}]}

DRY_RUN=1 prints the plan and writes nothing to YouTube.
"""
import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3"
CHANNELS = ["CRAFTBITE", "SPECSCOPE", "CASHCOMPASS", "FOCUSLAB", "WHYWORKS", "NOJOOM", "BW", "GARAGESENSE", "SCRIBBLEPALS"]
PARTS = "snippet,status,contentDetails,statistics,processingDetails"


def creds(prefix):
    cid = os.environ.get("CRED_%s_ID" % prefix, "")
    sec = os.environ.get("CRED_%s_SECRET" % prefix, "")
    ref = os.environ.get("CRED_%s_REFRESH" % prefix, "") or os.environ.get("CRED_%s_REFRESH_ALT" % prefix, "")
    if not (cid and sec and ref):
        return None
    return cid, sec, ref


def token(prefix):
    c = creds(prefix)
    if not c:
        return None
    cid, sec, ref = c
    form = urllib.parse.urlencode(
        {"client_id": cid, "client_secret": sec, "refresh_token": ref, "grant_type": "refresh_token"}
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["access_token"]
    except urllib.error.HTTPError as e:
        print("token for %s failed: HTTP %s %s" % (prefix, e.code, e.read().decode()[:200]))
        return None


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
        raise RuntimeError("HTTP %s from %s: %s" % (e.code, path.split("?")[0], text[:300]))


def row(v):
    st = v.get("status") or {}
    sn = v.get("snippet") or {}
    stats = v.get("statistics") or {}
    return {
        "id": v.get("id"),
        "title": sn.get("title"),
        "privacyStatus": st.get("privacyStatus"),
        "uploadStatus": st.get("uploadStatus"),
        "publishAt": st.get("publishAt"),
        "publishedAt": sn.get("publishedAt"),
        "duration": (v.get("contentDetails") or {}).get("duration"),
        "views": stats.get("viewCount"),
        "madeForKids": st.get("selfDeclaredMadeForKids"),
        "tags": len(sn.get("tags") or []),
    }



SLOT_MINUTES = [(7, 0), (10, 0), (13, 0), (16, 0), (18, 30), (21, 0), (23, 30)]
ORDER = ["NOJOOM", "BW", "CASHCOMPASS", "CRAFTBITE", "SPECSCOPE", "FOCUSLAB", "WHYWORKS"]
STAGGER = {"NOJOOM": 0, "BW": 10, "CASHCOMPASS": 20, "CRAFTBITE": 30, "SPECSCOPE": 40, "FOCUSLAB": 50, "WHYWORKS": 60}
LATE_STEP = 2          # the 23:30 slot uses a 2 minute stagger per channel
STEP = 10              # every other slot shifts 10 minutes per channel
CAIRO_OFFSET = 2       # Egypt is UTC+2 in December
DAYS = 8


def slot_times(prefix, now_utc):
    """Future slot times (UTC) for one channel, nearest first, never past 23:59 Cairo."""
    ci = ORDER.index(prefix)
    today = (now_utc + datetime.timedelta(hours=CAIRO_OFFSET)).date()
    out = []
    for d in range(DAYS):
        day = today + datetime.timedelta(days=d)
        for (h, m) in SLOT_MINUTES:
            extra = ci * (LATE_STEP if (h, m) == (23, 30) else STEP)
            local = datetime.datetime.combine(day, datetime.time(h, m)) + datetime.timedelta(minutes=extra)
            if local.hour > 23 or (local.hour == 23 and local.minute > 59):
                continue
            utc = local - datetime.timedelta(hours=CAIRO_OFFSET)
            utc = utc.replace(tzinfo=datetime.timezone.utc)
            if utc < now_utc + datetime.timedelta(minutes=20):
                continue
            out.append(utc)
    return out


def do_plan():
    data = do_list()
    now = datetime.datetime.now(datetime.timezone.utc)
    plan = {}
    info = []
    for ch in data["channels"]:
        prefix = ch["prefix"]
        if prefix not in ORDER:
            continue
        vids = [v for v in data["videos"] if v.get("prefix") == prefix]
        todo = [v for v in vids if v.get("privacyStatus") != "public" and v.get("uploadStatus") == "processed"]
        if not todo:
            continue
        scheduled = sorted([v for v in todo if v.get("publishAt")], key=lambda v: v["publishAt"])
        unscheduled = sorted([v for v in todo if not v.get("publishAt")], key=lambda v: v.get("publishedAt") or "")
        ordered = scheduled + unscheduled
        slots = slot_times(prefix, now)
        entries = []
        for i, v in enumerate(ordered):
            if i >= len(slots):
                info.append({"prefix": prefix, "id": v["id"], "skipped": "no free slot inside %d days" % DAYS})
                continue
            when = slots[i].strftime("%Y-%m-%dT%H:%M:%SZ")
            entries.append({"id": v["id"], "publish_at": when})
            info.append({"prefix": prefix, "id": v["id"], "old": v.get("publishAt") or "none", "new": when,
                         "title": (v.get("title") or "")[:50]})
        if entries:
            plan[prefix] = entries
    return {"mode": "plan", "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "plan": plan, "assignments": info}


def do_list():
    count = int(os.environ.get("COUNT", "20"))
    out = {"mode": "list", "channels": [], "videos": []}
    for prefix in CHANNELS:
        tok = token(prefix)
        if not tok:
            out["channels"].append({"prefix": prefix, "skipped": "no credentials"})
            continue
        try:
            mine = api("/channels?part=snippet,contentDetails&mine=true", tok).get("items", [])
            if not mine:
                out["channels"].append({"prefix": prefix, "skipped": "no channel"})
                continue
            ch = mine[0]
            uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
            pl = api("/playlistItems?part=contentDetails&maxResults=%d&playlistId=%s" % (count, uploads), tok)
            vids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
            items = []
            if vids:
                data = api("/videos?part=" + PARTS + "&id=" + urllib.parse.quote(",".join(vids)), tok)
                items = [row(v) for v in data.get("items", [])]
            out["channels"].append({"prefix": prefix, "channelId": ch["id"],
                                    "channelTitle": ch["snippet"]["title"], "videos": len(items)})
            for it in items:
                it["prefix"] = prefix
            out["videos"].extend(items)
        except RuntimeError as e:
            out["channels"].append({"prefix": prefix, "error": str(e)})
    return out


def do_apply():
    plan_path = os.environ.get("PLAN_FILE", "uploader/reschedule_plan.json")
    if not os.path.exists(plan_path):
        sys.exit("plan file not found: %s" % plan_path)
    plan = json.load(open(plan_path, encoding="utf-8"))
    if isinstance(plan.get("plan"), dict):
        plan = plan["plan"]
    dry = (os.environ.get("DRY_RUN", "1").strip() or "1") != "0"
    out = {"mode": "apply", "plan": plan_path, "dry_run": dry, "channels": [], "videos": []}
    now = datetime.datetime.now(datetime.timezone.utc)
    for prefix, entries in plan.items():
        if not isinstance(entries, list):
            continue
        tok = token(prefix)
        if not tok:
            out["channels"].append({"prefix": prefix, "skipped": "no credentials"})
            continue
        mine = api("/channels?part=snippet&mine=true", tok).get("items", [])
        if not mine:
            out["channels"].append({"prefix": prefix, "skipped": "no channel"})
            continue
        ch_id = mine[0]["id"]
        out["channels"].append({"prefix": prefix, "channelId": ch_id, "channelTitle": mine[0]["snippet"]["title"]})
        for entry in entries:
            vid = (entry.get("id") or "").strip()
            want = (entry.get("publish_at") or "").strip()
            rec = {"id": vid, "prefix": prefix, "publish_at_wanted": want}
            if not vid or not want:
                rec["error"] = "missing id or publish_at"
                out["videos"].append(rec)
                continue
            try:
                when = datetime.datetime.strptime(want, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            except ValueError:
                rec["error"] = "publish_at must look like 2026-12-06T09:00:00Z"
                out["videos"].append(rec)
                continue
            if when < now - datetime.timedelta(minutes=5):
                rec["error"] = "publish_at is in the past; refusing"
                out["videos"].append(rec)
                continue
            item = (api("/videos?part=snippet,status&id=" + urllib.parse.quote(vid), tok).get("items") or [None])[0]
            if not item:
                rec["error"] = "video not found on this account"
                out["videos"].append(rec)
                continue
            if item["snippet"].get("channelId") != ch_id:
                rec["error"] = "belongs to %s, not this channel" % item["snippet"].get("channelId")
                out["videos"].append(rec)
                continue
            st = item["status"]
            rec["before"] = {"privacyStatus": st.get("privacyStatus"), "publishAt": st.get("publishAt"),
                             "uploadStatus": st.get("uploadStatus")}
            if st.get("privacyStatus") == "public":
                rec["error"] = "already public, left alone"
                out["videos"].append(rec)
                continue
            if st.get("uploadStatus") != "processed":
                rec["error"] = "not processed yet"
                out["videos"].append(rec)
                continue
            body = {k: st[k] for k in ("embeddable", "license", "publicStatsViewable", "selfDeclaredMadeForKids") if k in st}
            body.update({"privacyStatus": "private", "publishAt": want})
            if dry:
                rec["note"] = "dry run, nothing sent"
                rec["status_sent"] = body
                out["videos"].append(rec)
                continue
            try:
                api("/videos?part=status", tok, method="PUT", body={"id": vid, "status": body})
                after = (api("/videos?part=status&id=" + urllib.parse.quote(vid), tok).get("items") or [None])[0]
            except RuntimeError as e:
                rec["error"] = str(e)
                out["videos"].append(rec)
                continue
            got = (after or {}).get("status") or {}
            rec["after"] = {"privacyStatus": got.get("privacyStatus"), "publishAt": got.get("publishAt")}
            if (got.get("publishAt") or "") != want or got.get("privacyStatus") != "private":
                rec["error"] = "read-back does not match"
            if not rec.get("error"):
                try:
                    from uploader.schedule_register import record as record_schedule
                    record_schedule(vid, prefix, (item.get("snippet") or {}).get("title", ""), want,
                                    "uploader/video_reschedule.py (video-reschedule.yml apply)")
                except Exception as exc:  # the register must never break a reschedule
                    print("register: WARN %s" % exc)
            out["videos"].append(rec)
    return out


def main():
    mode = os.environ.get("MODE", "list").strip().lower()
    if mode == "list":
        result = do_list()
    elif mode == "plan":
        result = do_plan()
    elif mode == "apply":
        result = do_apply()
    else:
        sys.exit("bad MODE")
    text = json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True)
    os.makedirs("uploader/state", exist_ok=True)
    name = {"list": "last.json", "plan": "plan-generated.json", "apply": "last-reschedule.json"}[mode]
    with open("uploader/state/" + name, "w") as f:
        f.write(text + "\n")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("```json\n" + text + "\n```\n")
    print(text)
    bad = [v for v in result.get("videos", []) if v.get("error")]
    if mode == "apply" and bad:
        sys.exit("%d video(s) did not match what was intended" % len(bad))


if __name__ == "__main__":
    main()
