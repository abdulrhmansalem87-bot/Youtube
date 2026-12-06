"""Print which channel every stored token actually belongs to.

For each secret triple (<PREFIX>_YOUTUBE_CLIENT_ID / _SECRET / _REFRESH, plus the
legacy YOUTUBE_CLIENT_ID / _SECRET / _REFRESH) this calls
channels?part=snippet,contentDetails,brandingSettings&mine=true and prints:

  secret prefix | channel id | channel title | handle | subscribers

Channel id, title and handle are public information; no token, id or secret is
printed. Prefixes with no token are listed as NO TOKEN so the missing ones are
obvious.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

PREFIXES = [
    "YOUTUBE",
    "BW_YOUTUBE",
    "CASHCOMPASS_YOUTUBE",
    "CRAFTBITE_YOUTUBE",
    "FOCUSLAB_YOUTUBE",
    "SPECSCOPE_YOUTUBE",
    "WHYWORKS_YOUTUBE",
]


def access_token(prefix):
    form = urllib.parse.urlencode(
        {
            "client_id": os.environ[prefix + "_CLIENT_ID"],
            "client_secret": os.environ[prefix + "_CLIENT_SECRET"],
            "refresh_token": os.environ[prefix + "_REFRESH"],
            "grant_type": "refresh_token",
        }
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())["access_token"], None
    except urllib.error.HTTPError as e:
        return None, "token endpoint HTTP %s" % e.code
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:120]


def get(path, token):
    req = urllib.request.Request(
        "https://www.googleapis.com/youtube/v3/" + path,
        headers={"Authorization": "Bearer " + token},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:160]}


rows = []
missing = []
for prefix in PREFIXES:
    have = all((os.environ.get(prefix + s) or "").strip() for s in ("_CLIENT_ID", "_CLIENT_SECRET", "_REFRESH"))
    if not have:
        rows.append((prefix, "NO TOKEN", "-", "-", "-"))
        missing.append(prefix)
        continue
    tok, err = access_token(prefix)
    if not tok:
        rows.append((prefix, "TOKEN FAILED", err or "-", "-", "-"))
        continue
    status, data = get("channels?part=snippet,contentDetails,brandingSettings&mine=true", tok)
    if status != 200 or not data.get("items"):
        rows.append((prefix, "API ERROR", "HTTP %s" % status, "-", "-"))
        continue
    ch = data["items"][0]
    sn = ch["snippet"]
    handle = sn.get("customUrl") or "-"
    subs = (ch.get("statistics") or {}).get("subscriberCount", "-")
    rows.append((prefix, ch["id"], sn.get("title", "-"), handle, subs))

w = [max(len(str(r[i])) for r in rows + [("secret prefix", "channel id", "channel title", "handle", "subs")]) for i in range(5)]
head = ("secret prefix", "channel id", "channel title", "handle", "subs")
print(" | ".join(h.ljust(w[i]) for i, h in enumerate(head)))
print("-+-".join("-" * x for x in w))
for r in rows:
    print(" | ".join(str(c).ljust(w[i]) for i, c in enumerate(r)))
print()
print("no token for:", ", ".join(missing) if missing else "none")
