"""Read and restore video tags without touching anything else.

Every write here starts with a full read of the video in the same run, and the update
sends back every writable snippet field the video already has - title, description,
tags, categoryId, defaultLanguage, defaultAudioLanguage - so nothing is dropped.

  python uploader/tag_tool.py --audit                    # every channel: id, tag count, title
  python uploader/tag_tool.py --audit --channel nojoom   # one channel only
  python uploader/tag_tool.py --channel nojoom --video-id ID --tags "الذهب,سعر الذهب,مصر"
  python uploader/tag_tool.py --channel nojoom --video-id ID          # just show the current tags
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

from token_store import access_token, channels as all_channels

SNIPPET_FIELDS = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")


def call(path, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/" + path,
        data=data,
        method=method,
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            err = json.loads(raw).get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason", "")
            return e.code, {"msg": "%s %s" % (err.get("status", ""), reason), "detail": err.get("message", "")[:160]}
        except Exception:  # noqa: BLE001
            return e.code, {"msg": raw[:160], "detail": ""}


def full_snippet(token, video_id):
    """Read the video once. Returns (snippet_for_update, current_snippet) or raises."""
    st, v = call("videos?part=snippet&id=" + video_id, token)
    if st != 200 or not v.get("items"):
        raise SystemExit("read failed for %s: HTTP %s %s" % (video_id, st, v.get("msg", "")))
    current = v["items"][0]["snippet"]
    body = {k: current[k] for k in SNIPPET_FIELDS if k in current}
    return body, current


def update(token, video_id, body):
    """Write only after a successful read in this same call."""
    fresh, _ = full_snippet(token, video_id)
    fresh.update(body)
    st, res = call("videos?part=snippet", token, "PUT", {"id": video_id, "snippet": fresh})
    return st, res


def audit(channel=None):
    names = [channel] if channel else all_channels()
    print("%-12s %-13s %-5s %s" % ("channel", "video", "tags", "title"))
    for name in names:
        token, err = access_token(name)
        if not token:
            print("%-12s %-13s %-5s %s" % (name, "-", "-", "NO TOKEN: " + str(err)))
            continue
        st, ch = call("channels?part=contentDetails&mine=true", token)
        if st != 200 or not ch.get("items"):
            print("%-12s %-13s %-5s %s" % (name, "-", "-", "CHANNEL FAIL HTTP %s" % st))
            continue
        uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        st, pl = call("playlistItems?part=contentDetails&maxResults=50&playlistId=" + uploads, token)
        if st != 200:
            print("%-12s %-13s %-5s %s" % (name, "-", "-", "PLAYLIST FAIL HTTP %s" % st))
            continue
        ids = [i["contentDetails"]["videoId"] for i in pl.get("items", [])]
        for start in range(0, len(ids), 50):
            chunk = ids[start:start + 50]
            st, vids = call("videos?part=snippet&id=" + ",".join(chunk), token)
            if st != 200:
                print("%-12s %-13s %-5s %s" % (name, "-", "-", "VIDEOS FAIL HTTP %s" % st))
                continue
            for v in vids.get("items", []):
                snip = v["snippet"]
                n = len(snip.get("tags") or [])
                print("%-12s %-13s %-5s %s" % (name, v["id"], n, snip.get("title", "")[:60]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", action="store_true")
    ap.add_argument("--channel")
    ap.add_argument("--video-id")
    ap.add_argument("--tags", help="comma separated tags to set")
    args = ap.parse_args()

    if args.audit:
        audit(args.channel)
        return
    if not args.channel or not args.video_id:
        ap.error("--channel and --video-id are required unless --audit")
    token, err = access_token(args.channel)
    if not token:
        raise SystemExit("no token for %s: %s" % (args.channel, err))
    body, current = full_snippet(token, args.video_id)
    print("before: tags=%d %s" % (len(current.get("tags") or []), current.get("tags") or []))
    if not args.tags:
        return
    tags = [t.strip() for t in args.tags.split(",") if t.strip()]
    if len(tags) > 15:
        raise SystemExit("at most 15 tags")
    st, res = update(token, args.video_id, {"tags": tags})
    if st != 200:
        raise SystemExit("update failed: HTTP %s %s %s" % (st, res.get("msg", ""), res.get("detail", "")))
    _, after = full_snippet(token, args.video_id)
    print("after:  tags=%d %s" % (len(after.get("tags") or []), after.get("tags") or []))
    print("title unchanged:", after.get("title") == current.get("title"),
          "| description unchanged:", after.get("description") == current.get("description"))


if __name__ == "__main__":
    sys.exit(main())
