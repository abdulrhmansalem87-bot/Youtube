"""One place to get a channel's refresh token, whichever store holds it.

    from uploader.token_store import load, access_token
    refresh = load("nojoom")          # the refresh token, no encryption details
    token, error = access_token("nojoom")   # a fresh access token, or (None, reason)

Where a token comes from, in order:
  1. config/tokens/<channel>.enc - the file this repo's own consent flow wrote, encrypted
     with TOKEN_STORE_KEY. Newest, so it wins when it exists.
  2. the repo secret <PREFIX>_YOUTUBE_REFRESH - the older per-channel tokens.

Callers never see which one answered. Nothing here prints a token.
"""
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

# channel name -> secret prefix (the secret is <PREFIX>_CLIENT_ID / _CLIENT_SECRET / _REFRESH)
CHANNELS = {
    "nojoom": "YOUTUBE",
    "bytewatch": "BW_YOUTUBE",
    "cashcompass": "CASHCOMPASS_YOUTUBE",
    "craftbite": "CRAFTBITE_YOUTUBE",
    "focuslab": "FOCUSLAB_YOUTUBE",
    "specscope": "SPECSCOPE_YOUTUBE",
    "whyworks": "WHYWORKS_YOUTUBE",
    "garagesense": "GARAGESENSE_YOUTUBE",
    "scribblepals": "SCRIBBLEPALS_YOUTUBE",
}

TOKENS_DIR = Path(__file__).resolve().parent.parent / "config" / "tokens"


class TokenStoreError(RuntimeError):
    """No usable token for this channel."""


def channels():
    """Every channel name this repo can produce a token for."""
    return sorted(CHANNELS)


def _from_file(channel):
    path = TOKENS_DIR / (channel + ".enc")
    if not path.exists():
        return None
    key = (os.environ.get("TOKEN_STORE_KEY") or "").strip()
    if not key:
        raise TokenStoreError("TOKEN_STORE_KEY is not set; cannot read " + path.name)
    with tempfile.NamedTemporaryFile("w", delete=False) as out:
        tmpname = out.name
    try:
        subprocess.run(
            ["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-salt", "-base64", "-A",
             "-pass", "env:TOKEN_STORE_KEY", "-in", str(path), "-out", tmpname],
            check=True, capture_output=True,
        )
        return Path(tmpname).read_text(encoding="utf-8").strip() or None
    finally:
        try:
            os.unlink(tmpname)
        except OSError:
            pass


def _from_secret(channel):
    prefix = CHANNELS.get(channel)
    if not prefix:
        return None
    value = (os.environ.get(prefix + "_REFRESH") or "").strip()
    return value or None


def load(channel):
    """The refresh token for one channel. Raises TokenStoreError when there is none."""
    name = (channel or "").strip().lower()
    if name not in CHANNELS:
        raise TokenStoreError("unknown channel %r; known: %s" % (channel, ", ".join(channels())))
    token = _from_file(name)
    if token:
        return token
    token = _from_secret(name)
    if token:
        return token
    raise TokenStoreError("no token for %s (no %s.enc and no %s_REFRESH)" % (name, name, CHANNELS[name]))


def _refresh_and_source(channel):
    """(refresh_token, "file" | "secret"), or (None, reason)."""
    token = _from_file(channel)
    if token:
        return token, "file"
    token = _from_secret(channel)
    if token:
        return token, "secret"
    return None, "no token"


def access_token(channel):
    """Refresh and return (access_token, None), or (None, reason)."""
    name = (channel or "").strip().lower()
    prefix = CHANNELS.get(name)
    if not prefix:
        return None, "unknown channel"
    try:
        refresh, source = _refresh_and_source(name)
    except TokenStoreError as e:
        return None, str(e)
    except Exception as e:  # noqa: BLE001 - a broken enc file must not crash the caller
        return None, str(e)[:150]
    if not refresh:
        return None, "no token for %s (no %s.enc and no %s_REFRESH)" % (name, name, prefix)
    if source == "file":
        # config/tokens/<channel>.enc is written by uploader/oauth_exchange.py, which
        # mints the refresh token with the Web client (OAUTH_CLIENT_ID / _SECRET).
        # A refresh token only works with the client that created it.
        client_id = (os.environ.get("OAUTH_CLIENT_ID") or "").strip()
        client_secret = (os.environ.get("OAUTH_CLIENT_SECRET") or "").strip()
        if not client_id or not client_secret:
            return None, "the enc token needs OAUTH_CLIENT_ID / OAUTH_CLIENT_SECRET"
    else:
        client_id = (os.environ.get(prefix + "_CLIENT_ID") or "").strip()
        client_secret = (os.environ.get(prefix + "_CLIENT_SECRET") or "").strip()
        if not client_id or not client_secret:
            return None, "no client id/secret for " + prefix
    form = urllib.parse.urlencode(
        {"client_id": client_id, "client_secret": client_secret,
         "refresh_token": refresh, "grant_type": "refresh_token"}
    ).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=form, method="POST")
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())["access_token"], None
    except urllib.error.HTTPError as e:
        return None, "token HTTP %s %s" % (e.code, e.read().decode()[:200])
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:150]
