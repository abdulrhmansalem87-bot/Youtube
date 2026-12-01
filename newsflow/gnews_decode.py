"""Decode Google News RSS redirect links (news.google.com/rss/articles/<id>) to the publisher URL.

Old-style ids embed the URL in base64. Newer ids need one batchexecute call. Free, stdlib only,
fails closed (returns "") so callers keep the aggregator link and the existing validators decide.
"""
from __future__ import annotations

import base64
import json
import re
import time
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
_cache: dict[str, str] = {}


def is_google_news_link(url: str) -> bool:
    p = urlparse(str(url or ""))
    return (p.hostname or "").lower() == "news.google.com" and "/articles/" in p.path


def _article_id(url: str) -> str:
    return urlparse(url).path.rstrip("/").split("/")[-1]


def _decode_embedded(art_id: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(art_id + "=" * (-len(art_id) % 4))
    except Exception:
        return ""
    text = raw.decode("latin-1", errors="ignore")
    if text.startswith("\x08\x13\x22"):
        text = text[3:]
    m = re.search(r"https?://[\x21-\x7e]+", text)
    if m and "AU_yqL" not in text[:8]:
        url = m.group(0)
        return url if (urlparse(url).hostname or "") else ""
    return ""


def _decode_remote(art_id: str, timeout: int = 15) -> str:
    page = urlopen(Request(f"https://news.google.com/rss/articles/{art_id}",
                           headers={"User-Agent": UA}), timeout=timeout).read().decode("utf-8", "replace")
    sg = re.search(r'data-n-a-sg="([^"]+)"', page)
    ts = re.search(r'data-n-a-ts="([^"]+)"', page)
    if not sg or not ts:
        return ""
    inner = ('["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en",null,1,null,null,null,null,null,0,1],'
             '"X","X",1,[1,1,1],1,1,null,0,0,null,0],"%s",%s,"%s"]' % (art_id, ts.group(1), sg.group(1)))
    body = "f.req=" + quote(json.dumps([[["Fbv4je", inner, None, "generic"]]]))
    req = Request("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=body.encode(),
                  headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8", "User-Agent": UA})
    resp = urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    parsed = json.loads(resp.split("\n\n", 1)[1])
    url = json.loads(parsed[0][2])[1]
    return str(url or "")


def decode_google_news_url(url: str) -> str:
    """Return the publisher URL for a Google News article link, or "" when it cannot be decoded."""
    if not is_google_news_link(url):
        return ""
    art_id = _article_id(url)
    if art_id in _cache:
        return _cache[art_id]
    result = ""
    for attempt in range(4):
        try:
            result = _decode_embedded(art_id) or _decode_remote(art_id)
            break
        except Exception:
            result = ""
            time.sleep(1.5 * (attempt + 1))  # Google answers 429 when bursts are too fast
    else:
        return ""  # transient failure: do not cache, caller keeps the aggregator link
    p = urlparse(result)
    if p.scheme not in {"http", "https"} or not p.hostname or p.hostname.lower().endswith("news.google.com"):
        result = ""
    _cache[art_id] = result
    return result
