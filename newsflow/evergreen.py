"""Evergreen explainer stories. A reviewed topic library (evergreen_topics.json) goes in, the same story/plan objects the
Short and long renderers already read come out. No LLM call and no news discovery: the Arabic text is the fixed,
human-reviewed script of the topic, written only from one official page.

Fail closed: a topic with a non-official source host, Latin letters in anything spoken or shown, a missing field, or a
script outside the length window raises EvergreenError and no story is built.
Mode switch: NEWSFLOW_MODE=evergreen. Topic: NEWSFLOW_EVERGREEN_TOPIC=<id> (default: the first topic in the file).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

TOPICS_FILE = Path(__file__).with_name("evergreen_topics.json")
OFFICIAL_HOSTS = ("cbe.org.eg", "nbe.com.eg", "mof.gov.eg", "eta.gov.eg", "capmas.gov.eg", "fra.gov.eg", "ecsd.org.eg", "sama.gov.sa")
STYLE_WPS = {"A": 2.3, "B": 2.0, "C": 1.8}
MIN_SECONDS, MAX_SECONDS = 20.0, 60.0  # Shorts ceiling raised to 60s for sourced detail
MAX_TITLE = 60
# Owner policy (4 Dec): the channel explains things that stay true; it does not cover events. A title or
# hook anchored to a day is news, so the topic is refused even when its source is official.
NEWS_ANCHOR = re.compile(
    r"يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر"
    r"|اليوم|أمس|غدا|غداً|الأسبوع الماضي|هذا الأسبوع|الشهر الماضي|هذا الشهر|عاجل|20\d\d"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|november|december|breaking|today|yesterday)\b",
    re.I,
)
REQUIRED = ("id", "title", "hook", "body", "source_name", "source_url", "hashtags")


class EvergreenError(ValueError):
    """The topic cannot be used. The caller builds no story for it."""


def evergreen_mode() -> bool:
    return os.getenv("NEWSFLOW_MODE", "").strip().lower() == "evergreen"
REQUIRED = ("id", "title", "hook", "body", "source_name", "source_url", "hashtags")


class EvergreenError(ValueError):
    """The topic cannot be used. The caller builds no story for it."""


def evergreen_mode() -> bool:
    return os.getenv("NEWSFLOW_MODE", "").strip().lower() == "evergreen"


def load_topics(path: Path = TOPICS_FILE) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise EvergreenError("topics file must be a list")
    return data


def _official(url: str) -> bool:
    parsed = urlparse(str(url))
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == h or host.endswith("." + h) for h in OFFICIAL_HOSTS)


def validate(topic: dict) -> None:
    for key in REQUIRED:
        if not topic.get(key):
            raise EvergreenError(f"{topic.get('id', '?')}: missing {key}")
    if not _official(topic["source_url"]):
        raise EvergreenError(f"{topic['id']}: source is not an official host")
    for extra in topic.get("extra_sources", []):
        if not isinstance(extra, dict) or not extra.get("name") or not _official(extra.get("url", "")):
            raise EvergreenError(f"{topic['id']}: extra source needs a name and an official host")
        if re.search(r"[A-Za-z]", str(extra["name"])):
            raise EvergreenError(f"{topic['id']}: Latin letters in an extra source name")
    spoken = " ".join(str(topic[k]) for k in ("title", "hook", "body", "source_name"))
    if re.search(r"[A-Za-z]", spoken):
        raise EvergreenError(f"{topic['id']}: Latin letters in spoken or shown text")
    if "؟" in topic["title"] or "?" in topic["title"] or "#" in topic["title"]:
        raise EvergreenError(f"{topic['id']}: title must have no question mark and no hashtag")
    if len(topic["title"]) > MAX_TITLE:
        raise EvergreenError(f"{topic['id']}: title longer than {MAX_TITLE}")
    if NEWS_ANCHOR.search(f"{topic['title']} {topic['hook']}"):
        raise EvergreenError(f"{topic['id']}: title or hook is anchored to a news event")
    if re.search(r"(google|news\.|feed|aggregat|جوجل)", f"{topic['source_name']} {topic['source_url']}", re.I):
        raise EvergreenError(f"{topic['id']}: aggregator named as source")
    if not all(isinstance(t, str) and t for t in topic["hashtags"]) or len(topic["hashtags"]) != 3:
        raise EvergreenError(f"{topic['id']}: exactly 3 topic hashtags needed")


def seconds_for(topic: dict, style: str) -> float:
    words = len(f"{topic['hook']} {topic['body']}".split())
    return words / STYLE_WPS.get(str(style).upper(), 2.0)


def build_story(topic: dict, style: str = "A") -> dict:
    validate(topic)
    secs = seconds_for(topic, style)
    hook_secs = len(topic["hook"].split()) / STYLE_WPS.get(str(style).upper(), 2.0)
    if hook_secs > 3.0:
        print(f"[qa] {topic['id']}: hook runs {hook_secs:.1f}s, aim for 3s", flush=True)
    if not MIN_SECONDS <= secs <= MAX_SECONDS:
        raise EvergreenError(f"{topic['id']}: estimated {secs:.0f}s is outside {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}s")
    name, url = topic["source_name"], topic["source_url"]
    plan = {
        "headline_ar": topic["title"],
        "narration_ar": f"{topic['hook']} {topic['body']}",
        "why_it_matters_ar": "",
        "short_hook_ar": topic["hook"],
        "short_body_ar": topic["body"],
        "key_number_ar": str(topic.get("card") or ""),
        "hashtags": list(topic["hashtags"]),
        "deterministic": True,
        "evergreen": {"topic": topic["id"], "data_note": topic.get("data_note", ""),
                      "extra_sources": [dict(x) for x in topic.get("extra_sources", [])]},
    }
    return {
        "id": f"evergreen-{topic['id']}",
        "title": topic["title"],
        "summary": topic["hook"],
        "source": name,
        "link": url,
        "source_url": url,
        "fact_check_status": "supported_single_source",
        "attribution_source": {"name": name, "url": url},
        "plan": plan,
    }


def pick_topic(topics: list[dict], wanted: str = "") -> dict:
    wanted = (wanted or os.getenv("NEWSFLOW_EVERGREEN_TOPIC", "")).strip()
    for topic in topics:
        if not wanted or topic.get("id") == wanted:
            return topic
    raise EvergreenError(f"topic {wanted!r} not in the library")


def evergreen_stories(style: str = "A", path: Path = TOPICS_FILE, wanted: str = "") -> list[dict]:
    """One story for the chosen topic, or [] (logged) when it fails a check."""
    try:
        story = build_story(pick_topic(load_topics(path), wanted), style)
    except (EvergreenError, OSError, ValueError) as exc:
        print(f"[EVERGREEN_BLOCKED] {str(exc)[:200]}")
        return []
    print(f"[EVERGREEN] topic={story['plan']['evergreen']['topic']} style={style} words={len(story['plan']['narration_ar'].split())}")
    return [story]


NEUTRAL_FOOTAGE_QUERIES = (
    "river water surface ripples close up",
    "leaves sunlight close up",
    "clouds moving over hills timelapse",
    "rain drops on window glass",
    "empty road at sunrise",
    "stone wall texture close up",
    "wheat field swaying wind",
    "ocean waves crashing shore",
    "sunset sky gradient clouds",
    "mountain fog valley wide",
    "desert dunes wind ripples",
    "glass building low angle sky",
    "night sky stars timelapse",
    "water drop on leaf macro",
    "sunlight through forest trees",
    "abstract light streaks night",
    "marble texture surface close up",
    "concrete architecture geometry",
    "snow falling quiet street",
    "lake reflection still water",
)
FOOTAGE_QUERY_BLOCK = re.compile(
    r"person|people|men\b|man\b|woman|women|businessm|hands?\b|worker|pedestrian|passenger|commuter|"
    r"walking|portrait|face|crowd|child|family|customer|clerk|teller|coffee|cup\b|desk|laptop|keyboard|"
    r"computer|monitor|screen|paper|pen\b|notebook|whiteboard|shelf|shelves|supermarket|grocery|store|"
    r"shop|retail|sign|label|packag|\bbox|parcel|cash|banknote|coin|card\b|atm|kiosk|billboard|"
    r"corridor|elevator|lobby|stair|chair|product|office|interior|room\b|window",
    re.I,
)


def footage_queries(path: Path = TOPICS_FILE) -> list[str]:
    """English footage searches of the chosen topic: never people, faces, text in shot, retail or screens.
    Topic queries that name any of those are dropped here, then the reviewed neutral pool fills the list so a
    20-60s explainer always has more distinct clips than shots."""
    if not evergreen_mode():
        return []
    try:
        topic = pick_topic(load_topics(path))
    except (EvergreenError, OSError, ValueError):
        return []
    picked = [q for q in topic.get("footage_queries", []) if isinstance(q, str) and q.strip()]
    kept = [q for q in picked if not FOOTAGE_QUERY_BLOCK.search(q)]
    out: list[str] = []
    for q in kept + list(NEUTRAL_FOOTAGE_QUERIES):
        if q not in out:
            out.append(q)
    trimmed: list[str] = []
    aerial = 0
    for q in out:
        if re.search(r"aerial|from above", q, re.I):
            aerial += 1
            if aerial > 4:
                continue
        trimmed.append(q)
    return trimmed
