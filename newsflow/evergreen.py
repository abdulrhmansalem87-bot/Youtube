"""Evergreen explainer stories. A reviewed topic library (evergreen_topics.json) goes in, the same story/plan objects the
Short and long renderers already read come out. No LLM call and no news discovery: the Arabic text is the fixed,
human-reviewed script of the topic, written only from one official page.

Fail closed: a topic with a non-official source host, Latin letters in anything spoken or shown, a missing field, or a
script that no render path can fit raises EvergreenError and no story is built. A topic whose estimated spoken length
falls outside the pipeline's 35-45 s render gate still builds, and prints an [EVERGREEN_LENGTH_RISK] line with the trim.
Mode switch: NEWSFLOW_MODE=evergreen. Topic: NEWSFLOW_EVERGREEN_TOPIC=<id> (default: the first topic in the file).
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from urllib.parse import urlparse

TOPICS_FILE = Path(__file__).with_name("evergreen_topics.json")
# أُضيف ٦ ديسمبر ٢٠٢٦ — تغطية الخليج ضمن استراتيجية القناة (مصر + الخليج)، الجهة الرسمية السعودية
OFFICIAL_HOSTS = ("cbe.org.eg", "nbe.com.eg", "mof.gov.eg", "eta.gov.eg", "capmas.gov.eg", "fra.gov.eg", "ecsd.org.eg", "sama.gov.sa")
# The Short the pipeline renders speaks the hook, the attribution, the body and the closing or CTA line,
# so the length check has to count all of them. The rates are measured effective words per second over the
# whole spoken Short on the production Edge voices at the pipeline rate (+8%, 0.4 s between sentences):
# Shakir 1.87-2.19 and Salma 1.56-1.75 across the shipped topics (Dec 2026). The midpoints below predict
# the rendered audio to within about 4 seconds; the render gate measures the real thing.
SPOKEN_WPS = {"shakir": 2.0, "salma": 1.7}
MIN_SECONDS, MAX_SECONDS = 35.0, 45.0  # the pipeline's render gate for the Short audio
SANITY_MIN_SECONDS, SANITY_MAX_SECONDS = 20.0, 60.0  # no render path accepts a Short outside this
ATTRIBUTION_WORDS_FALLBACK = 5
TAIL_WORDS_FALLBACK = 12
MAX_TITLE = 45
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
    if "؟" in topic["title"] or "?" in topic["title"] or re.search(r"\d", topic["title"]):
        raise EvergreenError(f"{topic['id']}: title must have no question mark and no number or date")
    if len(topic["title"]) > MAX_TITLE:
        raise EvergreenError(f"{topic['id']}: title longer than {MAX_TITLE}")
    if re.search(r"(google|news\.|feed|aggregat|جوجل)", f"{topic['source_name']} {topic['source_url']}", re.I):
        raise EvergreenError(f"{topic['id']}: aggregator named as source")
    if not all(isinstance(t, str) and t for t in topic["hashtags"]) or len(topic["hashtags"]) != 3:
        raise EvergreenError(f"{topic['id']}: exactly 3 topic hashtags needed")


def _tail_words() -> int:
    """Words the pipeline speaks after the body: the closing line or the CTA."""
    try:
        from newsflow import pipeline
        text = pipeline.short_closing_line() if pipeline.short_closing_on() else pipeline.P["short_cta"]
        return max(0, len(str(text).split()))
    except Exception:  # noqa: BLE001 - the estimate must still work without the pipeline
        return TAIL_WORDS_FALLBACK


def _attribution_words(topic: dict) -> int:
    """Words the pipeline speaks between the hook and the body to name the source."""
    try:
        from newsflow import pipeline
        story = {"source": topic.get("source_name", ""), "fact_check_status": "supported_single_source",
                 "attribution_source": {"name": topic.get("source_name", ""), "url": topic.get("source_url", "")},
                 "plan": {}}
        return len(pipeline.attribution_prefix(story).split())
    except Exception:  # noqa: BLE001
        return ATTRIBUTION_WORDS_FALLBACK


def spoken_words(topic: dict) -> int:
    """Every word the rendered Short speaks: hook, attribution, body and the closing or CTA line."""
    return len(f"{topic['hook']} {topic['body']}".split()) + _attribution_words(topic) + _tail_words()


def spoken_seconds(topic: dict, voice: str = "shakir") -> float:
    """Real spoken seconds of the Short the pipeline will render, at the measured rate of that voice."""
    rate = SPOKEN_WPS.get(str(voice).lower(), SPOKEN_WPS["shakir"])
    return spoken_words(topic) / rate


def seconds_for(topic: dict, style: str = "A") -> float:
    """Estimated seconds of the rendered Short on the primary voice. Style does not change the spoken text."""
    return spoken_seconds(topic, "shakir")


def build_story(topic: dict, style: str = "A") -> dict:
    validate(topic)
    secs = spoken_seconds(topic, "shakir")
    if not SANITY_MIN_SECONDS <= secs <= SANITY_MAX_SECONDS:
        raise EvergreenError(f"{topic['id']}: estimated {secs:.0f}s is outside {SANITY_MIN_SECONDS:.0f}-{SANITY_MAX_SECONDS:.0f}s")
    for voice in ("shakir", "salma"):
        est = spoken_seconds(topic, voice)
        if not MIN_SECONDS <= est <= MAX_SECONDS:
            over = max(0, math.ceil(spoken_words(topic) - MAX_SECONDS * SPOKEN_WPS[voice]))
            print(f"[EVERGREEN_LENGTH_RISK] {topic['id']}: {est:.0f}s on the {voice} voice is outside the "
                  f"{MIN_SECONDS:.0f}-{MAX_SECONDS:.0f}s render gate" + (f"; trim about {over} words" if over else ""))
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


def footage_queries(path: Path = TOPICS_FILE) -> list[str]:
    """English footage searches of the chosen topic (first = main, rest = broadening). [] outside evergreen mode.
    These come from the reviewed library, never from the card text, so the source line ("البنك المركزي") or a
    caption word can not pull in loan, bank-sign or green-screen clips."""
    if not evergreen_mode():
        return []
    try:
        topic = pick_topic(load_topics(path))
    except (EvergreenError, OSError, ValueError):
        return []
    return [q for q in topic.get("footage_queries", []) if isinstance(q, str) and q.strip()]
