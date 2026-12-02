"""Format test tag log. Every Short carries a style id (A/B/C) and a topic tag, written three places the researcher
can read: a [FORMAT_TAG] line in the run log, a line in output/format_log.jsonl (uploaded with the run artifacts),
and two machine tags on the YouTube video (wr_style_A, wr_topic_price) readable later through the Data API.

Registering a style is optional: a video with no registration is logged as style "BASE" so the baseline is
measurable too. Nothing here changes how a video looks or when it is published.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

# Whole-style definitions for the 7-day test. The values are the proposal; the renderer reads them when a style exists.
STYLES = {
    "A": {"name": "number_first", "voice": "ar-EG-ShakirNeural", "pace": "+8%", "target_wps": 2.1,
          "target_shots": "18-25", "background": "ink_solid", "title_pattern": "P3"},
    "B": {"name": "then_vs_now_chart", "voice": "ar-EG-ShakirNeural", "pace": "-6%", "target_wps": 1.9,
          "target_shots": "10-12", "background": "chart_on_ink", "title_pattern": "P2"},
    "C": {"name": "scenario_or_versus", "voice": "ar-EG-ShakirNeural", "pace": "-16%", "target_wps": 1.7,
          "target_shots": "6-8", "background": "stock_footage", "title_pattern": "P1"},
}
# Measured per Short and passed to register(): pattern (P1/P2/P3), shots, wpm, wps (measured words per second of the
# real render), voice, slot (A/B/C upload order position), asset_set (S1/S2/S3).
MEASURED_FIELDS = ("pattern", "shots", "wpm", "wps", "voice", "slot", "asset_set")
TOPICS = ("price", "explainer", "news")

_PRICE = re.compile(r"سعر|أسعار|الدولار|الجنيه|الذهب|جرام|عيار|الفضة|اليورو|الريال|الدينار|الفائدة|شهادات|شهادة|البورصة|السهم|الأسهم|برنت|النفط")
_EXPLAINER = re.compile(r"ليه|لماذا|كيف|إزاي|ازاي|هل |الفرق بين|يعني إيه|ايه الفرق|لو معاك|مقارنة|أحسن|افضل|أفضل")

_registry: dict[str, dict] = {}


def classify_topic(title: str, description: str = "") -> str:
    text = f"{title} {description}"
    if _EXPLAINER.search(text):
        return "explainer"
    if _PRICE.search(text):
        return "price"
    return "news"


def register(video_path, style: str = "BASE", topic: str = "", **attrs) -> dict:
    meta = {"style": style, "topic": topic, **({k: v for k, v in STYLES.get(style, {}).items()}), **attrs}
    _registry[str(video_path)] = meta
    return meta


ASSET_SETS = ("S1", "S2", "S3")
STYLE_ORDER = ("A", "B", "C")


def _day_n(day) -> int:
    try:
        return max(1, int(day))
    except (TypeError, ValueError):
        return 1


def upload_order(day) -> list[str]:
    """Styles in upload order on test day N (1-based). The order rotates daily, so over 3 days every style uploads
    first, second and third once."""
    k = (_day_n(day) - 1) % 3
    return list(STYLE_ORDER[k:] + STYLE_ORDER[:k])


def slot_for(style: str, day) -> str:
    """Upload position of the style that day, "1" to "3"."""
    return str(upload_order(day).index(style) + 1)


def asset_set_for(style: str, day) -> str:
    """Asset set S1/S2/S3 for the style that day. Latin square: each day the three styles use three different sets,
    and over 3 days each style uses each set once."""
    return ASSET_SETS[(STYLE_ORDER.index(style) + _day_n(day) - 1) % 3]


def register_render(video_path, style: str, day, spoken, shots: int, duration_s: float) -> dict | None:
    """Register a rendered Short with its measured fields (wps from the real audio length). None for an unknown style."""
    style = str(style or "").strip().upper()
    if style not in STYLES or not duration_s or duration_s <= 0:
        return None
    from newsflow import title_patterns
    try:
        day_n = int(day)
    except (TypeError, ValueError):
        day_n = 1
    words = len(" ".join(str(x) for x in (spoken or [])).split())
    wps = round(words / duration_s, 2)
    return register(
        video_path, style, pattern=title_patterns.pattern_for(style, day_n), shots=int(shots), wps=wps,
        wpm=round(wps * 60), voice=os.getenv("NEWSFLOW_TTS_VOICE", STYLES[style]["voice"]),
        slot=os.getenv("NEWSFLOW_SLOT", "") or slot_for(style, day_n),
        asset_set=os.getenv("NEWSFLOW_ASSET_SET", "") or asset_set_for(style, day_n),
    )


def meta_for(video_path, title: str = "", description: str = "") -> dict:
    meta = dict(_registry.get(str(video_path)) or {"style": "BASE"})
    meta.setdefault("topic", "")
    if not meta["topic"]:
        meta["topic"] = classify_topic(title, description)
    return meta


def tag_strings(meta: dict) -> list[str]:
    return [f"wr_style_{meta.get('style', 'BASE')}", f"wr_topic_{meta.get('topic') or 'news'}"]


def with_tags(tags: list[str], meta: dict) -> list[str]:
    out = list(tags)
    for tag in tag_strings(meta):
        if tag not in out:
            out.append(tag)
    return out


def record(video_id: str, video_url: str, title: str, meta: dict, publish_at: str = "", is_short: bool = True,
           path: Path | None = None) -> dict:
    row = {"logged_at": datetime.now(timezone.utc).isoformat(), "video_id": video_id, "url": video_url,
           "title": title, "short": is_short, "publish_at": publish_at, **meta}
    print("[FORMAT_TAG] " + json.dumps(row, ensure_ascii=False), flush=True)
    target = path or Path(os.getenv("NEWSFLOW_OUTPUT_DIR", "output")) / "format_log.jsonl"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return row
