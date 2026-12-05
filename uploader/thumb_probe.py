"""Read-only: fetch the processed-file thumbnails of the three scheduled videos with each channel's own token and print them as base64."""
import base64, json, os, sys, urllib.error, urllib.parse, urllib.request

JOBS = [("SPECSCOPE", "UCAlm2UMRK0u4BFwCApV6MBA", "pY0Cae1XsxU"),
        ("CASHCOMPASS", "UC92ypg2KR1jh7OuVWyKIRpQ", "0_INnx0X_e8"),
        ("CRAFTBITE", "UCwNnH4H7Z7Hd3S_pSzmNHvw", "NbgTI0GcU9w")]


def get(url, token=None):
    h = {"Authorization": "Bearer " + token} if token else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


for key, chan, vid in JOBS:
    form = urllib.parse.urlencode({"client_id": os.environ["CRED_%s_ID" % key], "client_secret": os.environ["CRED_%s_SECRET" % key],
                                   "refresh_token": os.environ["CRED_%s_REFRESH" % key], "grant_type": "refresh_token"}).encode()
    tok = json.load(urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)))["access_token"]
    s, b = get("https://www.googleapis.com/youtube/v3/videos?part=snippet,status&id=" + vid, tok)
    v = json.loads(b)["items"][0]
    print("VIDEO", key, vid, "channel", v["snippet"]["channelId"], "privacy", v["status"]["privacyStatus"], "publishAt", v["status"].get("publishAt"))
    if v["snippet"]["channelId"] != chan:
        sys.exit("channel mismatch")
    urls = [(k, t["url"]) for k, t in v["snippet"].get("thumbnails", {}).items()]
    urls += [("n%d" % n, "https://i.ytimg.com/vi/%s/%d.jpg" % (vid, n)) for n in range(4)]
    for name, u in urls:
        for auth in (False, True):
            s, data = get(u, tok if auth else None)
            print("PROBE", key, name, "auth" if auth else "anon", s, len(data), u)
            if s == 200 and data:
                print("B64", key, name, "auth" if auth else "anon", base64.b64encode(data).decode())
                break
