"""Which channels accept a custom thumbnail? Probes with a 1x1 png so nothing is set.

For each channel whose CRED_<PREFIX>_ID/_SECRET/_REFRESH is in the environment: take its
newest upload and call thumbnails.set with a 1x1 png. YouTube rejects images under
1280x720, so 403 forbidden = channel not eligible, 400 = eligible (the 1x1 was refused).
"""
import base64, json, os, urllib.error, urllib.parse, urllib.request

CHANNELS = {
    "nojoom": "YOUTUBE", "bytewatch": "BW_YOUTUBE", "cashcompass": "CASHCOMPASS_YOUTUBE",
    "craftbite": "CRAFTBITE_YOUTUBE", "focuslab": "FOCUSLAB_YOUTUBE",
    "specscope": "SPECSCOPE_YOUTUBE", "whyworks": "WHYWORKS_YOUTUBE",
    "garagesense": "GARAGESENSE_YOUTUBE", "scribblepals": "SCRIBBLEPALS_YOUTUBE",
}
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def call(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def token(p):
    cid, csec, ref = (os.environ.get(p + s, "").strip() for s in ("_CLIENT_ID", "_CLIENT_SECRET", "_REFRESH"))
    if not (cid and csec and ref):
        return None, "no credentials"
    body = urllib.parse.urlencode({"client_id": cid, "client_secret": csec, "refresh_token": ref, "grant_type": "refresh_token"}).encode()
    st, tx = call("https://oauth2.googleapis.com/token", body, {"Content-Type": "application/x-www-form-urlencoded"}, "POST")
    return (json.loads(tx).get("access_token"), None) if st == 200 else (None, "token %s" % st)


def probe(name, prefix):
    tok, err = token(prefix)
    if not tok:
        return print("%-14s SKIP %s" % (name, err))
    auth = {"Authorization": "Bearer " + tok}
    st, tx = call("https://www.googleapis.com/youtube/v3/channels?part=contentDetails&mine=true", headers=auth)
    if st != 200:
        return print("%-14s SKIP channels %s" % (name, st))
    items = json.loads(tx).get("items") or []
    if not items:
        return print("%-14s SKIP no channel" % name)
    pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    st, tx = call("https://www.googleapis.com/youtube/v3/playlistItems?part=snippet&maxResults=1&playlistId=" + pl, headers=auth)
    vids = (json.loads(tx).get("items") or []) if st == 200 else []
    if not vids:
        return print("%-14s SKIP no uploads" % name)
    vid = vids[0]["snippet"]["resourceId"]["videoId"]
    b = "----probe"
    body = b"".join([("--%s\r\nContent-Type: image/png\r\n\r\n" % b).encode(), PNG, ("\r\n--%s--\r\n" % b).encode()])
    h = dict(auth)
    h["Content-Type"] = "multipart/related; boundary=" + b
    st, tx = call("https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId=%s&uploadType=multipart" % vid, body, h, "POST")
    reason = ""
    try:
        reason = (json.loads(tx).get("error", {}).get("errors") or [{}])[0].get("reason", "")
    except Exception:
        pass
    verdict = "NO  (not eligible)" if (st == 403 and "forbidden" in reason) else ("YES (eligible)" if st == 400 else "UNKNOWN")
    print("%-14s %s http=%s reason=%s video=%s" % (name, verdict, st, reason or "-", vid))


for name, prefix in CHANNELS.items():
    probe(name, prefix)
