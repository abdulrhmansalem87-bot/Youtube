"""Set the description (and optionally the title) of existing videos.

Two optional JSON maps, both keyed by video id:
  DESC_FILE    full description: title line, body, blank line, sources block last
  TITLES_FILE  a new title for that video; ids not listed keep their current title
Privacy and publishAt are never touched.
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
        sys.exit("HTTP %s on %s: %s" % (e.code, path, e.read().decode()[:400]))

def token():
    form = urllib.parse.urlencode({"client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
                                   "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form)) as r:
        return json.loads(r.read())["access_token"]

def block(desc):
    lines = desc.split("\n")
    for i, line in enumerate(lines):
        if line.strip() in ("المصادر:", "المصدر:"):
            return lines[0], lines[i:i + 4]
    return lines[0], []

desc_file = os.environ.get("DESC_FILE") or "uploader/descriptions_cashcompass.json"
titles_file = os.environ.get("TITLES_FILE") or ""
expected = os.environ["EXPECTED_CHANNEL_ID"]
new = json.load(open(desc_file, encoding="utf-8"))
titles = {}
if titles_file and os.path.exists(titles_file):
    titles = json.load(open(titles_file, encoding="utf-8"))
    print("titles file:", titles_file, "entries:", len(titles))
tok = token()
for vid, text in new.items():
    cur = api("videos?part=snippet,status&id=" + vid, tok)
    if not cur.get("items"):
        sys.exit("no video " + vid)
    item = cur["items"][0]
    snip = item["snippet"]
    if snip["channelId"] != expected:
        sys.exit("channel mismatch on %s: %s" % (vid, snip["channelId"]))
    want_title = titles.get(vid, snip["title"])
    print("BEFORE", vid, "privacy", item["status"]["privacyStatus"], "title", snip["title"])
    print("BEFORE-FIRST", vid, snip.get("description", "").split("\n")[0])
    body = {"id": vid, "snippet": {"title": want_title, "categoryId": snip.get("categoryId", "27"), "description": text}}
    api("videos?part=snippet", tok, "PUT", body)
    back = api("videos?part=snippet,status&id=" + vid, tok)["items"][0]
    first, src = block(back["snippet"].get("description", ""))
    print("AFTER", vid, "privacy", back["status"]["privacyStatus"], "publishAt", back["status"].get("publishAt"),
          "len", len(back["snippet"]["description"]))
    print("AFTER-TITLE", vid, back["snippet"]["title"])
    print("AFTER-FIRST", vid, first)
    for line in src:
        print("AFTER-SRC", vid, line)
