"""Turn one OAuth authorization code into a stored refresh token for one channel.

Inputs (environment):
  CHANNEL          nojoom | bytewatch | cashcompass
  OAUTH_CODE       the authorization code from the consent page (a repo secret)
  OAUTH_CLIENT_ID / OAUTH_CLIENT_SECRET   the Web client
  TOKEN_STORE_KEY  passphrase used to encrypt the refresh token at rest
  PROBE_VIDEO_ID   optional: a video id to send a no-op update to, to prove write scope

What it does:
  1. exchanges the code for tokens
  2. prints the scope that was actually granted
  3. prints the id and title of the channel the token belongs to (mine=true)
  4. encrypts the refresh token into config/tokens/<channel>.enc and commits nothing itself
     (the workflow commits that file)
  5. if PROBE_VIDEO_ID is set, sends an update with the video's own current values and
     prints the HTTP result, which proves whether the token can write

The refresh token itself is never printed and never written anywhere in clear.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

NAMES = ("nojoom", "bytewatch", "cashcompass")
REDIRECT = "https://abdulrhmansalem87-bot.github.io/Youtube/oauth.html"

# Every snippet field the video already has goes back on any write. The API clears a
# snippet field you leave out, which is how a "no-op" update wipes tags.
SNIPPET_FIELDS = ("title", "description", "tags", "categoryId", "defaultLanguage", "defaultAudioLanguage")


def token_request(form):
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        sys.exit("token endpoint HTTP %s: %s" % (e.code, e.read().decode()[:300]))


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
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:300]}


channel = (os.environ.get("CHANNEL") or "").strip().lower()
if channel not in NAMES:
    sys.exit("CHANNEL must be one of: " + ", ".join(NAMES))
code = (os.environ.get("OAUTH_CODE") or "").strip()
if not code:
    sys.exit("OAUTH_CODE is empty")

out = token_request(
    {
        "code": code,
        "client_id": os.environ["OAUTH_CLIENT_ID"],
        "client_secret": os.environ["OAUTH_CLIENT_SECRET"],
        "redirect_uri": REDIRECT,
        "grant_type": "authorization_code",
    }
)
refresh = out.get("refresh_token")
access = out.get("access_token")
if not refresh or not access:
    sys.exit("no refresh_token in the response (keys: %s)" % sorted(out.keys()))
print("::add-mask::" + refresh)
print("scope:", out.get("scope"))
print("refresh_token: received (not printed)")

status, chans = api("channels?part=snippet&mine=true", access)
if status != 200 or not chans.get("items"):
    sys.exit("channels mine=true failed: HTTP %s %s" % (status, json.dumps(chans)[:200]))
mine = chans["items"][0]
print("token channel:", mine["id"], "|", mine["snippet"]["title"])

key = os.environ["TOKEN_STORE_KEY"]
os.makedirs("config/tokens", exist_ok=True)
path = "config/tokens/%s.enc" % channel
with tempfile.NamedTemporaryFile("w", delete=False) as tmp:
    tmp.write(refresh)
    tmpname = tmp.name
subprocess.run(
    ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
     "-pass", "env:TOKEN_STORE_KEY", "-in", tmpname, "-out", path],
    check=True,
)
os.unlink(tmpname)
print("stored encrypted:", path, os.path.getsize(path), "bytes")

probe = (os.environ.get("PROBE_VIDEO_ID") or "").strip()
if probe:
    st, item = api("videos?part=snippet,status&id=" + probe, access)
    if st != 200 or not item.get("items"):
        print("PROBE read failed: HTTP", st, json.dumps(item)[:200])
    else:
        v = item["items"][0]
        before = {k: v["snippet"][k] for k in SNIPPET_FIELDS if k in v["snippet"]}
        st2, res = api("videos?part=snippet", access, "PUT", {"id": probe, "snippet": before})
        st3, after_item = api("videos?part=snippet&id=" + probe, access)
        after = after_item["items"][0]["snippet"] if st3 == 200 and after_item.get("items") else {}
        print("PROBE update HTTP", st2, "on", probe, "privacy", v["status"].get("privacyStatus"),
              "->", "OK (token can write)" if st2 == 200 else json.dumps(res)[:200])
        print("PROBE fields sent:", ",".join(sorted(before)),
              "| tags", len(before.get("tags") or []), "->", len(after.get("tags") or []) if after else "?")
        changed = [k for k in SNIPPET_FIELDS if k in before and after and before[k] != after.get(k)]
        if changed:
            print("PROBE CHANGED", ",".join(changed))
