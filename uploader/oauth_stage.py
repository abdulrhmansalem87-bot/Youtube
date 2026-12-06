"""Stage and promote a new OAuth grant for one channel.

MODE=stage    exchange OAUTH_CODE, verify channel + scopes + Analytics, save <channel>.staged.enc
MODE=promote  decrypt <channel>.staged.enc, verify again, then replace <channel>.enc and drop the staged file

The working token is never replaced unless every check passes. No token, code or secret is printed.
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
WRITE = {
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtubepartner",
}
UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
TOKENS = "config/tokens"


def fail(msg):
    print("OAUTH FAILED:", msg)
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
        reason = ""
        if isinstance(err, dict):
            items = err.get("errors") or []
            reason = items[0].get("reason", "") if items else str(err.get("status", ""))
        return e.code, {"reason": reason}


def refresh_exchange(refresh):
    form = urllib.parse.urlencode({
        "client_id": os.environ["OAUTH_CLIENT_ID"],
        "client_secret": os.environ["OAUTH_CLIENT_SECRET"],
        "refresh_token": refresh,
        "grant_type": "refresh_token",
    }).encode()
    st, out = call("https://oauth2.googleapis.com/token", data=form)
    if st != 200 or not out.get("access_token"):
        fail("refresh exchange HTTP %s %s" % (st, out.get("reason", "")))
    return out["access_token"], set((out.get("scope") or "").split())


def verify(access, scopes, channel):
    print("GRANTED_SCOPES", " ".join(sorted(scopes)))
    st, ch = call("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true", access)
    if st != 200 or not ch.get("items"):
        fail("channel lookup HTTP %s" % st)
    cid = ch["items"][0]["id"]
    print("TOKEN_CHANNEL", cid, ch["items"][0]["snippet"].get("title", ""))
    if cid != EXPECTED[channel]:
        fail("wrong channel selected, nothing changed")
    if not scopes & WRITE:
        fail("no videos.update scope, nothing changed")
    if UPLOAD not in scopes:
        fail("upload scope missing, nothing changed")
    if ANALYTICS not in scopes:
        print("ANALYTICS_SCOPE missing, continuing: writes do not need it")
    query = urllib.parse.urlencode({
        "ids": "channel==MINE",
        "startDate": "2026-11-29",
        "endDate": "2026-12-05",
        "metrics": "views,estimatedMinutesWatched,averageViewDuration",
    })
    st, report = call("https://youtubeanalytics.googleapis.com/v2/reports?" + query, access)
    print("ANALYTICS HTTP", st)
    if st != 200:
        print("ANALYTICS not usable (%s), continuing: writes do not need it" % report.get("reason", ""))
        return
    print("ANALYTICS_COLUMNS", json.dumps(report.get("columnHeaders", [])))
    print("ANALYTICS_ROWS", json.dumps(report.get("rows", [])[:10]))


def decrypt(path):
    with tempfile.NamedTemporaryFile("w", delete=False) as out:
        tmp = out.name
    try:
        subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
             "-pass", "env:TOKEN_STORE_KEY", "-in", path, "-out", tmp],
            check=True, capture_output=True)
        return open(tmp, encoding="utf-8").read().strip()
    finally:
        os.unlink(tmp)


def encrypt(refresh, path):
    with tempfile.NamedTemporaryFile("w", delete=False) as out:
        tmp = out.name
    try:
        out_f = open(tmp, "w", encoding="utf-8")
        out_f.write(refresh)
        out_f.close()
        subprocess.run(
            ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
             "-pass", "env:TOKEN_STORE_KEY", "-in", tmp, "-out", path],
            check=True)
    finally:
        os.unlink(tmp)


def main():
    mode = (os.environ.get("MODE") or "stage").strip().lower()
    channel = (os.environ.get("CHANNEL") or "").strip().lower()
    if channel not in EXPECTED:
        fail("CHANNEL must be nojoom or bytewatch")
    if mode not in ("stage", "promote"):
        fail("MODE must be stage or promote")
    os.makedirs(TOKENS, exist_ok=True)
    staged = "%s/%s.staged.enc" % (TOKENS, channel)
    working = "%s/%s.enc" % (TOKENS, channel)

    if mode == "stage":
        code = (os.environ.get("OAUTH_CODE") or "").strip()
        if not code:
            fail("OAUTH_CODE is empty, nothing changed")
        st, out = call("https://oauth2.googleapis.com/token", data=urllib.parse.urlencode({
            "code": code,
            "client_id": os.environ["OAUTH_CLIENT_ID"],
            "client_secret": os.environ["OAUTH_CLIENT_SECRET"],
            "redirect_uri": REDIRECT,
            "grant_type": "authorization_code",
        }).encode())
        if st != 200:
            fail("token exchange HTTP %s %s" % (st, out.get("reason", "")))
        refresh = out.get("refresh_token")
        access = out.get("access_token")
        if not refresh or not access:
            fail("no refresh token returned, nothing changed")
        print("::add-mask::" + refresh)
        verify(access, set((out.get("scope") or "").split()), channel)
        encrypt(refresh, staged)
        print("STAGED_OK %s (working token untouched)" % staged)
        return 0

    if not os.path.exists(staged):
        fail("no staged token at %s, run stage first" % staged)
    refresh = decrypt(staged)
    if not refresh:
        fail("staged token is empty")
    print("::add-mask::" + refresh)
    access, scopes = refresh_exchange(refresh)
    verify(access, scopes, channel)
    encrypt(refresh, working)
    os.unlink(staged)
    print("PROMOTED_OK %s replaced and re-verified" % working)
    return 0


if __name__ == "__main__":
    sys.exit(main())
