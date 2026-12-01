"""Official central-bank sources (CBE, Bank of England), off by default and private runs only.

QA rules: only market/policy items from allow-lists, a story always needs its body read by the
evidence step (no headline-only stories), figures stay exact, the publisher is named in Arabic.
Enable with NEWSFLOW_OFFICIAL_SOURCES=true, or automatically in PRIVATE staging runs.
"""
from __future__ import annotations

import hashlib
import os
import re
from datetime import datetime, timezone, timedelta
from html import unescape
from urllib.request import Request, urlopen

BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")
CBE_LIST_URL = "https://www.cbe.org.eg/ar/news-publications/news"
CBE_BASE = "https://www.cbe.org.eg"
BOE_RSS = "https://www.bankofengland.co.uk/rss/news"
OFFICIAL_LOOKBACK_HOURS = 240  # official releases are rarer than news; the date stays on the story

CBE_MARKET_WORDS = (
    "الاحتياطيات", "الإحتياطيات", "الاحتياطي", "الإحتياطي", "لجنة السياسة النقدية", "سعر العائد", "أسعار العائد", "الفائدة", "التضخم",
    "ميزان المدفوعات", "السيولة", "الدين الخارجي", "الودائع", "سعر الصرف", "الجنيه", "الإقراض",
)
BOE_ALLOW = re.compile(
    r"monetary[- ]policy[- ](summary|committee|report)|financial[- ]policy[- ](committee|summary|record)"
    r"|\bfpc\b[- ](record|summary)|\bbank[- ]rate\b|interest[- ]rate",
    re.IGNORECASE,
)


BOE_EXCLUDE = re.compile(r"appointed|appointment|remit|dates for|call for|consultation", re.IGNORECASE)


def enabled() -> bool:
    if os.getenv("NEWSFLOW_OFFICIAL_SOURCES", "").strip().lower() == "true":
        return os.getenv("NEWSFLOW_PRIVATE_STAGING", "").strip().lower() == "true" or \
            os.getenv("NEWSFLOW_OFFICIAL_SOURCES_ANY_RUN", "").strip().lower() == "true"
    return False


def _get(url: str) -> str:
    request = Request(url, headers={"User-Agent": BROWSER_UA, "Accept-Language": "ar,en;q=0.8",
                                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    with urlopen(request, timeout=25) as response:  # noqa: S310 - fixed official hosts
        return response.read(3_000_000).decode("utf-8", errors="replace")


def _story(title: str, link: str, published: str, ts: float, source: str, category: str, summary: str = "") -> dict:
    return {
        "id": hashlib.sha256(link.encode()).hexdigest()[:12], "title": title, "link": link,
        "published": published, "published_ts": ts, "summary": summary[:280], "source": source,
        "category": category, "lookback_hours": OFFICIAL_LOOKBACK_HOURS, "official": True,
    }


def parse_cbe_list(html: str) -> list[dict]:
    out, seen = [], set()
    pattern = re.compile(
        r'<h3[^>]*class="post-title"[^>]*>\s*<a[^>]*href="(/ar/news-publications/news/(\d{4})/(\d\d)/(\d\d)/(\d\d)/(\d\d)/[^"]+)"[^>]*>(.*?)</a>',
        re.S)
    for href, y, mo, d, h, mi, raw_title in pattern.findall(html):
        title = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", raw_title))).strip()
        if not title or href in seen or not any(word in title for word in CBE_MARKET_WORDS):
            continue
        seen.add(href)
        try:
            when = datetime(int(y), int(mo), int(d), int(h), int(mi), tzinfo=timezone(timedelta(hours=2)))
        except ValueError:
            continue
        out.append(_story(title, CBE_BASE + href, when.isoformat(), when.timestamp(),
                          "البنك المركزي المصري", "اقتصاد مصر"))
    return out


def parse_boe_feed(entries) -> list[dict]:
    out = []
    for entry in entries:
        title = re.sub(r"\s+", " ", str(entry.get("title") or "")).strip()
        link = str(entry.get("link") or "").strip()
        if not title or not link or not BOE_ALLOW.search(f"{title} {link}") or BOE_EXCLUDE.search(title):
            continue
        struct = entry.get("published_parsed") or entry.get("updated_parsed")
        ts = datetime(*struct[:6], tzinfo=timezone.utc).timestamp() if struct else 0
        out.append(_story(title, link, str(entry.get("published", "")), ts, "Bank of England", "اقتصاد عالمي",
                          re.sub(r"<[^>]+>", " ", str(entry.get("summary") or ""))))
    return out


def fetch_official_stories() -> list[dict]:
    stories: list[dict] = []
    try:
        cbe = parse_cbe_list(_get(CBE_LIST_URL))
        print(f"[OFFICIAL_SOURCE] cbe items_after_allowlist={len(cbe)}")
        stories += cbe
    except Exception as exc:  # noqa: BLE001 - fail soft, the feed pool still works
        print(f"[OFFICIAL_SOURCE_BLOCKED] cbe {type(exc).__name__}")
    try:
        import feedparser
        boe = parse_boe_feed(feedparser.parse(BOE_RSS, agent=BROWSER_UA).entries[:60])
        print(f"[OFFICIAL_SOURCE] boe items_after_allowlist={len(boe)}")
        stories += boe
    except Exception as exc:  # noqa: BLE001
        print(f"[OFFICIAL_SOURCE_BLOCKED] boe {type(exc).__name__}")
    return stories
