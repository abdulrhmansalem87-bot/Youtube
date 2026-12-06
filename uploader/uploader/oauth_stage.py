"""Stage a new OAuth grant for one channel without touching the working token.

Exchanges OAUTH_CODE, checks the token belongs to EXPECTED_CHANNEL_ID, checks the granted scopes,
runs a read-only Analytics check, and only then saves config/tokens/<channel>.staged.enc.
The working <channel>.enc and the secrets are never changed here. No token or code is printed.
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

REDIRECT = "https://abdulrhmansalem87-bot.github.io/Youtube/oauth.html"
EXPECTED = {"nojoom": "UCVblnk8Gg2eWhB5-6KN-RZw", "bytewatch": "UC1mu2hpYay3zg8BrhcfPnOQ"}
WRITE = {"https://www.googleapis.com/auth/youtube", "https://www.googleapis.com/auth/youtube.force-ssl"}
ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"


def fail(msg):
    print("STAGE FAILED:", msg)
    sys.exit(1)


def call(url, token=None, data=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get("error", {})
        except Exception:  # noqa: BLE001
            err = {}
        reasons = err.get("errors", [{}])[0].get("reason", "") if isinstance(err, dict) else ""
        return e.code, {"reason": reasons or str(err)[:80]}


channel = (os.environ.get("CHANNEL") or "").strip().lower()
if channel not in EXPECTED:
    fail("CHANNEL must be nojoom or bytewatch")
code = (os.environ.get("OAUTH_CODE") or "").strip()
if not code:
    fail("OAUTH_CODE is empty")
st, out = call("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
    "code": code, "client_id": os.environ["OAUTH_CLIENT_ID"], "client_secret": os.environ["OAUTH_CLIENT_SECRET"],
    "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode())
if st != 200:
    fail("token exchange HTTP %s %s" % (st, out.get("reason", "")))
refresh, access = out.get("refresh_token"), out.get("access_token")
if not refresh or not access:
    fail("no refresh token returned")
print("::add-mask::" + refresh)
scopes = set((out.get("scope") or "").split())
print("GRANTED_SCOPES", " ".join(sorted(scopes)))
st, ch = call("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", access)
if st != 200 or not ch.get("items"):
    fail("channel lookup HTTP %s" % st)
cid = ch["items"][0]["id"]
print("TOKEN_CHANNEL", cid, ch["items"][0]["snippet"].get("title", ""))
if cid != EXPECTED[channel]:
    fail("wrong channel selected, nothing staged")
if not scopes & WRITE or ANALYTICS not in scopes or "https://www.googleapis.com/auth/youtube.upload" not in scopes:
    fail("required scopes missing, nothing staged")
q = urllib.parse.urlencode({"ids": "channel==MINE", "startDate": "2026-11-29", "endDate": "2026-12-05",
                            "metrics": "views,estimatedMinutesWatched,averageViewDuration"})
st, rep = call("https://youtubeanalytics.googleapis.com/v2/reports?" + q, access)
print("ANALYTICS HTTP", st)
if st != 200:
    fail("analytics check rejected %s" % rep.get("reason", ""))
print("ANALYTICS_COLUMNS", json.dumps(rep.get("columnHeaders", [])))
print("ANALYTICS_ROWS", json.dumps(rep.get("rows", [])[:10]))
with tempfile.NamedTemporaryFile("w", delete=False) as tmp:
    tmp.write(refresh)
    name = tmp.name
os.makedirs("config/tokens", exist_ok=True)
subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A", "-pass", "env:TOKEN_STORE_KEY",
                "-in", name, "-out", "config/tokens/%s.staged.enc" % channel], check=True)
os.unlink(name)
print("STAGED_OK config/tokens/%s.staged.enc; working token unchanged" % channel)
