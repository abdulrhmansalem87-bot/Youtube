from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import urllib.error
import urllib.request

import edge_tts
import feedparser
import yaml
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from newsflow import selector_gate
from newsflow.profile import P, IS_TECH
from newsflow.editorial import relevance, review_stories, upload_review_blockers
from newsflow.history import filter_recent_repeats, load_story_history, record_story_history
from newsflow.broll import render_broll_video
from newsflow.source_evidence import collect_source_evidence
from newsflow.fact_check import fact_check_stories, live_price_check, register_feed_pool
from newsflow.scriptwriter import generate_plan, is_arabic_text
from newsflow.trend_radar import fetch_signals as fetch_radar_signals, radar_candidates
from newsflow.discovery import attach_trend_signals, is_trend_source, parse_trend_signal

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def story_history_path() -> Path:
    raw = Path(os.getenv("NEWSFLOW_HISTORY_FILE", "output/history/used_stories.json"))
    return raw if raw.is_absolute() else ROOT / raw


def config():
    with (ROOT / "config" / P["sources_file"]).open(encoding="utf-8") as f:
        return yaml.safe_load(f)


MAX_BULLETIN_STORIES = 6
LOCAL_GOLD_MARKET_NAMES = (
    "مصر", "السعودية", "الإمارات", "الأردن", "العراق", "الكويت",
    "قطر", "البحرين", "عمان", "المغرب", "لبنان",
    "egypt", "saudi arabia", "uae", "jordan", "iraq", "kuwait",
    "qatar", "bahrain", "oman", "morocco", "lebanon",
)


def candidate_pool_size() -> int:
    """NEWSFLOW_CANDIDATE_POOL: how many candidates to fetch evidence for (0 = default small buffer)."""
    try:
        return max(0, min(int(os.getenv("NEWSFLOW_CANDIDATE_POOL", "0") or 0), 40))
    except ValueError:
        return 0


def clamp_max_stories(value: int) -> int:
    return min(max(int(value), 1), MAX_BULLETIN_STORIES)


def validate_audio_duration(duration: float, *, private_test: bool = False) -> float:
    """Keep regular long-form episodes within 4–8 minutes; allow short private smoke tests."""
    try:
        value = float(duration)
    except (TypeError, ValueError):
        raise RuntimeError("مدة التعليق الصوتي غير صالحة؛ تم إيقاف بناء الفيديو.") from None
    if not math.isfinite(value) or value <= 0:
        raise RuntimeError("مدة التعليق الصوتي غير صالحة؛ تم إيقاف بناء الفيديو.")
    minimum = 1 if private_test else 240
    maximum = 480
    if value < minimum or value > maximum:
        target = "من 4 إلى 8 دقائق" if not private_test else "من ثانية إلى 8 دقائق"
        raise RuntimeError(f"مدة الفيديو الرئيسي يجب أن تكون {target}؛ تم إيقاف الإنتاج.")
    return value


def story_topic_key(story: dict) -> str:
    title = str(story.get("title", "")).casefold()
    is_gold = "ذهب" in title or "gold" in title
    is_daily = "اليوم" in title or "today" in title
    is_local = any(name.casefold() in title for name in LOCAL_GOLD_MARKET_NAMES)
    is_gold_price = any(
        term in title for term in ("سعر الذهب", "أسعار الذهب", "جنيه الذهب", "gold price")
    )
    if is_gold and is_local and (is_daily or is_gold_price):
        return "daily-local-gold-price"
    return str(story.get("id") or title)


def _topic_tokens(story: dict) -> set[str]:
    text = f"{story.get('title', '')} {story.get('summary', '')[:200]}".casefold()
    words = {w for w in re.findall(r"[\u0600-\u06FFa-z]{3,}", text) if w not in {"في", "من", "على", "إلى", "عن", "مصر"}}
    nums = set(re.findall(r"\d{3,}", text.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))))
    return words | nums


def _near_duplicate(story: dict, selected: list[dict]) -> bool:
    """Two stories about the same thing (same price number or mostly the same words) count once."""
    mine = _topic_tokens(story)
    my_nums = {t for t in mine if t.isdigit()}
    for other in selected:
        theirs = _topic_tokens(other)
        shared_words = {t for t in mine & theirs if not t.isdigit()}
        if my_nums & {t for t in theirs if t.isdigit()} and len(shared_words) >= 2:
            return True
        union = mine | theirs
        if union and len(mine & theirs) / len(union) >= 0.85:
            return True
    return False


def select_stories(stories: list[dict], max_stories: int):
    selected, source_counts, rejected, seen_topics = [], {}, [], set()
    taken_assets = set()
    ordered_stories = sorted(
        stories,
        key=lambda item: (float(item.get("trend_score") or 0), float(item.get("published_ts") or 0)),
        reverse=True,
    )
    for story in ordered_stories:
        is_relevant, reason = relevance(story)
        if not is_relevant:
            rejected.append({
                "id": story.get("id"), "title": story.get("title"),
                "source": story.get("source"), "reasons": [reason],
            })
            continue
        # Do not let an incomplete top-ranked RSS item consume the story limit.
        # RSS summaries are frequently truncated or absent. Do not discard a story
        # for that reason: fetch the original publisher page below and use its readable
        # article text for fact-checking and narration instead.
        link = str(story.get("link") or "").strip()
        parsed_link = urlparse(link)
        completeness_reasons = []
        if len(str(story.get("title") or "").strip()) < 12:
            completeness_reasons.append("عنوان قصير أو غير مكتمل")
        if parsed_link.scheme not in {"http", "https"} or not parsed_link.netloc:
            completeness_reasons.append("رابط المصدر غير صالح")
        if not str(story.get("published") or "").strip():
            completeness_reasons.append("تاريخ النشر غير متاح")
        if completeness_reasons:
            rejected.append({
                "id": story.get("id"), "title": story.get("title"),
                "source": story.get("source"), "reasons": completeness_reasons,
            })
            continue
        topic_key = story_topic_key(story)
        if topic_key in seen_topics:
            continue
        if _near_duplicate(story, selected):
            rejected.append({"id": story.get("id"), "title": story.get("title"),
                             "source": story.get("source"), "reasons": ["قصة مكررة تقريباً لخبر مختار سابقاً"]})
            continue
        if selector_gate.gate_on():  # R&D hard filter, default off
            allowed, gate_reason = selector_gate.check(story, taken_assets)
            if not allowed:
                rejected.append({"id": story.get("id"), "title": story.get("title"),
                                 "source": story.get("source"), "reasons": [gate_reason]})
                continue
        source = story.get("source", "مصدر غير محدد")
        if source_counts.get(source, 0) >= 3:
            continue
        item = dict(story)
        item["relevance_reason"] = reason
        selected.append(item)
        seen_topics.add(topic_key)
        if selector_gate.gate_on() and selector_gate.asset_key(story):
            taken_assets.add(selector_gate.asset_key(story))
        source_counts[source] = source_counts.get(source, 0) + 1
        if len(selected) >= max(clamp_max_stories(max_stories), candidate_pool_size()):
            break
    return selected, rejected


def collect(max_stories: int):
    stories, seen, trend_signals = [], set(), []
    for source in config().get("sources", []):
        try:
            parsed = feedparser.parse(source["url"])
            if is_trend_source(source):
                trend_signals.extend(
                    signal for entry in parsed.entries[:40]
                    if (signal := parse_trend_signal(entry, source)) is not None
                )
                continue
            for entry in parsed.entries[:40]:
                link = entry.get("link", "").strip()
                title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
                if not title or not link or link in seen:
                    continue
                seen.add(link)
                published = entry.get("published", entry.get("updated", ""))
                published_struct = entry.get("published_parsed") or entry.get("updated_parsed")
                published_ts = datetime(*published_struct[:6], tzinfo=timezone.utc).timestamp() if published_struct else 0
                if not published_ts:
                    from newsflow.arabic_dates import parse_arabic_date
                    published_ts = parse_arabic_date(published) or 0
                summary = re.sub(r"<[^>]+>", " ", entry.get("summary", ""))
                summary = re.sub(r"\s+", " ", summary).strip()[:280]
                stories.append({
                    "id": hashlib.sha256(link.encode()).hexdigest()[:12],
                    "title": title, "link": link, "published": published,
                    "published_ts": published_ts, "summary": summary,
                    "source": source["name"], "category": source.get("category", "عام"),
                })
        except Exception as exc:
            print(f"[WARN] تعذر جلب {source.get('name')}: {exc}")
    from newsflow import official_sources
    if official_sources.enabled():
        _seen_links = {item["link"] for item in stories}
        stories.extend(item for item in official_sources.fetch_official_stories() if item["link"] not in _seen_links)
    register_feed_pool(stories)
    # Tavily radar: extra ranking signals only, fail-soft, never a fact source.
    radar_signals = fetch_radar_signals()
    trend_signals.extend(radar_signals)
    stories = attach_trend_signals(stories, trend_signals)
    # Unmatched radar signals with a clear money angle join as ordinary candidates and face every gate.
    stories.extend(radar_candidates(radar_signals, stories))
    now_ts = datetime.now(timezone.utc).timestamp()
    try:
        lookback_hours = float(os.getenv("NEWSFLOW_LOOKBACK_HOURS", "72"))
    except (TypeError, ValueError):
        raise RuntimeError("NEWSFLOW_LOOKBACK_HOURS غير صالح؛ تم إيقاف اختيار الأخبار.")
    if not math.isfinite(lookback_hours) or lookback_hours <= 0:
        raise RuntimeError("NEWSFLOW_LOOKBACK_HOURS يجب أن يكون رقماً موجباً.")
    lookback_seconds = lookback_hours * 3600
    strict_freshness = os.getenv("NEWSFLOW_STRICT_FRESHNESS", "false").lower() == "true"
    stories = [
        item for item in stories
        if (
            (
                item["published_ts"] > 0
                and 0 <= now_ts - item["published_ts"] <= item.get("lookback_hours", lookback_hours) * 3600
            )
            if strict_freshness else (
                not item["published_ts"]
                or 0 <= now_ts - item["published_ts"] <= item.get("lookback_hours", lookback_hours) * 3600
            )
        )
    ]
    stories.sort(key=lambda item: item["published_ts"], reverse=True)
    recent_repeats = []
    if os.getenv("NEWSFLOW_DEDUPE_HISTORY_ENABLED", "false").lower() == "true":
        history = load_story_history(story_history_path())
        stories, recent_repeats = filter_recent_repeats(stories, history, cooldown_hours=24 * 30)
    # Keep a small candidate buffer so an inaccessible or unsupported lead does
    # not consume the whole bulletin limit; final output is capped after fact-checking.
    candidate_limit = min(clamp_max_stories(max_stories) + 3, MAX_BULLETIN_STORIES + 3)
    candidate_limit = max(candidate_limit, candidate_pool_size())  # wider pool: paywalled leads must not eat the slots
    selected, rejected = select_stories(stories, candidate_limit)
    rejected.extend(recent_repeats)
    for story in selected:
        story.pop("published_ts", None)
    return selected, rejected

def make_opening_hook(stories):
    """Lead with the strongest verified story in clear modern Arabic."""
    if not stories:
        return P["empty_hook"]
    lead = clean_narration(stories[0].get("title", ""))
    lead = re.sub(r"^(عاجل|آخر الأخبار|أخبار اليوم)\s*[:：-]?\s*", "", lead, flags=re.I)
    if len(lead) > 115:
        lead = lead[:112].rsplit(" ", 1)[0].rstrip("،؛:") + "…"
    return f"{lead}. ما الذي حدث؟ ولماذا يهمك الخبر؟"


ORDINALS = ("الأول", "الثاني", "الثالث", "الرابع", "الخامس", "السادس")


GENERIC_WHY_PATTERNS = (
    "يراقبون", "يتابعون", "قد يوفر", "قد يقلل", "قد يؤثر", "مما يعزز استقرار",
    "يعني ذلك أن المستثمرين", "يوفر دخلًا دوريًا", "يقلل من تقلبات المحفظة",
    "مما يعزز جاذبيتها", "يدل على استمرارية الثقة",
)


def has_sourced_effect(plan) -> bool:
    """The 'what it means for you' line is only used when the source itself states a concrete effect."""
    why = str((plan or {}).get("why_it_matters_ar") or "").strip()
    if os.getenv("NEWSFLOW_ALLOW_WHY_LINE", "false").lower() != "true":
        return False  # QA: the model's "what it means for you" lines were invented effects; omit them
    if not why or why.startswith("لم يوضح المصدر"):
        return False
    # Generic "investors are watching / could provide income" filler is not a sourced effect.
    if any(pattern in why for pattern in GENERIC_WHY_PATTERNS):
        return False
    return True


def no_greeting_on():
    """NEWSFLOW_NO_GREETING=1 (default off): the long video does not open with 'أهلاً بكم في ...'. WealthRadar only."""
    return os.getenv("NEWSFLOW_NO_GREETING", "0").strip() == "1" and not IS_TECH


def description_number_suffix(plan) -> str:
    """' (number)' after a headline in the description, but never a bare year or a number the headline already has."""
    number = str((plan or {}).get("key_number_ar") or "").strip()
    headline = str((plan or {}).get("headline_ar") or "")
    if not number or number in headline or re.fullmatch(r"(?:19|20)\d{2}", number):
        return ""
    return f" ({number})"


def make_planned_script(stories):
    """Natural Arabic bulletin from validated story plans: real numbers, one idea per story."""
    count = len(stories)
    first = stories[0]["plan"]
    lead_number = f" وأولها: {first['headline_ar']}" if first.get("headline_ar") else ""
    # QA: hook first, greeting after it, and never say the same headline twice.
    greeting = (
        f"أهلاً بكم في {P['spoken']}، {count} أخبار تقنية اليوم." if IS_TECH
        else f"أهلاً بكم في {P['spoken']}، {count} أخبار اقتصادية تهمك اليوم."
    ) if count > 1 else f"أهلاً بكم في {P['spoken']}."
    if no_greeting_on():  # R&D flag, default off: no greeting and no filler line; hook straight into the content (empty paragraph slot)
        greeting = ""
    parts = [f"{first['headline_ar']}.", greeting]
    for index, story in enumerate(stories):
        plan = story["plan"]
        ordinal = ORDINALS[index] if index < len(ORDINALS) else str(index + 1)
        body = f"{attribution_prefix(story)}{plan['narration_ar']}"
        if has_sourced_effect(plan):
            body += f" ماذا يعني هذا لك؟ {plan['why_it_matters_ar']}"
        if count == 1:
            parts.append(body)
        elif index == 0:
            parts.append(f"الخبر الأول. {body}")
        else:
            parts.append(f"الخبر {ordinal}. {plan['headline_ar']}. {body}")
    if count == 1:
        parts.append("رابط المصدر في وصف الفيديو. " + P["disclaimer"])
    else:
        parts.append(
            "هذه أبرز أخبار اليوم. روابط المصادر الأصلية في وصف الفيديو. " + P["disclaimer"]
            + " اكتب في التعليقات أي خبر كان الأهم بالنسبة لك."
        )
    return "\n\n".join(parts)


def make_script(stories):
    if stories and all(isinstance(item.get("plan"), dict) for item in stories):
        return make_planned_script(stories)
    if IS_TECH:
        # The generic fallback bulletin is finance filler; a tech channel never ships it.
        raise RuntimeError("ByteWatch requires a verified story plan for every story; fallback filler is disabled.")
    parts = [
        P["intro_plain"],
        make_opening_hook(stories),
        "سنقدم الوقائع المؤكدة، ونفصلها عن التحليل والتوقع."
    ]
    for index, story in enumerate(stories, start=1):
        summary = story["summary"] or "لم يرفق المصدر ملخصاً كافياً لهذا الخبر؛ راجعوا الرابط الأصلي للتفاصيل."
        parts.append(
            f"الخبر {index}: {story['title']}. "
            f"{summary} بحسب {story['source']}."
        )
    parts.append(
        "كيف نقرأ الصورة؟ حركة السوق لا تُفهم من رقم واحد. راقبوا البيانات الرسمية، "
        "وتكلفة التمويل، واتجاهات الطلب، وقارنوا الخبر بتأثيره على الشركات والأسر. "
        "الخبر المؤكد شيء، وتوقعات المستثمرين شيء آخر، والتمييز بينهما مهم عند متابعة الأسواق."
    )
    # Add useful explanatory context rather than repeating headlines or inventing facts.
    parts.append(
        "أول نقطة مهمة هي التمييز بين أثر الخبر الفوري وأثره على المدى المتوسط. "
        "قد يتفاعل السوق بسرعة مع عنوان أو تصريح، لكن استمرار التأثير يتوقف على البيانات "
        "التي تظهر بعد ذلك، وعلى القرارات الرسمية، وعلى استجابة الشركات والمستهلكين. "
        "لهذا لا يصح اعتبار حركة الأسعار في جلسة واحدة دليلاً كافياً على اتجاه طويل الأجل."
    )
    parts.append(
        "النقطة الثانية هي متابعة ما يمكن قياسه فعلاً. في الأخبار الاقتصادية نبحث عن "
        "الأرقام المنشورة ومصدرها وتاريخها، ونقارنها بالفترة السابقة وبالتوقعات المعلنة "
        "عندما تكون متاحة. وإذا لم يذكر الخبر رقماً أو لم يوضح طريقة احتسابه، فمن الأفضل "
        "التوقف عند حدود المعلومة وعدم ملء الفراغ بتخمينات أو استنتاجات غير مؤكدة."
    )
    parts.append(
        "أما تأثير الخبر على الناس والشركات فليس بالضرورة واحداً. فالنتيجة قد تختلف "
        "بحسب حجم النشاط، وتكاليف التشغيل، والقدرة على التمويل، وتوقيت الشراء أو البيع. "
        "لذلك نعرض الصورة العامة ونوضح العوامل التي تستحق المتابعة، من دون الجزم بأن "
        "كل مستثمر أو كل أسرة سيواجه النتيجة نفسها."
    )
    parts.append(
        "وخلال الساعات والأيام التالية، راقبوا أي بيان رسمي جديد وأي تحديث من المصدر "
        "الأصلي، وانتبهوا إلى الفرق بين القرار الذي دخل حيز التنفيذ والمقترح الذي ما زال "
        "قيد الدراسة. كذلك يجب التمييز بين التوقعات والتحقق الفعلي؛ فالتوقع قابل للتغير "
        "ولا يتحول إلى حقيقة لمجرد تكراره في أكثر من عنوان."
    )
    parts.append(
        "الخلاصة العملية هي ألا نبني قراراً مالياً على عنوان منفرد. اقرأوا التفاصيل، "
        "وتحققوا من التاريخ والوحدة المستخدمة في الأرقام، وقارنوا أكثر من مصدر موثوق، "
        "ثم قيّموا مدى صلة المعلومة بظروفكم. هذا الأسلوب يساعد على فهم الخبر بهدوء "
        "ويقلل خطر اتخاذ قرار متسرع بسبب ضجة مؤقتة."
    )
    parts.append(
        "وللمتابع العادي، الأهم هو فهم ما قد يتغير في تكلفة الاقتراض والطاقة والسلع، "
        "لا مطاردة حركة يوم واحد. إذا ظهرت بيانات جديدة أو صدر قرار رسمي، فقد تتبدل التوقعات بسرعة. "
        "لذلك نضع الروابط الأصلية في الوصف، ونراجع الأرقام قبل كل تحديث."
    )
    parts.append(P["outro"])
    return "\n\n".join(parts)


TEASER_HOOK_AR = P["teaser_hook"]
TEASER_DISCLAIMER_AR = P["disclaimer"]


SHORT_CLOSING_AR = "تابع القناة لأرقام الذهب والعملات كل يوم"
SHORT_END_DISCLAIMER_AR = "محتوى توعوي وليس نصيحة استثمارية"


def short_closing_on():
    """R&D flag, default off: one 2-second closing line replaces the templated outro; the disclaimer and the
    source are shown on the end frame instead of being spoken."""
    return (os.getenv("NEWSFLOW_SHORT_CLOSING", "0").strip() == "1" or short_end_template_on()) and not IS_TECH


SHORT_END_SPOKEN_AR = "معلومات وليست نصيحة استثمارية"


def short_end_template_on():
    """NEWSFLOW_SHORT_END_TEMPLATE=1 (default off), QA run 799: no follow-the-channel request. The end frame (about 2-3 s)
    shows the disclaimer and the source credit, and the only spoken closing is the short disclaimer line."""
    return os.getenv("NEWSFLOW_SHORT_END_TEMPLATE", "0").strip() == "1" and not IS_TECH


EVERGREEN_DISCLAIMER_AR = "محتوى تعليمي، وليس نصيحة استثمارية"


def end_disclaimer_ar():
    """One disclaimer wording for the end frame and the spoken closing; evergreen explainers use QA's wording."""
    from newsflow import evergreen
    return EVERGREEN_DISCLAIMER_AR if evergreen.evergreen_mode() else SHORT_END_DISCLAIMER_AR


def short_closing_line():
    from newsflow import evergreen
    if short_end_template_on() and evergreen.evergreen_mode():
        return EVERGREEN_DISCLAIMER_AR
    return SHORT_END_SPOKEN_AR if short_end_template_on() else SHORT_CLOSING_AR


def short_end_source_line(story):
    from newsflow.scriptwriter import publisher_name
    name = publisher_name(story) if story.get("source") else ""
    if not name or re.search(r"[A-Za-z]", name):
        return "المصدر في وصف الفيديو"
    return f"المصدر: {name}"


def short_requires_plan():
    """Hard rule, default on for the WealthRadar profile: a finance Short without a validated plan is not produced.
    The old template script is never used for it. NEWSFLOW_REQUIRE_PLAN=0 turns the rule off."""
    return os.getenv("NEWSFLOW_REQUIRE_PLAN", "1").strip() != "0" and not IS_TECH


PRICE_HISTORY_FILE = "output/history/price_history.json"


def has_price_plan(story) -> bool:
    plan = story.get("plan") if isinstance(story, dict) else None
    if isinstance(plan, dict) and isinstance(plan.get("evergreen"), dict) and story.get("fact_check_status") == "supported_single_source":
        return True  # evergreen explainer: the plan is the reviewed script, zero LLM calls
    return isinstance(plan, dict) and isinstance(plan.get("price"), dict) and story.get("fact_check_status") == "supported_live_data"


def price_rescue_stories(eligible, max_stories, fetch=None, today=None, history_path=PRICE_HISTORY_FILE):
    """NEWSFLOW_PRICE_PLAN=1 (default off): when every LLM provider is down and no story passed the LLM fact check, the
    day's Short is built only from the official CBE page (price stories, no LLM call). Fail closed: the CBE page must
    pass every check in price_plan, otherwise nothing is returned and the run stays blocked."""
    if os.getenv("NEWSFLOW_PRICE_PLAN", "").strip() != "1" or IS_TECH or eligible:
        return eligible
    from newsflow import llm
    if not llm.all_down():
        return eligible
    from newsflow import price_plan
    style = os.getenv("NEWSFLOW_FORMAT_STYLE", "A").strip().upper() or "A"
    kwargs = {"fetch": fetch} if fetch else {}
    built = price_plan.build_price_stories(("USD", "KWD", "SAR", "EUR"), style=style, today=today,
                                           history_path=history_path, **kwargs)[:max(1, int(max_stories or 1))]
    if not built:
        print("[PRICE_RESCUE_BLOCKED] LLM down and the CBE page did not pass the checks; nothing produced")
        return eligible
    print(f"[PRICE_RESCUE_USED] llm_down stories={[s['id'] for s in built]} style={style}")
    return built


def price_plan_fallback(stories, script_plan, fetch=None, today=None, history_path=PRICE_HISTORY_FILE):
    """NEWSFLOW_PRICE_PLAN=1 (default off): when the LLM produced no plan for any story, use the deterministic CBE price
    stories instead (USD, KWD, SAR, EUR in that order, one per story slot). Fail-closed: if the official page fails a
    check, nothing is returned and the Short stays blocked. Returns (stories, script_plan)."""
    if os.getenv("NEWSFLOW_PRICE_PLAN", "").strip() != "1" or IS_TECH:
        return stories, script_plan
    if stories and all(has_price_plan(s) for s in stories):
        return stories, script_plan  # already CBE price stories (rescue): nothing to substitute
    ids = {str(s.get("id")) for s in stories}
    planned = (script_plan or {}).get("stories") or {}
    if any(i in planned for i in ids):
        return stories, script_plan
    from newsflow import price_plan
    style = os.getenv("NEWSFLOW_FORMAT_STYLE", "A").strip().upper() or "A"
    kwargs = {"fetch": fetch} if fetch else {}
    built = price_plan.build_price_stories(("USD", "KWD", "SAR", "EUR"), style=style, today=today,
                                           history_path=history_path, **kwargs)
    count = max(1, len(stories))
    built = built[:count]
    if not built:
        print("[PRICE_PLAN_BLOCKED] no price story passed the checks; nothing substituted")
        return stories, script_plan
    print(f"[PRICE_PLAN_USED] llm_plan_missing stories={[s['id'] for s in built]} style={style}")
    return built, None


def short_requires_effect():
    """Hard rule, default on for WealthRadar (NEWSFLOW_REQUIRE_EFFECT=0 turns it off): a Short is only produced when the
    source text itself names Egypt or the Gulf and an effect on prices, rates, imports, wages or savings. A global story
    with no such text is blocked (fail closed). Run 807: the selector gate is default off, so nothing checked this."""
    return os.getenv("NEWSFLOW_REQUIRE_EFFECT", "1").strip() != "0" and not IS_TECH


def short_has_effect(story):
    plan = story.get("plan") if isinstance(story, dict) else None
    if isinstance(plan, dict) and isinstance(plan.get("evergreen"), dict):
        return True  # an evergreen explainer is a reviewed official-source script, not news: the news-effect rule does not apply
    return selector_gate.named_effect(story if isinstance(story, dict) else {})


def short_has_plan(story):
    plan = story.get("plan") if isinstance(story, dict) else None
    return isinstance(plan, dict) and not plan.get("thin")


BOILERPLATE_RE = re.compile(r"(?:خبر|أخبار)\s+(?:اقتصادي|اقتصادية)\s+(?:يهمك|تهمك)(?:\s+اليوم)?\s*[:.،]?\s*")


def strip_boilerplate(text: str) -> str:
    """The generic 'خبر اقتصادي يهمك اليوم' line is never spoken in a Short."""
    return re.sub(r"\s{2,}", " ", BOILERPLATE_RE.sub("", str(text or ""))).strip()


UPLOAD_STATE: dict = {}  # video url -> {"status": privacy status, "scheduled": bool}, filled by youtube_upload


def evergreen_shorts_only() -> bool:
    """Evergreen runs upload only the Short (1 run = 1 upload) so the daily upload count stays small.
    NEWSFLOW_EG_UPLOAD_LONG=1 brings the long upload back."""
    from newsflow import evergreen
    return evergreen.evergreen_mode() and os.getenv("NEWSFLOW_EG_UPLOAD_LONG", "0").strip() != "1"


def long_link_expected() -> bool:
    """A companion Short may point to the full video (spoken line and description link) only when that video will be
    public the moment it is uploaded: routine public run, no publish delay or slots. NEWSFLOW_LINK_LONG_PUBLIC_ONLY=0
    restores the old always-link behaviour."""
    if os.getenv("NEWSFLOW_LINK_LONG_PUBLIC_ONLY", "1").strip() == "0":
        return True
    return routine_public() and not scheduled_publish_at() and os.getenv("NEWSFLOW_PUBLISH_SLOTS", "0").strip() != "1"


def long_link_ok(long_url, long_story_ids, short_story_id) -> bool:
    """Link a Short to a long video only when that long is public now and covers this Short's own story."""
    if os.getenv("NEWSFLOW_LINK_LONG_PUBLIC_ONLY", "1").strip() == "0":
        return bool(long_url)
    state = UPLOAD_STATE.get(str(long_url or ""))
    return bool(state) and state.get("status") == "public" and not state.get("scheduled") \
        and str(short_story_id) in {str(i) for i in (long_story_ids or ())}


def make_short_script(story, teaser=False):
    return strip_boilerplate(_make_short_script(story, teaser))


def _make_short_script(story, teaser=False):
    """Create a hook-first Arabic Short with a practical angle and engagement CTA.

    teaser=True is used when the Short accompanies a long episode: the news in seconds, then one line that
    sends the viewer to the full video (no new facts are added in the hook)."""
    plan = story.get("plan")
    if isinstance(plan, dict):
        if short_closing_on():
            return f"{plan['short_hook_ar']} {attribution_prefix(story)}{str(plan['short_body_ar']).rstrip('. ')}. {short_closing_line()}."
        if teaser:
            _hook = f"{TEASER_HOOK_AR} " if long_link_expected() else ""  # no "details in the full video" unless the link will exist
            return f"{plan['short_hook_ar']} {attribution_prefix(story)}{plan['short_body_ar']} {_hook}{TEASER_DISCLAIMER_AR}"
        return (
            f"{plan['short_hook_ar']} {attribution_prefix(story)}{plan['short_body_ar']} "
            + P["short_cta"]
        )
    if IS_TECH:
        raise ValueError("ByteWatch Shorts require a verified story plan; the finance-style fallback is disabled.")
    title = clean_narration(str(story.get("title", "")).strip())
    summary = clean_narration(str(story.get("summary", "")).strip())
    if not title or not summary or len(summary) < 45:
        raise ValueError("لا يمكن إعداد Short من عنوان أو ملخص غير مكتمل.")
    if len(title) > 105:
        title = title[:102].rsplit(" ", 1)[0].rstrip("،؛:") + "…"
    # Preserve only source-supported facts; the practical question is framed as a question,
    # never as a guaranteed effect or investment recommendation.
    if len(summary) > 520:
        summary = summary[:520].rsplit(" ", 1)[0]
    if teaser:
        return (
            f"الخبر ده ممكن يفرق في فهمك لفلوسك: {title}. "
            f"خليني أبسطهالك: {summary} {TEASER_HOOK_AR + ' ' if long_link_expected() else ''}{TEASER_DISCLAIMER_AR}"
        )
    return (
        f"الخبر ده ممكن يفرق في فهمك لفلوسك: {title}. "
        f"خليني أبسطهالك: {summary} "
        "المهم هنا تتابع الرقم أو القرار الرسمي، لأن تأثيره بيختلف حسب ظروف كل شخص. "
        "إنت شايف التطور ده هيأثر على قراراتك المالية؟ اكتب رأيك، "
        "وده محتوى توعوي، مش توصية استثمارية. ابعت الفيديو لحد يهمه الموضوع، واكتب رأيك في التعليقات."
    )


TOPIC_HASHTAGS = (
    (("الناتج المحلي", "gdp", "gross domestic"), "الناتج_المحلي"),
    (("فائدة", "الفيدرالي", "federal reserve", "interest rate", "powell"), "الفائدة"),
    (("تضخم", "inflation", "أسعار المستهلك", "cpi"), "التضخم"),
    (("ذهب", "gold"), "الذهب"),
    (("نفط", "oil", "crude", "برنت"), "النفط"),
    (("دولار", "dollar", "currency", "عملة"), "الدولار"),
    (("بيتكوين", "bitcoin", "crypto", "عملات مشفرة"), "بيتكوين"),
    (("بورصة", "أسهم", "stocks", "wall street", "nasdaq", "s&p"), "الأسهم"),
    (("إنفيديا", "nvidia", "chip", "رقائق", "ai ", "الذكاء الاصطناعي"), "الذكاء_الاصطناعي"),
    (("وظائف", "بطالة", "jobs", "unemployment", "payroll"), "الوظائف"),
    (("مصر", "egypt", "الجنيه"), "اقتصاد_مصر"),
    (("بنك", "bank", "قرض"), "البنوك"),
    (("تجارة", "تعرفة", "tariff", "trade"), "التجارة"),
    (("عقارات", "real estate", "housing", "mortgage"), "العقارات"),
)
DEFAULT_TOPIC_TAGS = P["default_topics"]
TECH_TOPIC_HASHTAGS = (
    (("openai", "chatgpt", "gpt-"), "OpenAI"),
    (("nvidia", "gpu", "blackwell"), "Nvidia"),
    (("google", "gemini", "deepmind"), "Google"),
    (("apple", "iphone", "ios"), "Apple"),
    (("microsoft", "windows", "copilot"), "Microsoft"),
    (("meta ", "llama", "instagram", "whatsapp"), "Meta"),
    (("anthropic", "claude"), "Anthropic"),
    (("security", "breach", "hack", "ransomware", "vulnerability"), "الأمن_السيبراني"),
    (("robot", "robotics", "humanoid"), "الروبوتات"),
    (("chip", "semiconductor", "processor", "tsmc"), "الرقائق"),
    (("startup", "funding round"), "الشركات_الناشئة"),
    (("ai ", "artificial intelligence", "الذكاء الاصطناعي", "machine learning", "model"), "الذكاء_الاصطناعي"),
)


_PERSIAN_SCRIPT = re.compile("[\u06cc\u06a9\u067e\u0686\u06af\u0698]")


def _arabic_tag_ok(tag):
    """Arabic hashtags only: Persian-script chars (ی ک پ چ گ ژ) never ship."""
    return bool(tag) and not _PERSIAN_SCRIPT.search(str(tag))


def topic_hashtags(stories, limit=3):
    """Hashtags (without #) taken from the stories' own topics, never a fixed generic set."""
    tags = []
    for story in stories:
        plan = story.get("plan") if isinstance(story.get("plan"), dict) else {}
        for tag in plan.get("hashtags", []) or []:
            if _arabic_tag_ok(tag) and tag not in tags:
                tags.append(tag)
    blob = " ".join(
        f"{item.get('title', '')} {item.get('summary', '')}" for item in stories
    ).casefold() + " "
    for terms, tag in (TECH_TOPIC_HASHTAGS if IS_TECH else TOPIC_HASHTAGS):
        if tag not in tags and any(term in blob for term in terms):
            tags.append(tag)
    for tag in DEFAULT_TOPIC_TAGS:
        if tag not in tags:
            tags.append(tag)
    return tags[:limit]


def _strip_tracking_params(url):
    """Drop utm_*/at_* and known tracking params without changing the page address itself."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    from newsflow.history import TRACKING_QUERY_KEYS
    raw = str(url or "").strip()
    if not raw.startswith("http"):
        return raw
    parsed = urlsplit(raw)
    query = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True)
             if not k.casefold().startswith(("utm_", "at_")) and k.casefold() not in TRACKING_QUERY_KEYS]
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ""))


def original_link(story):
    """Prefer the publisher's own page over an aggregator (Google News RSS) redirect; no tracking params."""
    for key in ("source_url", "link"):
        value = str(story.get(key) or "").strip()
        host = (urlparse(value).hostname or "").lower()
        if value.startswith("https://") and host and not host.endswith("news.google.com"):
            return _strip_tracking_params(value)
    return _strip_tracking_params(str(story.get("link") or "").strip())


def arabic_title_or_default(title, default):
    title = str(title or "").strip()
    return title if title and is_arabic_text(title, 0.6) else default


def extra_source_lines(story, start: int = 2) -> str:
    """Evergreen topics may list more official pages (name + link); one numbered line each, after the main source."""
    plan = story.get("plan") if isinstance(story.get("plan"), dict) else {}
    extras = (plan.get("evergreen") or {}).get("extra_sources") or []
    return "".join(f"\n{n}. {x['name']}: {x['url']}" for n, x in enumerate(extras, start=start) if x.get("name") and x.get("url"))


def build_short_youtube_metadata(story, script):
    """Short-specific title, two-line benefit summary, numbered source and four hashtags."""
    plan = story.get("plan") if isinstance(story.get("plan"), dict) else {}
    seed = plan.get("headline_ar") or clean_narration(story.get("title", ""))
    seed = str(seed)  # QA: keep the whole title, including any source tail after "|"
    title_seed = arabic_title_or_default(seed, P["default_short_title"]).rstrip(" .،؛:؟!")
    if len(title_seed) > 60:  # short title up to 60 chars; whole phrase, never an ellipsis
        title_seed = fit_title(title_seed, "", 60)
    title = title_seed  # QA: no "| #Shorts" noise in the title; #shorts stays in the description footer
    if plan and os.getenv("NEWSFLOW_TITLE_PATTERNS", "0").strip() == "1":  # R&D format test, default off
        from newsflow import title_patterns
        try:
            _day = int(os.getenv("NEWSFLOW_TEST_DAY", "1") or 1)
        except ValueError:
            _day = 1
        title = title_patterns.from_plan(plan, os.getenv("NEWSFLOW_FORMAT_STYLE", "C").strip().upper(), _day) or title
    if plan:
        _body = plan.get("short_body_ar", "")
        if len(_body) <= 420:
            summary = _body
        else:  # end on a whole sentence, never mid-phrase
            _cut = _body[:420]
            _end = max(_cut.rfind("."), _cut.rfind("؟"), _cut.rfind("!"))
            summary = _cut[:_end + 1] if _end >= 80 else _cut.rsplit(" ", 1)[0]
        why = plan.get("why_it_matters_ar", "") if has_sourced_effect(plan) else ""
    else:
        summary = clean_narration(story.get("summary", ""))[:220].rsplit(" ", 1)[0]
        why = ""
    if isinstance(plan.get("evergreen"), dict) and plan.get("hashtags") and os.getenv("NEWSFLOW_EG_DESC", "1").strip() != "0":
        # Evergreen explainer: search phrase first, official source(s), one-line evergreen disclaimer, 3 topic tags
        _tags = [str(t).lstrip("#") for t in plan["hashtags"]][:2]  # the metadata validator requires exactly four hashtags: #shorts, brand, 2 topic tags
        _desc = (
            f"{title}\n\n{summary}\n\nالمصدر الرسمي:\n1. {_publisher_label(story)}: {original_link(story)}{extra_source_lines(story)}\n\n"
            f"{EVERGREEN_DISCLAIMER_AR}\nلقطات الفيديو: Pexels (Pexels License)\n\n#shorts {P['hashtag']} " + " ".join(f"#{t}" for t in _tags)
        )
        return title[:100], _desc[:5000], [b for b in P["base_tags_short"] if b != "أخبار اقتصادية"] + [t.replace("_", " ") for t in plan["hashtags"]]
    tag_a, tag_b = (topic_hashtags([story], 2) + list(DEFAULT_TOPIC_TAGS))[:2]
    why_line = f"ماذا يعني لك؟ {why}\n\n" if why else ""
    description = (
        f"{summary}\n\n{why_line}"
        f"{attribution_note(story)}المصدر:\n1. {_publisher_label(story)}: {original_link(story)}{extra_source_lines(story)}\n\n"
        + P["short_desc_disclaimer"] + "\n\n"
        f"#shorts {P['hashtag']} #{tag_a} #{tag_b}"
    )
    tags = list(P["base_tags_short"]) + [tag_a.replace("_", " "), tag_b.replace("_", " ")]
    return title[:100], description[:5000], tags


def build_youtube_metadata(stories, script):
    """Build a concise long-form description that preserves sources and all four hashtags."""
    first_plan = (stories or [{}])[0].get("plan") if stories else None
    first_plan = first_plan if isinstance(first_plan, dict) else {}
    lead_title = first_plan.get("headline_ar") or clean_narration((stories or [{}])[0].get("title", ""))
    lead_title = re.sub(r"^(عاجل|آخر الأخبار|أخبار اليوم)\s*[:：-]?\s*", "", lead_title, flags=re.I)
    lead_title = arabic_title_or_default(lead_title, "")
    episode_title = str((stories or [{}])[0].get("episode_title_ar") or "").strip()
    if episode_title and is_arabic_text(episode_title, 0.6):
        _cap = 58 if P["name"] == "bytewatch" else 100
        if P["name"] == "bytewatch":
            title = episode_title if len(episode_title) <= _cap else episode_title[:_cap - 1].rsplit(" ", 1)[0].rstrip("،؛: ") + "…"
        else:
            title = fit_title(episode_title.split("|")[0], "", 50)
    elif lead_title:
        lead_title = lead_title.rstrip(" .،؛:؟!")
        _tpl = P["long_title_multi"] if len(stories) > 1 else P["long_title_one"]
        if P["name"] == "bytewatch":
            _room = 58 - len(_tpl.format(lead=""))
            if len(lead_title) > _room:
                lead_title = lead_title[:_room - 1].rsplit(" ", 1)[0].rstrip("،؛: ") + "…"
            title = _tpl.format(lead=lead_title)
        else:
            title = fit_title(lead_title, " وأخبار المال اليوم" if len(stories) > 1 else "", 50)
    else:
        title = P["default_long_title"]

    topics = topic_hashtags(stories, 3)
    tags = list(P["base_tags_long"])
    tags += [topic.replace("_", " ") for topic in topics]
    tags = list(dict.fromkeys(tags))[:15]
    hashtags = [P["hashtag"]] + [f"#{topic}" for topic in topics]

    story_lines = []
    source_lines = []
    for index, item in enumerate(stories, start=1):
        plan = item.get("plan") if isinstance(item.get("plan"), dict) else None
        if plan:
            number = description_number_suffix(plan)
            story_lines.append(f"{index}. {plan['headline_ar']}{number}\n{attribution_note(item)}" + (f"ماذا يعني لك؟ {plan['why_it_matters_ar']}" if has_sourced_effect(plan) else "").rstrip())
        else:
            item_title = clean_narration(item.get("title", ""))[:160]
            item_summary = clean_narration(item.get("summary", ""))
            if len(item_summary) > 280:
                item_summary = item_summary[:277].rsplit(" ", 1)[0].rstrip("،؛:") + "…"
            story_lines.append(f"{index}. {item_title}\n{item_summary}")
        source_lines.append(f"{index}. {_publisher_label(item)}: {original_link(item)}")
        if len(stories) == 1 and extra_source_lines(item):
            source_lines.extend(extra_source_lines(item, 2).lstrip("\n").split("\n"))

    # Do not paste the entire narration into the description. That can push source
    # links and required hashtags beyond YouTube's 5,000-character limit.
    description = (
        P["long_desc_intro"] + "\n\n"
        + "أبرز الأخبار:\n" + "\n\n".join(story_lines)
        + "\n\nمصادر الأخبار وروابطها:\n" + "\n".join(source_lines)
        + "\n\n" + P["long_desc_disclaimer"]
        + "\n\n" + " ".join(hashtags)
    )
    if len(description) > 5000:
        raise RuntimeError("وصف الفيديو الطويل يتجاوز حد يوتيوب؛ تم إيقافه بدلاً من قص المصادر أو الهاشتاجات.")
    return title, description, tags


def validate_youtube_metadata(title, description, *, short=False):
    """Fail closed if upload metadata is missing, overlong, branded in the title, or tag-incomplete."""
    title = str(title or "").strip()
    description = str(description or "").strip()
    if not title or len(title) > 100:
        raise RuntimeError("عنوان يوتيوب فارغ أو يتجاوز 100 حرف؛ تم إيقاف الرفع.")
    if P["brand"].casefold() in title.casefold():
        raise RuntimeError("اسم القناة لا يجب أن يظهر في العنوان؛ تم إيقاف الرفع.")
    if not description or len(description) > 5000:
        raise RuntimeError("وصف يوتيوب فارغ أو يتجاوز 5000 حرف؛ تم إيقاف الرفع.")
    tag_line = description.splitlines()[-1].strip()
    hashtags = tag_line.split()
    if len(hashtags) != 4 or any(not tag.startswith("#") for tag in hashtags):
        raise RuntimeError("يجب أن ينتهي وصف الفيديو بأربعة هاشتاجات بالضبط؛ تم إيقاف الرفع.")
    required = {P["hashtag"], "#shorts"} if short else {P["hashtag"]}
    if len(set(hashtags)) != 4 or not required.issubset(set(hashtags)):
        raise RuntimeError("هاشتاجات النشر غير مكتملة أو مكررة؛ تم إيقاف الرفع.")
    if any(_PERSIAN_SCRIPT.search(tag) for tag in hashtags):
        raise RuntimeError("هاشتاج بحروف غير عربية (فارسية)؛ تم إيقاف الرفع.")
    if not re.search(r"https://", description):
        raise RuntimeError("روابط المصادر غير موجودة في وصف الفيديو؛ تم إيقاف الرفع.")
    return True

def clean_narration(value):
    """Normalize feed text before TTS to reduce awkward pauses and symbol readings."""
    import html
    text = html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = text.replace("\u200f", " ").replace("\u200e", " ")
    # Keep Arabic brand/story names readable; remove English-only parenthetical aliases
    # that the Arabic card font cannot render consistently (e.g. "(Siemens Energy)").
    text = re.sub(r"\(\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\s*\)", " ", text)
    text = re.sub(r"[|*_~]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\.{2,}", ".", text)
    text = text.replace("…", "،")
    text = re.sub(r"\s*([،؛؟!])\s*", r"\1 ", text)
    # A period between digits is a decimal separator, not sentence punctuation.
    text = re.sub(r"(?<![0-9٠-٩۰-۹])\s*\.\s*|\.(?![0-9٠-٩۰-۹])\s*", ". ", text)
    return text.strip()


# Egyptian voice first (the channel speaks to Egypt), then the Egyptian female voice, then the old Saudi voice
# as a last resort so a voice outage never stalls the channel. Chosen 2026-11-26 on dialect fit; not yet judged by ear.
EDGE_VOICE_DEFAULT = "ar-EG-ShakirNeural"
EDGE_VOICE_FALLBACKS = ("ar-EG-SalmaNeural", "ar-SA-HamedNeural")


def prepare_tts_text(value):
    """Make written Arabic read naturally: spell out percent signs and drop symbols voices skip or mispronounce."""
    from newsflow.scriptwriter import normalize_brands
    text = normalize_brands(clean_narration(value))
    text = re.sub(r"(\d)\s*[%٪]", r"\1 في المئة", text)
    text = text.replace("%", " في المئة").replace("&", " و ").replace("$", " دولار ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def master_audio(raw_path, path, label):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        shutil.move(str(raw_path), str(path))
        print(f"[VOICE_READY] {label} | mastering=skipped")
        return
    try:
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(raw_path),
                "-af",
                "highpass=f=75,lowpass=f=12500,"
                "acompressor=threshold=-18dB:ratio=2.2:attack=18:release=220,"
                "loudnorm=I=-16:TP=-1.5:LRA=10",
                "-codec:a", "libmp3lame", "-q:a", "2", str(path),
            ],
            check=True, capture_output=True,
        )
    finally:
        raw_path.unlink(missing_ok=True)
    print(f"[VOICE_READY] {label} | bytes={path.stat().st_size}")


def _timing_path(path):
    return Path(path).with_suffix(".timing.json")


async def _edge_sentence(sentence, voice, rate):
    """One sentence -> (mp3 bytes, [(word, start_s, end_s)]) using the Edge word boundaries."""
    audio, words = bytearray(), []
    async for chunk in edge_tts.Communicate(sentence, voice, rate=rate, boundary="WordBoundary").stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
        elif chunk["type"] == "WordBoundary":
            start = chunk["offset"] / 10_000_000
            words.append((chunk["text"], start, start + chunk["duration"] / 10_000_000))
    return bytes(audio), words


PAUSE_BETWEEN_SENTENCES = 0.4
TAIL_AFTER_LAST_WORD = 0.12


async def _make_audio_edge(text, path, rate_override=None):
    """Free Microsoft neural Arabic voice (edge-tts), one sentence at a time so each sentence has exact word
    timestamps and a fixed ~0.4 s pause. Writes <audio>.timing.json for caption/cut alignment."""
    voice = os.getenv("NEWSFLOW_TTS_VOICE", EDGE_VOICE_DEFAULT).strip() or EDGE_VOICE_DEFAULT
    rate = rate_override or os.getenv("NEWSFLOW_TTS_RATE", "+8%").strip() or "+8%"
    clean_text = prepare_tts_text(text)
    sentences = [x.strip() for x in re.split(r"(?<=[\.؟!])\s+", clean_text) if x.strip()]
    voice_prep_on = os.getenv("NEWSFLOW_VOICE_PREP", "0").strip() == "1"  # R&D voice test, default off
    if voice_prep_on:
        from newsflow import voice_prep
        sentences = voice_prep.prepare(clean_text) or sentences
    ffmpeg = shutil.which("ffmpeg")
    raw_path = path.with_name(path.stem + ".raw.mp3")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    last_error = None
    for candidate in dict.fromkeys((voice, *EDGE_VOICE_FALLBACKS)):
        pieces, timeline, offset, ok = [], [], 0.0, True
        work = raw_path.parent / (path.stem + ".parts")
        work.mkdir(exist_ok=True)
        try:
            for index, sentence in enumerate(sentences):
                data, words = None, []
                for attempt in range(3):
                    try:
                        data, words = await _edge_sentence(sentence, candidate, rate)
                        if len(data) > 500 and words:
                            break
                    except Exception as exc:  # noqa: BLE001 - retry, then try the fallback voice
                        last_error = exc
                        await asyncio.sleep(2 * (attempt + 1))
                if not data or not words:
                    ok = False
                    break
                mp3 = work / f"s{index:03d}.mp3"
                mp3.write_bytes(data)
                keep = words[-1][2] + TAIL_AFTER_LAST_WORD
                wav = work / f"s{index:03d}.wav"
                subprocess.run([ffmpeg, "-y", "-i", str(mp3), "-t", f"{keep:.3f}", "-ar", "24000", "-ac", "1", str(wav)],
                               check=True, capture_output=True)
                pieces.append(wav)
                for word, start, end in words:
                    timeline.append({"t": word, "s": round(offset + start, 3), "e": round(offset + end, 3)})
                offset += keep
                if index < len(sentences) - 1:
                    gap = work / f"g{index:03d}.wav"
                    gap_s = voice_prep.gap_seconds(sentences[index + 1]) if voice_prep_on else PAUSE_BETWEEN_SENTENCES
                    subprocess.run([ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                                    "-t", f"{gap_s:.3f}", str(gap)], check=True, capture_output=True)
                    pieces.append(gap)
                    offset += gap_s
            if not ok:
                continue
            listing = work / "list.txt"
            listing.write_text("".join(f"file '{item.as_posix()}'\n" for item in pieces), encoding="utf-8")
            subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                            "-codec:a", "libmp3lame", "-q:a", "2", str(raw_path)], check=True, capture_output=True)
            _timing_path(path).write_text(json.dumps(
                {"voice": candidate, "total": round(offset, 3), "words": timeline}, ensure_ascii=False), encoding="utf-8")
            master_audio(raw_path, path, f"Edge neural voice {candidate} rate={rate} sentences={len(sentences)} timed=word-boundary")
            shutil.rmtree(work, ignore_errors=True)
            return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise RuntimeError(f"فشل توليد الصوت المجاني (edge-tts): {type(last_error).__name__ if last_error else 'empty audio'}")


PACE_TOLERANCE = 0.04


def pace_target_wps():
    """NEWSFLOW_PACE_LOCK=1 (default off): the Short's measured words/second must land within 4% of the style target
    (NEWSFLOW_PACE_TARGET_WPS, else the target of NEWSFLOW_FORMAT_STYLE). Returns the target or None."""
    if os.getenv("NEWSFLOW_PACE_LOCK", "0").strip() != "1":
        return None
    raw = os.getenv("NEWSFLOW_PACE_TARGET_WPS", "").strip()
    if raw:
        try:
            return float(raw)
        except ValueError:
            return None
    from newsflow import format_log
    style = format_log.STYLES.get(os.getenv("NEWSFLOW_FORMAT_STYLE", "").strip().upper())
    return float(style["target_wps"]) if style else None


def pace_adjusted_rate(rate: str, measured_wps: float, target_wps: float) -> str:
    """New edge-tts rate ('+8%') that moves measured_wps toward target_wps. Clamped to -35%..+35%."""
    current = float(str(rate).strip().rstrip("%") or 0)
    if measured_wps <= 0 or target_wps <= 0:
        return rate
    new = ((1 + current / 100) * target_wps / measured_wps - 1) * 100
    new = max(-35, min(35, round(new)))
    return f"{new:+d}%"


async def make_audio_edge(text, path):
    """Edge TTS with an optional closed-loop pace lock (at most two corrections, each a full re-synthesis)."""
    target = pace_target_wps()
    rate = os.getenv("NEWSFLOW_TTS_RATE", "+8%").strip() or "+8%"
    await _make_audio_edge(text, path, rate)
    if not target:
        return
    for _ in range(2):
        data = json.loads(_timing_path(path).read_text(encoding="utf-8"))
        total = float(data.get("total") or 0)
        measured = len(data.get("words") or []) / total if total > 0 else 0
        off = abs(measured - target) / target if measured else 1
        print(f"[PACE_LOCK] rate={rate} measured_wps={measured:.2f} target_wps={target:.2f} off={off * 100:.1f}%")
        if off <= PACE_TOLERANCE:
            return
        new_rate = pace_adjusted_rate(rate, measured, target)
        if new_rate == rate:
            return
        rate = new_rate
        await _make_audio_edge(text, path, rate)


def spoken_timing(audio, texts, card_captions):
    """Per-card durations and per-caption durations from the TTS word boundaries.
    Card text is aligned to the spoken words by content (difflib), so intro/outro/disclaimer words that are spoken
    but not shown on a card cannot shift later captions. Returns (card_durations, [caption_durations or None])
    or None when the audio has no usable timing."""
    import difflib
    try:
        data = json.loads(_timing_path(audio).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    words = data.get("words") or []
    total = float(data.get("total") or 0)
    if not words or total <= 0:
        return None
    norm = lambda w: re.sub(r"[^\w]", "", str(w), flags=re.UNICODE)
    spoken_words = [norm(w["t"]) for w in words]
    card_words, owner = [], []
    for index, text in enumerate(texts):
        for w in prepare_tts_text(text).split():
            card_words.append(norm(w)); owner.append(index)
    if not card_words:
        return None
    matcher = difflib.SequenceMatcher(None, spoken_words, card_words, autojunk=False)
    mapped = [None] * len(card_words)
    matched = 0
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            mapped[block.b + k] = block.a + k
            matched += 1
    if matched < 0.6 * len(card_words):
        print(f"[CAPTION_TIMING_FALLBACK] only {matched}/{len(card_words)} card words matched the speech; using length estimate")
        return None
    # fill gaps with the next mapped spoken index (or the previous one at the end)
    nxt = None
    for j in range(len(mapped) - 1, -1, -1):
        if mapped[j] is None:
            mapped[j] = nxt
        else:
            nxt = mapped[j]
    prev = 0
    for j in range(len(mapped)):
        if mapped[j] is None:
            mapped[j] = prev
        else:
            prev = mapped[j]
    start_of = lambda j: words[mapped[j]]["s"]
    first_idx = {}
    for j, o in enumerate(owner):
        first_idx.setdefault(o, j)
    starts = [0.0 if o == 0 else start_of(first_idx[o]) if o in first_idx else None for o in range(len(texts))]
    for o in range(len(starts)):
        if starts[o] is None:
            starts[o] = starts[o - 1] if o else 0.0
    ends = starts[1:] + [total]
    card_durations = [max(0.5, e - s) for s, e in zip(starts, ends)]
    per_card, j = [], 0
    for o, caps in enumerate(card_captions):
        caps = caps or []
        n = [len(clean_narration(x).split()) for x in caps]
        cw = sum(1 for x in owner if x == o)
        if not caps or sum(n) != cw:
            per_card.append(None)
            j += cw
            continue
        cs = [start_of(j + sum(n[:k])) for k in range(len(n))]
        cs[0] = starts[o]
        per_card.append([max(0.2, y - x) for x, y in zip(cs, cs[1:] + [ends[o]])])
        j += cw
    print(f"[CAPTION_TIMING] aligned {matched}/{len(card_words)} card words to {len(words)} spoken words")
    return card_durations, per_card


async def make_audio(text, path):
    """Default: free Edge neural voice. Fish Audio only when NEWSFLOW_TTS_PROVIDER=fish."""
    if os.getenv("NEWSFLOW_TTS_PROVIDER", "edge").strip().lower() != "fish":
        return await make_audio_edge(text, path)
    return await make_audio_fish(text, path)


async def make_audio_fish(text, path):
    """Generate the user's cloned WealthRadar voice through Fish Audio, then master it."""
    api_key = os.getenv("FISH_AUDIO_API_KEY", "").strip()
    reference_id = os.getenv("FISH_AUDIO_REFERENCE_ID", "").strip()
    model = os.getenv("FISH_AUDIO_MODEL", "s2.1-pro-free").strip()
    if not api_key:
        raise RuntimeError("FISH_AUDIO_API_KEY غير موجود في GitHub Secrets؛ لن نستخدم صوتاً بديلاً.")
    if not reference_id:
        raise RuntimeError("FISH_AUDIO_REFERENCE_ID غير موجود في GitHub Secrets؛ لن نستخدم صوتاً بديلاً.")
    clean_text = clean_narration(text)
    payload = json.dumps(
        {"text": clean_text, "reference_id": reference_id, "format": "mp3"},
        ensure_ascii=False,
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "model": model,
            "Accept": "audio/mpeg",
            "User-Agent": P["user_agent"],
        },
        method="POST",
    )
    raw_path = path.with_name(path.stem + ".raw.mp3")
    try:
        with urllib.request.urlopen(request, timeout=240) as response:
            audio = response.read()
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read(500).decode("utf-8", errors="replace")
        except Exception:
            detail = ""
        detail = " ".join(detail.split()).replace(api_key, "[REDACTED]")[:300]
        raise RuntimeError(
            f"Fish Audio رفض توليد الصوت (HTTP {exc.code}). "
            f"{detail or 'راجع المفتاح والرصيد وVoice ID واسم النموذج.'}"
        ) from None
    if len(audio) < 1000:
        raise RuntimeError("Fish Audio أعاد ملفاً صوتياً فارغاً أو غير مكتمل.")
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(audio)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        shutil.move(str(raw_path), str(path))
        print(f"[VOICE_READY] Fish Audio | model={model} | mastering=skipped")
        return
    try:
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(raw_path),
                "-af",
                "highpass=f=75,lowpass=f=12500,"
                "acompressor=threshold=-18dB:ratio=2.2:attack=18:release=220,"
                "loudnorm=I=-16:TP=-1.5:LRA=10",
                "-codec:a", "libmp3lame", "-q:a", "2", str(path),
            ],
            check=True, capture_output=True,
        )
    finally:
        raw_path.unlink(missing_ok=True)
    print(f"[VOICE_READY] Fish Audio cloned voice | model={model} | bytes={path.stat().st_size}")


def find_font(bold=False):
    from newsflow.rendering import _font_path

    try:
        return _font_path(bold)
    except RuntimeError:
        return None


SOURCE_DISPLAY_NAMES = {
    "CNN Business عربية - أسواق المال": "سي إن إن بيزنس بالعربية - أسواق المال",
    "CNN Business عربية - أخبار الشركات": "سي إن إن بيزنس بالعربية - أخبار الشركات",
    "CNBC عربية - أسواق المال": "سي إن إن بيزنس بالعربية - أسواق المال",
    "CNBC عربية - أخبار الشركات": "سي إن إن بيزنس بالعربية - أخبار الشركات",
    "BBC Arabic": "بي بي سي عربي",
    "Al Jazeera": "الجزيرة",
    "IMF": "صندوق النقد الدولي",
    "UN News Arabic": "أخبار الأمم المتحدة",
}


def source_display_name(value: str) -> str:
    return SOURCE_DISPLAY_NAMES.get(str(value or "").strip(), "مصدر الخبر")


_BREAK_BEFORE = ("في", "إلى", "على", "من", "عن", "مع", "عند", "بعد", "قبل", "حتى", "لكن", "ثم", "بينما", "حيث", "أن", "إن")


def _split_clause(words, max_words):
    """Split a long clause at a natural break (before a preposition or conjunction) nearest its middle."""
    if len(words) <= max_words:
        return [" ".join(words)]
    mid = len(words) / 2
    cands = [i for i in range(3, len(words) - 2) if words[i] in _BREAK_BEFORE or words[i].startswith("و") and len(words[i]) > 3]
    cut = min(cands, key=lambda i: abs(i - mid)) if cands else int(round(mid))
    return _split_clause(words[:cut], max_words) + _split_clause(words[cut:], max_words)


def _phrase_captions(value, max_words=7):
    """Split on clause ends so a caption never breaks mid-phrase; long clauses break before a preposition/conjunction."""
    text = clean_narration(value)
    clauses = [c.strip() for c in re.split(r"(?<=[\.؟!،؛:])\s+", text) if c.strip()]
    out = []
    for clause in clauses:
        out += _split_clause(clause.split(), max_words)
    for i in range(len(out) - 1):  # never end a caption on a dangling preposition
        w = out[i].split()
        if len(w) > 3 and w[-2] in ("أن", "إن", "أنّ"):  # "وذكر المصدر أن الذهب" -> keep "أن الذهب" together
            out[i] = " ".join(w[:-2]); out[i + 1] = " ".join(w[-2:]) + " " + out[i + 1]
            continue
        if len(w) > 2 and w[-1] in _BREAK_BEFORE:
            out[i] = " ".join(w[:-1]); out[i + 1] = w[-1] + " " + out[i + 1]
    merged = []
    for cap in out:
        if merged and len(cap.split()) <= 2 and len(merged[-1].split()) + len(cap.split()) <= max_words + 1:
            merged[-1] += " " + cap
        else:
            merged.append(cap)
    return merged or ["تابع التفاصيل"]


def caption_phrases(value, words_per_caption=4):
    """Create short Arabic captions that refresh with every moving B-roll cut."""
    if True:  # QA: whole clauses, never mid-phrase fragments
        return _phrase_captions(value, max(words_per_caption + 1, 6))
    words = clean_narration(value).split()
    return [
        " ".join(words[index:index + words_per_caption])
        for index in range(0, len(words), words_per_caption)
    ] or ["تابع التفاصيل"]


def split_required_hashtags(description, *, short=False):
    """Separate the mandatory four-tag footer so later edits cannot truncate it."""
    base = str(description or "").strip()
    if not base:
        raise RuntimeError("وصف يوتيوب فارغ؛ تم إيقاف الرفع.")
    lines = base.splitlines()
    tag_line = lines[-1].strip()
    hashtags = tag_line.split()
    if len(hashtags) != 4 or any(not tag.startswith("#") for tag in hashtags):
        raise RuntimeError("الوصف يجب أن ينتهي بأربعة هاشتاجات قبل إضافة بيانات الترخيص.")
    required = {P["hashtag"], "#shorts"} if short else {P["hashtag"]}
    if len(set(hashtags)) != 4 or not required.issubset(set(hashtags)):
        raise RuntimeError("الهاشتاجات المطلوبة ناقصة أو مكررة.")
    return "\n".join(lines[:-1]).rstrip(), tag_line


def append_long_video_link(description, long_video_url):
    """Add the verified companion episode URL without disturbing source links or hashtags."""
    url = str(long_video_url or "").strip()
    if not url:
        return description
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.casefold() != "youtu.be" or not parsed.path.strip("/"):
        raise RuntimeError("رابط الحلقة الطويلة غير صالح؛ لم نضفه إلى وصف Short.")
    body, footer = split_required_hashtags(description, short=True)
    if url not in body:
        body = f"{body}\n\nشاهد الحلقة الكاملة المرتبطة بهذا الخبر: {url}"
    return f"{body}\n\n{footer}"


def append_broll_attribution(description, video_path, *, short=False):
    """Require a valid Pexels manifest and preserve sources and hashtags in full."""
    manifest_path = video_path.with_suffix(".broll-manifest.json")
    if not manifest_path.is_file():
        raise RuntimeError("ملف توثيق لقطات Pexels غير موجود؛ أوقفنا تجهيز وصف النشر.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        raise RuntimeError("ملف توثيق لقطات Pexels غير صالح؛ أوقفنا تجهيز وصف النشر.") from None
    allowed = {
        "Pexels": "Pexels License",
        "Pixabay": "Pixabay Content License",
        "Pexels+Pixabay": "Pexels License + Pixabay Content License",
    }
    if allowed.get(manifest.get("provider")) != manifest.get("license"):
        raise RuntimeError("بيانات ترخيص B-roll غير مطابقة؛ أوقفنا تجهيز وصف النشر.")
    page_prefix = {"Pexels": "https://www.pexels.com/", "Pixabay": "https://pixabay.com/"}
    credits, seen, used = [], set(), []
    for source in manifest.get("sources", []):
        page = str(source.get("source_page") or "").strip()
        name = str(source.get("provider") or "Pexels")
        photographer = str(source.get("photographer") or f"مصور {name}").strip()
        if name not in page_prefix or not page.startswith(page_prefix[name]) or page in seen:
            continue
        seen.add(page)
        if name not in used:
            used.append(name)
        credits.append(f"- {photographer} / {name}: {page}")
        if len(credits) >= 12:
            break
    if not credits:
        raise RuntimeError("لا توجد روابط إسناد صالحة لمقاطع Pexels؛ أوقفنا تجهيز وصف النشر.")
    body, hashtag_line = split_required_hashtags(description, short=short)
    label = " + ".join(f"{name} ({'Pexels License' if name == 'Pexels' else 'Pixabay Content License'})" for name in used)
    # Pexels and Pixabay licences do not require attribution (checked on their licence pages, Dec 1);
    # one compact line replaces 8-12 per-clip links. Per-clip credits stay in the .broll-manifest.json.
    attribution = f"لقطات الفيديو: {label}"
    result = body + "\n\n" + attribution + "\n\n" + hashtag_line
    if len(result) > 5000:
        raise RuntimeError("إضافة إسناد لقطات Pexels تتجاوز حد يوتيوب؛ تم إيقاف الرفع بدلاً من حذف الروابط أو الهاشتاجات.")
    return result


AFFILIATE_BLOCK = (
    "📚 كتب مالية للقراءة:\n"
    "As an Amazon Associate I earn from qualifying purchases.\n"
    "- الأب الغني والأب الفقير: https://www.amazon.eg/dp/B0C6779GHV?tag=sete08a-21\n"
    "- Psychology of Money: https://www.amazon.eg/dp/0857197681?tag=sete08a-21\n"
    "- The Intelligent Investor: https://www.amazon.eg/dp/0063356724?tag=sete08a-21\n"
    "لينك أفلييت: ممكن آخد عمولة من غير ما تدفع أكتر"
)


def add_affiliate_block(description, *, short=False):
    """Add the book affiliate block below the body and above the mandatory hashtag footer."""
    # Paused until the affiliate category / Associates Store ID is settled: opt-in only.
    if os.getenv("NEWSFLOW_AFFILIATE_ENABLED", "false").strip().lower() != "true":
        return description
    if "tag=sete08a-21" in str(description or ""):
        return description
    body, hashtag_line = split_required_hashtags(description, short=short)
    result = body + "\n\n" + AFFILIATE_BLOCK + "\n\n" + hashtag_line
    if len(result) > 5000:
        return description
    return result


def add_private_review_notice(description, *, short=False):
    """Mark a private review copy without dropping any source links or required hashtags."""
    # The notice is opt-in: it must never leak into a description that goes public.
    if os.getenv("NEWSFLOW_PRIVATE_REVIEW_NOTICE", "false").strip().lower() != "true":
        return description
    notice = (
        "نسخة مراجعة خاصة — ليست معتمدة للنشر العام بعد. "
        "التحقق المستقل من الوقائع ومراجعة المصادر مطلوبان قبل إتاحتها للعامة."
    )
    body, hashtag_line = split_required_hashtags(description, short=short)
    result = notice + "\n\n" + body + "\n\n" + hashtag_line
    if len(result) > 5000:
        raise RuntimeError("إضافة تنبيه المراجعة الخاصة تتجاوز حد يوتيوب؛ تم إيقاف الرفع.")
    return result


def planned_cards(story_list, *, short=False):
    """Scene cards for the planned Arabic script. Returns (cards, spoken_text_per_card) so timing follows speech length."""
    if short:
        story = story_list[0]
        plan = story["plan"]
        spoken = make_short_script(story)
        card = {
            "heading": "", "title": plan["headline_ar"], "body": "",
            "headline": plan["headline_ar"] if IS_TECH else "", "key_number": plan.get("key_number_ar", ""),
            "captions": caption_phrases(spoken.replace(plan["headline_ar"], "", 1).lstrip(" .،:؛") if IS_TECH else spoken, words_per_caption=6),
        }
        closing = short_closing_line()
        if short_closing_on() and spoken.endswith(closing + "."):
            main = spoken[: -len(closing) - 1].rstrip()
            card["captions"] = caption_phrases(main, words_per_caption=6)
            end = {"heading": "", "title": end_disclaimer_ar(), "body": short_end_source_line(story), "headline": "",
                   "key_number": "", "captions": caption_phrases(closing, words_per_caption=6),
                   "end_lines": [end_disclaimer_ar(), short_end_source_line(story)]}
            return [card, end], [main, closing + "."]
        return [card], [spoken]
    script = make_planned_script(story_list)
    paragraphs = script.split("\n\n")
    # make_planned_script emits exactly: lead headline, greeting, one paragraph per story, outro.
    # A positional slip here bleeds one story's captions under another story's strap, so fail closed.
    if len(paragraphs) != len(story_list) + 3:
        raise RuntimeError("فقرات السيناريو لا تطابق الخطة؛ أوقفنا الرندر بدلاً من خلط التسميات بين الأخبار.")
    cards, spoken = [], []
    intro_text = paragraphs[0] + " " + paragraphs[1]
    _lead_headline = story_list[0]["plan"]["headline_ar"] if P["name"] == "bytewatch" else ""
    cards.append({
        "heading": "", "title": _lead_headline, "body": "", "headline": _lead_headline, "key_number": "",
        "captions": caption_phrases(
            intro_text.replace(_lead_headline, "", 1).lstrip(" .،:؛") if _lead_headline else intro_text,
            words_per_caption=6),
    })
    spoken.append(intro_text)
    for story, text in zip(story_list, paragraphs[2:2 + len(story_list)]):
        plan = story["plan"]
        _cap_text = text
        if P["name"] == "bytewatch":
            _cap_text = re.sub(r"^\s*الخبر [^:]{1,12}:\s*", "", _cap_text)
            _cap_text = _cap_text.replace(plan["headline_ar"], "", 1).lstrip(" .،:؛")
        cards.append({
            "heading": "", "title": plan["headline_ar"], "body": "",
            "headline": plan["headline_ar"], "key_number": plan.get("key_number_ar", ""),
            "captions": caption_phrases(_cap_text, words_per_caption=6),
        })
        spoken.append(text)
    outro_text = paragraphs[-1]
    cards.append({
        "heading": "", "title": "", "body": "", "headline": "", "key_number": "",
        "captions": caption_phrases(outro_text, words_per_caption=6),
    })
    spoken.append(outro_text)
    return cards, spoken


def _private_review_passable(result):
    """PRIVATE review only: a story whose claims are not contradicted may be rendered as UNVERIFIED."""
    claims = result.get("claims") or []
    if not claims or str(result.get("decision") or "") == "contradicted":
        return False
    return all(str(c.get("verdict") or "") != "contradicted" for c in claims if isinstance(c, dict))


_LATIN_IN_DESC = ("Financial Times", "Wall Street Journal", "BBC News", "Reuters", "Bloomberg", "The Guardian")


def _publisher_label(story):
    from newsflow.scriptwriter import publisher_name
    if not story.get("source"):
        return "المصدر الأصلي"
    name = publisher_name(story)
    head = re.split(r"\s+[-\u2013\u2014]\s+", str(story.get("source")).strip())[0].strip()
    return f"{name} ({head})" if head in _LATIN_IN_DESC else name


def fit_title(lead, suffix, limit=100):
    """Whole-phrase title: keep the suffix only if everything fits; never cut a phrase with an ellipsis."""
    lead = str(lead or "").strip().rstrip(" .،؛:؟!")
    full = f"{lead}{suffix}"
    if len(full) <= limit:
        return full
    if len(lead) <= limit:
        return lead
    cut = lead[:limit]
    for sep in ("،", ":", " - ", " و", " في ", " مع "):
        pos = cut.rfind(sep)
        if pos >= 30:
            return cut[:pos].rstrip(" ،:-")
    return cut.rsplit(" ", 1)[0]


_DATA_FEED_CREDIT = re.compile(r"api|بيانات|خلاصة|feed", re.I)


def _named_outlet(src):
    """Attribution must name a real outlet, never a data feed or API label."""
    return isinstance(src, dict) and src.get("name") and not _DATA_FEED_CREDIT.search(str(src["name"]))


def _according_to(name) -> str:
    name = str(name).strip()
    return f"وفقاً لل{name[2:]}" if name.startswith("ال") and len(name) > 3 else f"وفقاً ل{name}"


def attribution_prefix(story):
    src = story.get("attribution_source") if story.get("fact_check_status") in ("supported_single_source", "supported_live_data") else None
    if _named_outlet(src):
        from newsflow.scriptwriter import PUBLISHER_ALIASES
        return f"{_according_to(PUBLISHER_ALIASES.get(str(src['name']).strip(), src['name']))}، "
    if isinstance(story.get("plan"), dict) and story["plan"].get("thin"):
        return ""  # the thin narration already names the publisher
    from newsflow.scriptwriter import publisher_name
    return f"{_according_to(publisher_name(story))}، " if story.get("source") else ""


def attribution_note(story):
    src = story.get("attribution_source") if story.get("fact_check_status") in ("supported_single_source", "supported_live_data") else None
    return f"وفقاً لـ {src['name']}: {src['url']}\n" if _named_outlet(src) and src.get("url") else ""


def _single_source_ok(result):
    src = result.get("single_source")
    return isinstance(src, dict) and bool(src.get("domain")) and result.get("decision") != "contradicted"


def apply_short_audio_bed(audio):
    """R&D flag, default off (NEWSFLOW_AUDIO_BED=1): quiet bed 20 dB under the voice plus one soft click at the first
    number. Never fails the run: on any error the voice file stays as it was."""
    if os.getenv("NEWSFLOW_AUDIO_BED", "0").strip() != "1":
        return
    from newsflow import audio_bed
    try:
        info = audio_bed.apply_to(Path(audio), _timing_path(audio))
        print(f"[AUDIO_BED] voice_mean={info['voice_mean_db']:.1f}dB bed={info['bed_target_db']:.1f}dB clicks={info['clicks']}")
    except Exception as exc:  # noqa: BLE001 - the bed is optional
        print(f"[AUDIO_BED] skipped: {type(exc).__name__}")


def make_video(title, audio, output, short=False, stories=None, portrait=None):
    # A vertical long-form video is still a regular video; only Shorts have a 180s cap.
    portrait = short if portrait is None else portrait
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe غير متاح للتحقق من مدة الصوت")
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
        check=True, capture_output=True, text=True,
    )
    total_duration = float(probe.stdout.strip())
    story_list = stories or []
    if story_list and all(isinstance(item.get("plan"), dict) for item in story_list):
        cards, spoken = planned_cards(story_list, short=short)
        weights = [max(40, len(text)) for text in spoken]
        weight_total = sum(weights)
        durations = [total_duration * weight / weight_total for weight in weights]
        durations[-1] += total_duration - sum(durations)
        timed = spoken_timing(audio, spoken, [card.get("captions") for card in cards])
        if timed:
            durations = timed[0]
            durations[-1] += total_duration - sum(durations)
            for card, times in zip(cards, timed[1]):
                if times:
                    card["caption_times"] = times
            print("[CAPTION_TIMING] word-boundary timing applied")
        render_broll_video(cards, durations, audio, output, portrait=portrait)
        if short and os.getenv("NEWSFLOW_FORMAT_STYLE", "").strip():  # R&D format test, default off
            from newsflow import format_log
            format_log.register_render(output, os.getenv("NEWSFLOW_FORMAT_STYLE"), os.getenv("NEWSFLOW_TEST_DAY", "1"),
                                       spoken, len(cards), total_duration)
        print(f"[BROLL_RENDER_COMPLETE] cards={len(cards)} orientation={'portrait' if portrait else 'landscape'} layout=planned")
        if short and os.getenv("NEWSFLOW_NUMBER_CARD_F0", "0").strip() == "1" and story_list:  # R&D, default off
            from newsflow import number_card
            print(f"[NUMBER_CARD_F0] applied={number_card.apply_frame0(output, story_list[0])}")
        return
    opening = make_opening_hook(story_list)
    cards = [{
        "heading": "المقدمة",
        "title": opening,
        "body": P["card_intro_heading_body"],
        "captions": caption_phrases(opening),
    }]
    for index, story in enumerate(story_list, start=1):
        story_title = clean_narration(story.get("title", ""))
        story_summary = clean_narration(story.get("summary", ""))
        cards.append({
            "heading": f"الخبر {index:02d}، {source_display_name(story.get('source', 'المصدر'))}",
            "title": story_title,
            "body": story_summary[:180] or "راجع رابط المصدر لمعرفة التفاصيل الكاملة.",
            "captions": caption_phrases(f"{story_title}. {story_summary[:1800]}"),
        })
    closing = "تابع المصدر الأصلي، وقارن المعلومات قبل أي قرار مالي."
    cards.append({
        "heading": "الخلاصة",
        "title": "قبل أي قرار مالي",
        "body": "تابع المصدر الأصلي، وقارن المعلومات قبل أي قرار مالي.",
        "captions": caption_phrases(closing),
    })

    weights = [max(90, len(card["title"]) + len(card["body"])) for card in cards]
    weight_total = sum(weights)
    durations = [total_duration * weight / weight_total for weight in weights]
    durations[-1] += total_duration - sum(durations)

    # Moving licensed footage is mandatory. Never fall back to static cards.
    render_broll_video(cards, durations, audio, output, portrait=portrait)
    print(f"[BROLL_RENDER_COMPLETE] cards={len(cards)} orientation={'portrait' if portrait else 'landscape'}")

def validate_video(
    video_path: Path,
    audio_path: Path,
    expected_short: bool = False,
    expected_portrait: bool | None = None,
):
    expected_portrait = expected_short if expected_portrait is None else expected_portrait
    if expected_short and not expected_portrait:
        raise RuntimeError("يجب أن تكون مقاطع Shorts رأسية.")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe غير متاح للتحقق من الفيديو")
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height",
         "-of", "json", str(video_path)],
        check=True, capture_output=True, text=True
    )
    data = json.loads(probe.stdout)
    streams = data.get("streams", [])
    if not any(stream.get("codec_type") == "video" for stream in streams):
        raise RuntimeError("فشل فحص الفيديو: لا يوجد مسار صورة")
    if not any(stream.get("codec_type") == "audio" for stream in streams):
        raise RuntimeError("فشل فحص الفيديو: لا يوجد مسار صوت")
    duration = float(data.get("format", {}).get("duration", 0))
    video_stream = next(stream for stream in streams if stream.get("codec_type") == "video")
    width = int(video_stream.get("width", 0))
    height = int(video_stream.get("height", 0))
    expected_dimensions = (1080, 1920) if expected_portrait else (1920, 1080)
    if (width, height) != expected_dimensions:
        orientation = "رأسياً" if expected_portrait else "أفقياً"
        raise RuntimeError(
            f"فشل فحص أبعاد الفيديو: يجب أن يكون {orientation} بمقاس "
            f"{expected_dimensions[0]}×{expected_dimensions[1]}، والموجود {width}×{height}"
        )
    if expected_short and duration > 180:
        raise RuntimeError("فشل فحص النسخة القصيرة: المدة تتجاوز 3 دقائق")
    audio_probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        check=True, capture_output=True, text=True
    )
    audio_duration = float(audio_probe.stdout.strip())
    if duration <= 0 or abs(duration - audio_duration) > 2.5:
        raise RuntimeError(
            f"فشل فحص تزامن الصوت والصورة: video={duration:.2f}s audio={audio_duration:.2f}s"
        )
    if video_path.stat().st_size < 100_000:
        raise RuntimeError("حجم الفيديو صغير بشكل غير طبيعي؛ تم إيقاف الرفع")
    print(f"[VIDEO_QA_OK] duration={duration:.1f}s bytes={video_path.stat().st_size}")

def create_youtube_credentials():
    from google.oauth2.credentials import Credentials
    required = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError("أسرار YouTube ناقصة في GitHub Secrets: " + ", ".join(missing))
    return Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        scopes=[
            "https://www.googleapis.com/auth/youtube.upload",
            "https://www.googleapis.com/auth/youtube.readonly",
        ],
    )


def validate_youtube_auth():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request

    creds = create_youtube_credentials()
    try:
        creds.refresh(Request())
    except RefreshError as exc:
        if "invalid_grant" in str(exc):
            raise RuntimeError(
                "فشل تجديد صلاحية YouTube (invalid_grant). غالباً Refresh Token منتهي أو ملغي، "
                "أو لا يطابق Client ID وClient Secret. أنشئ Refresh Token جديداً من نفس OAuth Client "
                "وحدّث أسرار GitHub الثلاثة معاً. إذا كان التطبيق في وضع Testing فقد تنتهي صلاحية "
                "Refresh Token بعد 7 أيام. لم يتم رفع أي فيديو."
            ) from None
        raise RuntimeError(
            "تعذر تجديد صلاحية YouTube؛ راجع إعدادات OAuth وGitHub Secrets. لم يتم رفع أي فيديو. "
            + type(exc).__name__
        ) from None
    if not creds.valid:
        raise RuntimeError("Google لم يؤكد صلاحية Access Token؛ لم يتم رفع أي فيديو.")
    print("[AUTH_OK] تم تجديد صلاحية YouTube بنجاح.")
    return creds


def upload_status_body(privacy: str) -> dict:
    """The status block for videos.insert. Realistic synthetic narration is disclosed (owner rule 2026-11-26)."""
    body = {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}
    if privacy == "public" or os.getenv("NEWSFLOW_DECLARE_SYNTHETIC", "true").strip().lower() not in {"0", "false", "no"}:
        body["containsSyntheticMedia"] = True  # status.containsSyntheticMedia, Data API since 2024-10-30
    return body


def resolve_upload_privacy(privacy_override: str | None = None) -> str:
    status = str(
        privacy_override or os.getenv("YOUTUBE_PRIVACY_STATUS", "private")
    ).strip().lower()
    if status != "private":
        raise ValueError(f"{P['brand']} uploads are restricted to PRIVATE privacy.")
    return status


def verify_target_channel(youtube, expected_title: str | None = None) -> str:
    """Verify the authenticated account owns exactly one WealthRadar channel before upload."""
    expected = str(
        expected_title or os.getenv("YOUTUBE_EXPECTED_CHANNEL_TITLE", P["expected_title"])
    ).strip().casefold()
    try:
        response = youtube.channels().list(
            part="snippet", mine=True, maxResults=50
        ).execute()
    except Exception:
        raise RuntimeError(
            "تعذر التحقق من قناة WealthRadar عبر channels.list(mine=true). "
            "لن يتم رفع أي فيديو؛ قد لا تتضمن صلاحية OAuth الحالية القراءة المطلوبة."
        ) from None
    expected_id = os.getenv("YOUTUBE_EXPECTED_CHANNEL_ID", "").strip()
    if expected_id:
        # Stricter than a title match: the display name can be rebranded, the channel ID cannot.
        matches = [item for item in response.get("items", []) if str(item.get("id", "")) == expected_id]
    else:
        matches = [
            item for item in response.get("items", [])
            if str(item.get("snippet", {}).get("title", "")).strip().casefold() == expected
        ]
    if len(matches) != 1 or not matches[0].get("id"):
        raise RuntimeError(
            "تعذر تأكيد قناة WealthRadar المستهدفة بشكل فريد؛ تم إيقاف الرفع."
        )
    channel_id = str(matches[0]["id"])
    print(f"[CHANNEL_VERIFIED] title={expected_title or 'WealthRadar'} id={channel_id}")
    return channel_id


def hold_private(youtube, video_id: str) -> bool:
    """Hold a video: private AND no publish time. A privacy-only update can leave status.publishAt in place, and YouTube
    then publishes the video at that time. The body omits publishAt (an update resets unspecified fields), then the status
    is read back; True only when it is private with no publishAt."""
    youtube.videos().update(
        part="status",
        body={"id": video_id, "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False}},
    ).execute()
    items = youtube.videos().list(part="status", id=video_id).execute().get("items", [])
    status = items[0].get("status", {}) if items else {}
    ok = status.get("privacyStatus") == "private" and not status.get("publishAt")
    print(f"[HOLD_PRIVATE] {video_id} privacy={status.get('privacyStatus')} publishAt={status.get('publishAt') or 'none'} ok={ok}")
    return ok


def held_ids() -> set:
    return {item.strip() for item in os.getenv("NEWSFLOW_HELD_IDS", "").replace("\n", ",").split(",") if item.strip()}


def hold_audit(youtube, held=None, max_pages: int = 6) -> list:
    """List every non-public upload with its privacy and publishAt (ids only, no titles), and force-hold any video in the
    held list that is public or scheduled. Returns the findings. Never raises: an audit problem must not fail a run."""
    held = held_ids() if held is None else set(held)
    findings = []
    try:
        channels = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        playlist = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        for _ in range(max_pages):
            resp = youtube.playlistItems().list(part="contentDetails", playlistId=playlist, maxResults=50,
                                                pageToken=token).execute()
            ids += [i["contentDetails"]["videoId"] for i in resp.get("items", [])]
            token = resp.get("nextPageToken")
            if not token:
                break
        for start in range(0, len(ids), 50):
            batch = ids[start:start + 50]
            for video in youtube.videos().list(part="status", id=",".join(batch)).execute().get("items", []):
                status = video.get("status", {})
                privacy, publish_at = status.get("privacyStatus"), status.get("publishAt") or ""
                vid = video.get("id")
                if privacy != "public" or publish_at:
                    print(f"[HOLD_AUDIT] {vid} privacy={privacy} publishAt={publish_at or 'none'}")
                    findings.append({"id": vid, "privacy": privacy, "publishAt": publish_at})
                if vid in held and (privacy != "private" or publish_at):
                    try:
                        ok = hold_private(youtube, vid)
                    except Exception as exc:  # noqa: BLE001
                        ok = False
                        print(f"[HOLD_AUDIT_FORCE_ERROR] {vid} {type(exc).__name__}")
                    print(f"[HOLD_AUDIT_FORCED] {vid} ok={ok}")
                    findings.append({"id": vid, "forced": True, "ok": ok})
        print(f"[HOLD_AUDIT_DONE] checked={len(ids)} held_list={len(held)}")
    except Exception as exc:  # noqa: BLE001
        print(f"[HOLD_AUDIT_ERROR] {type(exc).__name__}")
    return findings


def run_hold_audit(credentials=None) -> list:
    if os.getenv("YOUTUBE_UPLOAD_ENABLED", "false").lower() != "true":
        return []
    try:
        from googleapiclient.discovery import build
        return hold_audit(build("youtube", "v3", credentials=credentials or create_youtube_credentials()))
    except Exception as exc:  # noqa: BLE001
        print(f"[HOLD_AUDIT_ERROR] {type(exc).__name__}")
        return []


def recheck_private_after_upload(youtube, video_id: str) -> None:
    """Re-read privacyStatus a while after upload. If not private: force private via the API, then fail the run."""
    import time
    time.sleep(int(os.getenv("NEWSFLOW_PRIVACY_RECHECK_SECONDS", "120")))
    current = None
    try:
        items = youtube.videos().list(part="status", id=video_id).execute().get("items", [])
        current = items[0].get("status", {}).get("privacyStatus") if items else None
    except Exception as exc:
        print(f"[PRIVACY_RECHECK_ERROR] {video_id} {type(exc).__name__}")
    print(f"[PRIVACY_RECHECK] {video_id} privacy={current}")
    if current != "private":
        try:
            hold_private(youtube, video_id)
            print(f"[PRIVACY_FORCED_PRIVATE] {video_id}")
        except Exception as exc:
            print(f"[PRIVACY_FORCE_FAILED] {video_id} {type(exc).__name__}")
        raise RuntimeError(f"Video {video_id} was not private after upload (saw {current}); forced private and stopped.")


PUBLIC_OK_STATUSES = {"supported", "supported_single_source", "supported_live_data"}


def routine_public() -> bool:
    """Routine daily run: uploads that passed every gate (named source, readable body, validators) go public."""
    return os.getenv("NEWSFLOW_ROUTINE_PUBLIC", "false").strip().lower() == "true" and auto_public_enabled()


def scheduled_publish_at(now=None) -> str:
    """NEWSFLOW_PUBLISH_DELAY_HOURS>0: RFC3339 UTC time for YouTube's publishAt (private until then), else ''."""
    try:
        hours = float(os.getenv("NEWSFLOW_PUBLISH_DELAY_HOURS", "0") or 0)
    except ValueError:
        return ""
    if hours <= 0:
        return ""
    import datetime as _dt
    base = now or _dt.datetime.now(_dt.timezone.utc)
    return (base + _dt.timedelta(hours=hours)).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def auto_public_enabled() -> bool:
    return os.getenv("NEWSFLOW_AUTO_PUBLIC", "false").strip().lower() == "true"


def public_title_problem(title: str) -> str:
    """Return why a title is not clean enough to publish publicly, or an empty string."""
    t = re.sub(r"#\w+", " ", str(title or "")).strip(" |")
    if not t:
        return "empty"
    if "\u2026" in t or t.endswith("..."):
        return "truncated"
    arabic = len(re.findall(r"[\u0600-\u06ff]", t))
    latin = len(re.findall(r"[A-Za-z]", t))
    if arabic < 8:
        return "not_arabic"
    if latin > 0.15 * (arabic + latin):
        return "too_much_latin"
    if re.search(r"[A-Za-z]{6,}", t):
        return "latin_word"
    return ""


def _title_tokens(title: str) -> set:
    from newsflow.history import normalize_story_title
    t = re.sub(r"#\w+", " ", str(title or ""))
    return {w for w in normalize_story_title(t).split() if len(w) > 2}


def is_duplicate_title(title: str, public_titles: list) -> bool:
    a = _title_tokens(title)
    if not a:
        return False
    for other in public_titles:
        b = _title_tokens(other)
        if b and len(a & b) / max(1, min(len(a), len(b))) >= 0.6:
            return True
    return False


def routine_public_gates(youtube, title: str) -> bool:
    """Title and duplicate gates for a routine public upload. A failed lookup never blocks the daily run."""
    problem = public_title_problem(title)
    if problem:
        print(f"[PUBLIC_SKIP] title_problem={problem}; uploading private")
        return False
    try:
        chans = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        uploads = chans[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in youtube.playlistItems().list(
            part="contentDetails", playlistId=uploads, maxResults=50).execute().get("items", [])]
        vids = youtube.videos().list(part="snippet,status", id=",".join(ids)).execute().get("items", []) if ids else []
        public_titles = [v["snippet"]["title"] for v in vids if v.get("status", {}).get("privacyStatus") == "public"]
        if is_duplicate_title(title, public_titles):
            print("[PUBLIC_SKIP] duplicate_of_public_title; uploading private")
            return False
    except Exception as exc:  # noqa: BLE001
        print(f"[PUBLIC_DUP_CHECK_UNAVAILABLE] {type(exc).__name__}; history cooldown still applies")
    return True


def maybe_publish_public(youtube, video_id: str, title: str, verified: bool) -> bool:
    """Flip ONE already-uploaded private video to public only if every gate passes. Never raises."""
    try:
        if not auto_public_enabled() or not verified:
            print(f"[PUBLIC_SKIP] {video_id} verified={verified} auto_public={auto_public_enabled()}")
            return False
        problem = public_title_problem(title)
        if problem:
            print(f"[PUBLIC_SKIP] {video_id} title_problem={problem}")
            return False
        chans = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        uploads = chans[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids = [i["contentDetails"]["videoId"] for i in youtube.playlistItems().list(
            part="contentDetails", playlistId=uploads, maxResults=50).execute().get("items", [])]
        vids = youtube.videos().list(part="snippet,status", id=",".join(ids)).execute().get("items", []) if ids else []
        public_titles = [v["snippet"]["title"] for v in vids
                         if v.get("status", {}).get("privacyStatus") == "public" and v["id"] != video_id]
        if is_duplicate_title(title, public_titles):
            print(f"[PUBLIC_SKIP] {video_id} duplicate_of_public_title")
            return False
        youtube.videos().update(part="status", body={"id": video_id, "status": {
            "privacyStatus": "public", "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True}}).execute()
        print(f"[PUBLIC_PUBLISHED] {video_id} verified_only title_ok no_duplicate")
        return True
    except Exception as exc:
        _why = ""
        try:
            import json as _j
            _why = ",".join(str(e.get("reason")) for e in _j.loads(getattr(exc, "content", b"{}") or b"{}").get("error", {}).get("errors", []))
        except Exception:  # noqa: BLE001
            pass
        print(f"[PUBLIC_FAILED] {video_id} {type(exc).__name__} http={getattr(getattr(exc, 'resp', None), 'status', '?')} reason={_why}: stays private")
        return False


def recent_upload_blocker(youtube, title: str) -> str:
    """Refuse an upload when the channel already carries this title, whatever its privacy status.

    Duplicates were eating daily upload slots: the same topic went up three to six times a day.
    A failed lookup never blocks the upload; it only prints that the check was unavailable.
    """
    try:
        chans = youtube.channels().list(part="contentDetails", mine=True).execute().get("items", [])
        uploads = chans[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        ids, token = [], None
        for _ in range(2):  # 100 most recent uploads catches same-day duplicates
            resp = youtube.playlistItems().list(part="contentDetails", playlistId=uploads,
                                                maxResults=50, pageToken=token).execute()
            ids += [i["contentDetails"]["videoId"] for i in resp.get("items", [])]
            token = resp.get("nextPageToken")
            if not token:
                break
        vids = youtube.videos().list(part="snippet", id=",".join(ids)).execute().get("items", []) if ids else []
        if is_duplicate_title(title, [v["snippet"]["title"] for v in vids]):
            return "duplicate_title"
    except Exception as exc:  # noqa: BLE001
        print(f"[DUP_CHECK_UNAVAILABLE] {type(exc).__name__}; the upload is not blocked by this check")
    return ""


def youtube_upload(
    video_path: Path, title: str, description: str, tags: list[str],
    privacy_override: str | None = None, credentials=None, publish_if_verified: bool = False
):
    if os.getenv("NEWSFLOW_HOLD_UPLOAD", "0").strip() == "1":
        print("[HOLD_UPLOAD] frame-check render: nothing uploaded, the video stays in the QA artifact.")
        return
    if os.getenv("YOUTUBE_UPLOAD_ENABLED", "false").lower() != "true":
        print("[SAFE] رفع يوتيوب معطل. الفيديو محفوظ كـ Artifact.")
        return
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = credentials or create_youtube_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    status = resolve_upload_privacy(privacy_override)
    target_channel_id = verify_target_channel(youtube)
    blocker = recent_upload_blocker(youtube, title)
    if blocker:
        print(f"[UPLOAD_SKIP] {blocker} title={title[:60]} - the channel already has this video; nothing uploaded")
        return
    from newsflow import format_log
    _fmt = format_log.meta_for(video_path, title, description)
    tags = format_log.with_tags(tags, _fmt)
    go_public = False
    scheduled_at = ""
    if publish_if_verified and routine_public():
        go_public = routine_public_gates(youtube, title)
        if go_public:
            publish_at = scheduled_publish_at()
            if os.getenv("NEWSFLOW_PUBLISH_SLOTS", "0").strip() == "1":
                from newsflow import publish_slots
                publish_slots_taken = publish_slots.fetch_taken_publish_times(youtube)
                publish_at = publish_slots.plan_publish_at(datetime.now(timezone.utc), publish_slots_taken, title)
            if publish_at:
                scheduled_at = publish_at  # day-ahead: stays private, YouTube publishes it at this time (QA window)
            else:
                status = "public"  # routine run: every gate passed, upload straight to public (upload scope only)
    body = {
        "snippet": {"title": title[:100], "description": description[:5000], "tags": tags,
                    "categoryId": os.getenv("YOUTUBE_CATEGORY_ID", "25"),
                    "defaultLanguage": "ar", "defaultAudioLanguage": "ar"},
        "status": upload_status_body(status),
    }
    if scheduled_at:
        body["status"]["publishAt"] = scheduled_at
    request = youtube.videos().insert(
        part="snippet,status", body=body,
        media_body=MediaFileUpload(str(video_path), chunksize=-1, resumable=True),
    )
    try:
        response = request.execute()
    except Exception as exc:  # noqa: BLE001 - print a safe diagnostic, then re-raise
        _status = getattr(getattr(exc, "resp", None), "status", "?")
        _reason = ""
        try:
            import json as _json
            _err = _json.loads(getattr(exc, "content", b"{}") or b"{}").get("error", {})
            _reason = ",".join(str(e.get("reason")) for e in _err.get("errors", []))
        except Exception:  # noqa: BLE001
            pass
        print(f"[UPLOAD_ERROR] type={type(exc).__name__} http={_status} reason={_reason}", flush=True)
        raise
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("YouTube لم يُرجع معرّف الفيديو بعد الرفع")
    returned_status = response.get("status", {}).get("privacyStatus")
    returned_channel_id = response.get("snippet", {}).get("channelId")
    if returned_status != status:
        raise RuntimeError("استجابة YouTube لم تؤكد الخصوصية المطلوبة؛ لن نعلن نجاح التحقق.")
    if returned_channel_id != target_channel_id:
        raise RuntimeError("استجابة YouTube لا تطابق القناة التي تم التحقق منها؛ لن نعلن نجاح الرفع.")
    video_url = f"https://youtu.be/{video_id}"
    print(f"[UPLOAD_VERIFIED] {video_url} privacy={status} channel={target_channel_id}")
    UPLOAD_STATE[video_url] = {"status": status, "scheduled": bool(scheduled_at)}
    format_log.record(video_id, video_url, title, _fmt, scheduled_at, is_short="#shorts" in (title + description).lower() or _fmt.get("style") != "BASE")
    if scheduled_at:
        print(f"[SCHEDULED_PUBLISH] {video_id} publish_at={scheduled_at} routine_gates_passed private_until_then")
        return video_url
    if go_public:
        print(f"[PUBLIC_PUBLISHED] {video_id} routine_gates_passed uploaded_public")
        return video_url
    recheck_private_after_upload(youtube, video_id)
    if publish_if_verified:
        maybe_publish_public(youtube, video_id, title, True)
    return video_url

def main():
    parser = argparse.ArgumentParser(description="WealthRadar Arabic financial news pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Collect and write drafts only")
    parser.add_argument("--render-only", action="store_true", help="Render long video and companion Shorts as review artifacts; never upload")
    parser.add_argument("--max-stories", type=int, default=int(os.getenv("NEWSFLOW_MAX_STORIES", "4")))
    parser.add_argument("--private-test", action="store_true", help="Upload exactly one long video with private privacy after manual approvals")
    parser.add_argument("--private-staging", action="store_true", help="Owner-approved PRIVATE production: render the main episode and companion Shorts for review")
    parser.add_argument("--shorts-only", action="store_true", help="Experimental isolated run: render one Short only; never use for standard production")
    parser.add_argument("--audit-episode", action="store_true", help="Build the 'كشف حساب' (Money Audit) review package: brief, charts, description. Never renders or uploads.")
    args = parser.parse_args()
    if args.audit_episode:
        if args.dry_run or args.render_only or args.private_test or args.private_staging or args.shorts_only:
            parser.error("--audit-episode is a standalone review step and cannot be combined with other modes")
        from wealthradar_audit.hook import prepare_episode
        audit = prepare_episode(ROOT / os.getenv("NEWSFLOW_OUTPUT_DIR", "output") / "audit-episode")
        for note in audit["on_screen_required"]:
            print(f"[AUDIT_ON_SCREEN] {note}")
        for warning in audit["warnings"]:
            print(f"[AUDIT_WARNING] {warning}")
        if audit["blockers"]:
            print("[AUDIT_UPLOAD_BLOCKED] " + " | ".join(audit["blockers"]))
        print(f"[AUDIT_READY] package in {audit['out']}; upload_allowed={audit['upload_allowed']}")
        return
    if args.shorts_only and os.getenv("NEWSFLOW_ALLOW_ISOLATED_SHORT_EXPERIMENT", "false").strip().lower() != "true":
        parser.error("--shorts-only is an isolated experiment and requires NEWSFLOW_ALLOW_ISOLATED_SHORT_EXPERIMENT=true; use NewsFlow standard production for the main video and companion Shorts.")
    args.max_stories = clamp_max_stories(args.max_stories)
    if (args.render_only and (args.dry_run or args.private_test or args.private_staging)):
        parser.error("--render-only cannot be combined with dry-run or private upload modes")
    if (args.private_test or args.private_staging) and args.dry_run:
        parser.error("Private production modes cannot be combined with --dry-run")
    if args.private_test and args.private_staging:
        parser.error("Choose either manual private-test or scheduled private-staging, not both")
    if args.shorts_only and not args.private_staging:
        parser.error("--shorts-only is restricted to PRIVATE staging")
    if args.shorts_only and args.private_test:
        parser.error("--shorts-only cannot be combined with --private-test")
    if not args.dry_run and not args.private_test and not args.private_staging and not args.render_only:
        parser.error("الرندر الكامل محظور؛ استخدم --dry-run أو --render-only أو وضع PRIVATE المعتمد.")
    staging_env = os.getenv("NEWSFLOW_PRIVATE_STAGING", "false").lower() == "true"
    if args.private_staging and not staging_env:
        parser.error("--private-staging is allowed only for the scheduled staging workflow")
    if not args.private_staging and staging_env:
        parser.error("NEWSFLOW_PRIVATE_STAGING requires --private-staging")
    upload_enabled = os.getenv("YOUTUBE_UPLOAD_ENABLED", "false").lower() == "true"
    if args.render_only and upload_enabled:
        parser.error("--render-only refuses to run while YouTube uploads are enabled.")
    if args.render_only and not (os.getenv("PEXELS_API_KEY", "").strip() or os.getenv("PIXABAY_API_KEY", "").strip()):
        parser.error("--render-only requires PEXELS_API_KEY or PIXABAY_API_KEY; no static-card fallback is allowed.")
    editorial_approved = os.getenv("NEWSFLOW_EDITORIAL_APPROVED", "false").lower() == "true"
    private_staging = os.getenv("NEWSFLOW_PRIVATE_STAGING", "false").lower() == "true"
    visual_qa_approved = os.getenv("NEWSFLOW_VISUAL_QA_APPROVED", "false").lower() == "true"
    if args.private_staging and not upload_enabled:
        parser.error("Scheduled private staging requires YOUTUBE_UPLOAD_ENABLED=true")
    if args.private_test:
        args.max_stories = 1
        if not upload_enabled:
            parser.error("Private test requires YOUTUBE_UPLOAD_ENABLED=true")
        if not visual_qa_approved:
            parser.error("Private test requires explicit phone visual QA approval.")
    # OAuth validation is deliberately delayed until editorial and fact-check gates pass.
    auth_credentials = None
    out = ROOT / os.getenv("NEWSFLOW_OUTPUT_DIR", "output")
    out.mkdir(parents=True, exist_ok=True)
    from newsflow import evergreen
    if evergreen.evergreen_mode():
        stories, filtered_stories = [], []  # evergreen: no news discovery, no LLM fact check
        print("[MODE] evergreen explainer: news collection skipped")
    else:
        stories, filtered_stories = collect(args.max_stories)
    editorial_report = review_stories(stories)
    # Fetch original publisher pages even when RSS summaries are missing or truncated.
    # Only readable original article text may replace an incomplete RSS summary.
    evidence_records = collect_source_evidence(editorial_report["accepted"])
    evidence_by_story = {
        str(item.get("story_id") or ""): item for item in evidence_records
    }
    source_validated_stories = []
    source_rejected_stories = []
    for story in editorial_report["accepted"]:
        evidence = evidence_by_story.get(str(story.get("id") or ""), {})
        article_text = str(evidence.get("article_text") or "").strip()
        _page = str(evidence.get("final_url") or story.get("link") or "").lower()
        if re.search(r"/(videos?|watch|live)/", _page):  # a video page blurb is not an article body
            evidence = dict(evidence, status="unavailable")
            article_text = ""
        if (evidence.get("status") == "readable" and len(article_text) >= 700) or (
                evidence.get("status") == "partial" and len(article_text) >= 900):  # real fetched article text only
            source_story = dict(story)
            source_story["summary"] = article_text
            source_relevant, source_relevance_reason = relevance(source_story)
            if not source_relevant:
                source_rejected_stories.append({
                    "id": story.get("id"),
                    "title": story.get("title"),
                    "source": story.get("source"),
                    "reasons": [
                        "استُبعد بعد فحص النص الأصلي: " + source_relevance_reason
                    ],
                })
                continue
            story["rss_summary"] = str(story.get("summary") or "")[:500]
            story["summary"] = article_text[:1800]
            story["summary_source"] = "original_publisher_article"
            story["relevance_reason"] = source_relevance_reason
        source_validated_stories.append(story)
    # Prefer stories whose original article was readable: they can carry real detail (stable order otherwise).
    source_validated_stories.sort(key=lambda st: 0 if st.get("summary_source") == "original_publisher_article" else 1)
    if candidate_pool_size():  # keep the readable ones first and cap the rest so later steps stay inside free-tier limits
        source_validated_stories = source_validated_stories[:clamp_max_stories(args.max_stories) + 3]
    _readable_n = sum(1 for st in source_validated_stories if st.get("summary_source") == "original_publisher_article")
    print(f"[READABLE_STORIES] readable_articles={_readable_n} of accepted={len(source_validated_stories)} "
          f"candidates_fetched={len(evidence_records)}"
          + (" feed_limit=no_readable_article_today" if _readable_n == 0 else ""))
    editorial_report["accepted"] = source_validated_stories
    editorial_report["accepted_count"] = len(source_validated_stories)
    editorial_report["rejected"].extend(source_rejected_stories)
    editorial_report["rejected_count"] += len(source_rejected_stories)
    editorial_report["source_evidence"] = evidence_records
    evidence_counts = {
        status: sum(1 for item in evidence_records if item.get("status") == status)
        for status in ("readable", "partial", "thin", "unavailable")
    }
    evidence_dir = out / "source-evidence"
    if evidence_records:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        for index, evidence in enumerate(evidence_records, start=1):
            safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(evidence.get("story_id") or index))
            (evidence_dir / f"{safe_id}.json").write_text(
                json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    editorial_report["source_evidence_summary"] = {
        "total": len(evidence_records),
        **evidence_counts,
        "meaning": "إتاحة النص الأصلي لا تعني اكتمال التحقق من الوقائع.",
    }
    print(
        "[SOURCE_EVIDENCE] "
        f"total={len(evidence_records)} readable={evidence_counts['readable']} "
        f"partial={evidence_counts['partial']} thin={evidence_counts['thin']} "
        f"unavailable={evidence_counts['unavailable']}"
    )

    # Every accepted claim needs one credible cited domain independent of the original publisher; a second independent source is optional.
    fact_check_enabled = os.getenv("NEWSFLOW_FACT_CHECK_ENABLED", "true").strip().lower() == "true"
    if fact_check_enabled:
        fact_check_report = fact_check_stories(editorial_report["accepted"], evidence_records)
    else:
        fact_check_report = {
            "status": "not_performed",
            "verified_count": 0,
            "rejected_count": len(editorial_report["accepted"]),
            "results": [],
            "reason": "NEWSFLOW_FACT_CHECK_ENABLED=false",
        }
    # Apply verification per story: keep supported items and skip only the
    # individual stories that could not be supported. A failed item must not
    # block the rest of the bulletin.
    check_results = {
        str(item.get("story_id") or ""): item
        for item in fact_check_report.get("results", [])
    }
    eligible_stories = []
    skipped_stories = []
    relaxed_private = bool(args.private_staging) and os.getenv("NEWSFLOW_PRIVATE_RELAXED_FACTCHECK", "false").strip().lower() == "true"
    for story in editorial_report["accepted"]:
        result = check_results.get(str(story.get("id") or ""), {})
        if result.get("verified") is True and result.get("status") == "verified":
            approved_story = dict(story)
            approved_story["fact_check_status"] = "supported"
            approved_story["fact_check_sources"] = result.get("sources", [])
            eligible_stories.append(approved_story)
        elif _single_source_ok(result) and os.getenv("NEWSFLOW_ALLOW_SINGLE_SOURCE_ATTRIBUTION", "false").strip().lower() == "true":
            approved_story = dict(story)
            approved_story["fact_check_status"] = "supported_single_source"
            approved_story["fact_check_sources"] = result.get("sources", [])
            approved_story["attribution_source"] = result.get("single_source")
            eligible_stories.append(approved_story)
            print(f"[FACT_SINGLE_SOURCE_PASS] story={story.get('id')} source={(result.get('single_source') or {}).get('domain')}")
        elif os.getenv("NEWSFLOW_ALLOW_SINGLE_SOURCE_ATTRIBUTION", "false").strip().lower() == "true" and (live := live_price_check(story)):
            approved_story = dict(story)
            approved_story["fact_check_status"] = "supported_live_data"
            approved_story["fact_check_sources"] = result.get("sources", [])
            approved_story["attribution_source"] = {"name": live["name"], "url": live["url"]}
            eligible_stories.append(approved_story)
            print(f"[FACT_LIVE_PRICE_PASS] story={story.get('id')} kind={live['kind']} live={live['live']}")
        elif relaxed_private and _private_review_passable(result):
            approved_story = dict(story)
            approved_story["fact_check_status"] = "unverified_private_review"
            approved_story["fact_check_sources"] = result.get("sources", [])
            eligible_stories.append(approved_story)
            print(f"[FACT_RELAXED_PRIVATE] story={story.get('id')} rendered UNVERIFIED for PRIVATE review only")
        else:
            skipped_stories.append({
                "id": story.get("id"),
                "title": story.get("title"),
                "source": story.get("source"),
                "reasons": result.get("blockers") or ["لم يكتمل التحقق من هذا الخبر؛ تم تجاوزه دون تعطيل بقية الأخبار."],
                "fact_check_status": result.get("status") or "not_performed",
            })
    editorial_report["rejected"].extend(skipped_stories)
    editorial_report["rejected_count"] += len(skipped_stories)
    # Fact-check a few candidates beyond the requested output count, then retain
    # only the first supported stories. This lets a bad lead be skipped safely.
    deferred_stories = eligible_stories[args.max_stories:]
    eligible_stories = eligible_stories[:args.max_stories]
    editorial_report["deferred_verified_stories"] = [
        {"id": item.get("id"), "title": item.get("title")}
        for item in deferred_stories
    ]
    editorial_report["deferred_verified_count"] = len(deferred_stories)
    if evergreen.evergreen_mode():
        eligible_stories = evergreen.evergreen_stories(os.getenv("NEWSFLOW_FORMAT_STYLE", "A").strip().upper() or "A")
        editorial_report["warnings"], editorial_report["warning_count"] = [], 0
        editorial_report["evergreen"] = True
    _rescued = price_rescue_stories(eligible_stories, args.max_stories)
    if _rescued is not eligible_stories:
        eligible_stories = _rescued
        editorial_report["warnings"], editorial_report["warning_count"] = [], 0  # replaced by CBE price stories only
        editorial_report["price_rescue"] = "cbe_no_llm"
    editorial_report["accepted"] = eligible_stories
    editorial_report["accepted_count"] = len(eligible_stories)
    editorial_report["status"] = "ready_for_production" if eligible_stories else "blocked"
    editorial_report["human_approval_required"] = False
    editorial_report["fact_check_report"] = fact_check_report
    editorial_report["fact_checking"] = "verified" if eligible_stories else (
        str(fact_check_report.get("status") or "not_performed")
    )
    fact_check_dir = out / "fact-check"
    fact_check_dir.mkdir(parents=True, exist_ok=True)
    (fact_check_dir / "report.json").write_text(
        json.dumps(fact_check_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for result in fact_check_report.get("results", []):
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", str(result.get("story_id") or "unknown"))
        (fact_check_dir / f"{safe_id}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        "[FACT_CHECK] "
        f"status={editorial_report['fact_checking']} "
        f"verified={fact_check_report.get('verified_count', 0)} "
        f"rejected={fact_check_report.get('rejected_count', len(editorial_report['accepted']))} "
        f"method={fact_check_report.get('method', 'none')}"
    )
    _rs = fact_check_report.get("results", [])
    print(f"[FACT_SINGLE_SOURCE_WOULD_PASS] count={sum(1 for r in _rs if r.get('verified') is not True and _single_source_ok(r))} of={len(_rs)} (strict-verified={sum(1 for r in _rs if r.get('verified') is True)})")
    for _res in fact_check_report.get("results", []):
        print(f"[FACT_CLAIMS] story={_res.get('story_id')} claims={[(c.get('verdict'), [(u.split('/')[2] if u.count('/') >= 2 else u) for u in c.get('evidence_urls', [])]) for c in (_res.get('claims') or []) if isinstance(c, dict)]} single={_res.get('single_source')}")
        print(f"[FACT_BLOCKERS] story={_res.get('story_id')} verified={_res.get('verified')} blockers={' | '.join(str(b)[:220] for b in (_res.get('blockers') or [])[:3])}")
    # Fish Audio uses the channel owner's configured voice reference; no presenter footage
    # is required for a narrated news video. Licensed B-roll is confirmed after rendering.
    voice_source = (
        "owner_voice_clone"
        if os.getenv("NEWSFLOW_TTS_PROVIDER", "edge").strip().lower() == "fish"
        and os.getenv("FISH_AUDIO_REFERENCE_ID", "").strip()
        else "neural_tts"
    )
    editorial_report.update({
        "voice_source": voice_source,
        "presenter_source": "none",
        "broll_source": "none",
        "publication_review": "private_owner_review_pending" if args.private_staging else "not_approved",
    })
    editorial_report["rejected"].extend(filtered_stories)
    editorial_report["rejected_count"] += len(filtered_stories)
    (out / "editorial_review.json").write_text(
        json.dumps(editorial_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    stories = editorial_report["accepted"]
    (out / "stories.json").write_text(json.dumps(stories, ensure_ascii=False, indent=2), encoding="utf-8")
    if os.getenv("NEWSFLOW_RECORD_DRAFT_HISTORY", "false").lower() == "true" and stories:
        count = record_story_history(story_history_path(), stories)
        print(f"[DRAFT_HISTORY_RECORDED] stories={count} cooldown_days=30")
    print(f"[EDITORIAL_REVIEW] status={editorial_report['status']} accepted={editorial_report['accepted_count']} rejected={editorial_report['rejected_count']} warnings={editorial_report['warning_count']} fact_checking={editorial_report['fact_checking']}")
    upload_blockers = upload_review_blockers(
        editorial_report,
        editorial_approved or args.render_only,
        private_staging=args.private_staging,
        require_broll=False,
    )
    # A dry run is collection and validation only: never write scripts or render media.
    if args.dry_run:
        print("[DRY_RUN] Collection, source evidence, and review reports saved; no scripts, audio, or video generated.")
        if upload_blockers:
            print("[DRY_RUN_BLOCKED] " + " | ".join(upload_blockers))
        else:
            print("[DRY_RUN_VALIDATED] Editorial review and independent fact-check passed.")
        return
    # Only individually supported stories enter scripts/media. Unverified stories
    # are skipped above; they do not block other supported stories in the bulletin.
    if args.private_test and upload_blockers:
        print("[SAFE] PRIVATE test blocked before OAuth/audio/render: " + " | ".join(upload_blockers))
        return
    if args.private_staging and upload_blockers:
        raise RuntimeError(
            "PRIVATE review staging blocked before OAuth/audio/render: " + " | ".join(upload_blockers)
        )
    if args.render_only and upload_blockers:
        raise RuntimeError(
            "RENDER ONLY blocked before audio/video because editorial verification is incomplete: "
            + " | ".join(upload_blockers)
        )
    # Every non-dry-run production path must stop before scripts/audio/video on blockers.
    if upload_blockers:
        raise RuntimeError(
            "PRODUCTION blocked before script/audio/video because review requirements are incomplete: "
            + " | ".join(upload_blockers)
        )
    if not args.dry_run and not args.render_only and (
        args.private_test or args.private_staging or upload_enabled
    ):
        try:
            auth_credentials = validate_youtube_auth()
        except RuntimeError as exc:
            parser.error(str(exc))
    if upload_enabled and not visual_qa_approved and not args.private_staging:
        print("[SAFE] PRIVATE upload blocked: phone visual QA has not been explicitly approved.")
        upload_enabled = False
    if upload_enabled and upload_blockers:
        print("[SAFE] PRIVATE upload blocked: " + " | ".join(upload_blockers)
              + ". Generated video will remain an Artifact.")
        upload_enabled = False
    if not stories:
        message = "لا توجد أخبار اجتازت المراجعة التحريرية؛ لم يتم إنتاج فيديو."
        print("[BLOCKED] " + message)
        if args.render_only:
            raise RuntimeError(message)
        return
    # Original publisher URL (final_url) replaces Google News / aggregator links in descriptions.
    for story in stories:
        evidence = evidence_by_story.get(str(story.get("id") or ""), {})
        final_url = str(evidence.get("final_url") or "").strip()
        if final_url.startswith("https://"):
            story["source_url"] = final_url
    # Arabic script with real numbers, a viewer-impact line and per-story hashtags (free Groq model).
    script_plan = None if stories and all(has_price_plan(s) for s in stories) else generate_plan(stories)  # CBE price stories carry their plan: zero LLM calls
    stories, script_plan = price_plan_fallback(stories, script_plan)
    if script_plan:
        for story in stories:
            planned = script_plan["stories"].get(str(story.get("id")))
            if planned:
                story["plan"] = planned
        if script_plan.get("episode_title_ar") and all(isinstance(s.get("plan"), dict) for s in stories):
            stories[0]["episode_title_ar"] = script_plan["episode_title_ar"]
        # Never fall back to an English headline inside an Arabic bulletin: unplanned stories are skipped.
        stories = [item for item in stories if isinstance(item.get("plan"), dict)]
        # QA: headline-only items never become numbered stories or Shorts; a bulletin needs real article text.
        _thin = [item for item in stories if item["plan"].get("thin")]
        stories = [item for item in stories if not item["plan"].get("thin")]
        print(f"[BULLETIN_STORIES] planned={len(stories)} headline_only_dropped={len(_thin)}")
        if not stories:
            message = "لا توجد أخبار بنص مقروء كافٍ اليوم؛ لم يتم إنتاج فيديو (عناوين فقط)."
            print("[BLOCKED] " + message)
            if args.render_only:
                raise RuntimeError(message)
            return
    for story in stories:
        folder = out / story["id"]
        folder.mkdir(exist_ok=True)
        (folder / "script.txt").write_text(make_script([story]), encoding="utf-8")
        (folder / "source_text.txt").write_text(str(story.get("summary") or ""), encoding="utf-8")
        (folder / "metadata.json").write_text(json.dumps(story, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[DRAFT] {story['title']} — {story['link']}")

    all_stories = stories
    if os.getenv("NEWSFLOW_LONG_VERIFIED_ONLY", "false").strip().lower() == "true":
        stories = [s for s in all_stories if s.get("fact_check_status") != "unverified_private_review"]
        print(f"[LONG_VERIFIED_ONLY] long_stories={len(stories)} of={len(all_stories)} excluded={[s.get('id') for s in all_stories if s not in stories]}")
        if not stories:
            raise RuntimeError("لا توجد أخبار موثقة للفيديو الطويل.")
    bulletin_script = make_script(stories)
    bulletin = out / "bulletin"
    bulletin.mkdir(exist_ok=True)
    (bulletin / "script.txt").write_text(bulletin_script, encoding="utf-8")
    (bulletin / "stories.json").write_text(
        json.dumps(stories, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.dry_run:
        return

    if args.shorts_only:
        # Reuse the already-proven Fish Audio + NewsFlow vertical renderer.
        # This path deliberately creates exactly one story-specific Short and no long video.
        shorts_dir = bulletin / "shorts"
        shorts_dir.mkdir(exist_ok=True)
        story = stories[0]
        if short_requires_plan() and not short_has_plan(story):
            print(f"[SHORT_BLOCKED] no validated plan for story id={story.get('id')}; template script is never used")
            raise RuntimeError("لا توجد خطة مدققة لهذا الخبر؛ لم يُنتج الـ Short (القالب القديم ممنوع).")
        if short_requires_effect() and not short_has_effect(story):
            print(f"[SHORT_BLOCKED] no Egypt/Gulf effect named in the source text for story id={story.get('id')}")
            raise RuntimeError("لا يذكر نص المصدر أثراً على مصر أو الخليج؛ لم يُنتج الـ Short.")
        short_script = make_short_script(story)
        short_audio = shorts_dir / "short-1.mp3"
        short_video = shorts_dir / "short-1.mp4"
        asyncio.run(make_audio(short_script, short_audio))
        apply_short_audio_bed(short_audio)
        short_title, short_description, short_tags = build_short_youtube_metadata(story, short_script)
        make_video(short_title, short_audio, short_video, short=True, stories=[story])
        validate_video(short_video, short_audio, expected_short=True)
        short_description = add_affiliate_block(append_broll_attribution(short_description, short_video, short=True), short=True)
        editorial_report["broll_source"] = "pexels"
        if args.private_staging:
            short_description = add_private_review_notice(short_description, short=True)
        validate_youtube_metadata(short_title, short_description, short=True)
        (out / "editorial_review.json").write_text(
            json.dumps(editorial_report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        final_blockers = upload_review_blockers(
            editorial_report, editorial_approved,
            private_staging=args.private_staging, require_broll=True,
        )
        if upload_enabled and final_blockers:
            raise RuntimeError("تم منع الرفع الخاص بعد فحص الوسائط النهائي: " + " | ".join(final_blockers))
        ffprobe = shutil.which("ffprobe")
        if not ffprobe:
            raise RuntimeError("FFprobe غير متاح للتحقق من مدة Short")
        short_probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(short_audio)],
            check=True, capture_output=True, text=True,
        )
        short_duration = float(short_probe.stdout.strip())
        if not 35 <= short_duration <= 45:
            raise RuntimeError(
                f"مدة Short يجب أن تكون بين 35 و45 ثانية؛ المدة الحالية {short_duration:.1f} ثانية."
            )
        print(f"[SHORT_READY] {short_video} duration={short_duration:.1f}s story={story['id']}")
        if upload_enabled:
            youtube_upload(
                short_video, short_title, short_description, short_tags,
                privacy_override="private", credentials=auth_credentials
            )
        else:
            print("[SAFE] Short rendered but not uploaded; upload approval is disabled.")
        return

    audio = bulletin / "voice.mp3"
    asyncio.run(make_audio(bulletin_script, audio))
    ffprobe = shutil.which("ffprobe")
    main_portrait = os.getenv("NEWSFLOW_MAIN_VIDEO_PORTRAIT", "false").lower() == "true"
    duration = None
    if ffprobe:
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(audio)],
            check=True, capture_output=True, text=True
        )
        duration = validate_audio_duration(probe.stdout.strip(), private_test=args.private_test or args.private_staging)
        print(f"[AUDIO_DURATION] {duration:.1f} seconds (duration follows editorial content)")

    single_long_upload = os.getenv("NEWSFLOW_UPLOAD_SINGLE_LONG", "false").lower() == "true"
    video_title, description, tags = build_youtube_metadata(stories, bulletin_script)
    print(f"[YOUTUBE_METADATA] title={video_title} | words={len(video_title.split())} | tags={len(tags)}")

    long_video = bulletin / "long.mp4"
    make_video(video_title, audio, long_video, short=False, portrait=main_portrait, stories=stories)
    validate_video(long_video, audio, expected_portrait=main_portrait)
    long_story_count = len(stories)
    stories = all_stories  # Shorts below use every planned story; only the long video is verified-only
    description = add_affiliate_block(append_broll_attribution(description, long_video))
    editorial_report["broll_source"] = "pexels"
    if args.private_staging:
        description = add_private_review_notice(description)
        editorial_report["publication_review"] = "private_owner_review_pending"
    validate_youtube_metadata(video_title, description, short=False)
    if args.render_only:  # copy-paste kit for a manual private upload in Studio
        (bulletin / "upload_kit.txt").write_text(
            "TITLE:\n" + video_title + "\n\nDESCRIPTION:\n" + description + "\n\nTAGS:\n" + ", ".join(tags)
            + "\n\nSTUDIO: Visibility = Private. Altered content = Yes (synthetic voice).\n", encoding="utf-8")
    (out / "editorial_review.json").write_text(
        json.dumps(editorial_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if args.render_only:
        print("[RENDER_ONLY_READY] long video complete; YouTube upload is disabled.")
    if args.private_test:
        final_blockers = upload_review_blockers(
            editorial_report, editorial_approved, private_staging=False, require_broll=True,
        )
        if final_blockers:
            raise RuntimeError("تم منع الرفع بعد فحص الوسائط النهائي: " + " | ".join(final_blockers))
        if upload_enabled:
            youtube_upload(
                long_video, video_title, description, tags,
                privacy_override="private", credentials=auth_credentials
            )
        else:
            print("[SAFE] PRIVATE upload skipped; generated video remains an Artifact.")
        return

    # Render and validate every companion Short before uploading anything. This avoids
    # a partial private set if one of the Short renders or source manifests fails.
    staged_shorts = []
    short_verified = {}
    short_story_ids = {}
    if not single_long_upload:
        shorts_dir = bulletin / "shorts"
        shorts_dir.mkdir(exist_ok=True)
        _short_pool = [s_ for s_ in stories if not (isinstance(s_.get("plan"), dict) and s_["plan"].get("thin"))]
        if short_requires_plan():
            _no_plan = [str(s_.get("id")) for s_ in _short_pool if not short_has_plan(s_)]
            _short_pool = [s_ for s_ in _short_pool if short_has_plan(s_)]
            if _no_plan or not _short_pool:
                print(f"[SHORT_BLOCKED] no validated plan for story ids={_no_plan}; Shorts left={len(_short_pool)}; template script is never used")
        if short_requires_effect():
            _no_effect = [str(s_.get("id")) for s_ in _short_pool if not short_has_effect(s_)]
            _short_pool = [s_ for s_ in _short_pool if short_has_effect(s_)]
            if _no_effect:
                print(f"[SHORT_BLOCKED] no Egypt/Gulf effect named in the source text for story ids={_no_effect}; Shorts left={len(_short_pool)}")
        for index, story in enumerate(_short_pool[:int(os.getenv("NEWSFLOW_SHORTS_PER_EPISODE", "2"))], start=1):
            short_script = make_short_script(story, teaser=True)  # companion Short = teaser for the long episode
            short_audio = shorts_dir / f"short-{index}.mp3"
            short_video = shorts_dir / f"short-{index}.mp4"
            asyncio.run(make_audio(short_script, short_audio))
            apply_short_audio_bed(short_audio)
            short_title, short_description, short_tags = build_short_youtube_metadata(story, short_script)
            make_video(short_title, short_audio, short_video, short=True, stories=[story])
            validate_video(short_video, short_audio, expected_short=True)
            short_description = add_affiliate_block(append_broll_attribution(short_description, short_video, short=True), short=True)
            if args.private_staging:
                short_description = add_private_review_notice(short_description, short=True)
            validate_youtube_metadata(short_title, short_description, short=True)
            short_probe = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", str(short_audio)],
                check=True, capture_output=True, text=True,
            )
            short_duration = float(short_probe.stdout.strip())
            short_min, short_max = (15, 60) if args.private_staging else (35, 45)
            if not short_min <= short_duration <= short_max:
                if args.private_staging:
                    print(f"[SHORT_SKIPPED_DURATION] story={story['id']} duration={short_duration:.1f}s")
                    continue
                raise RuntimeError(
                    f"مدة Short يجب أن تكون بين 35 و45 ثانية؛ المدة الحالية {short_duration:.1f} ثانية."
                )
            staged_shorts.append((short_video, short_title, short_description, short_tags))
            short_verified[str(short_video)] = story.get("fact_check_status") in PUBLIC_OK_STATUSES
            short_story_ids[str(short_video)] = str(story.get("id"))
            print(f"[SHORT_READY] {short_video} duration={short_duration:.1f}s story={story['id']}")

    final_blockers = upload_review_blockers(
        editorial_report, editorial_approved,
        private_staging=args.private_staging, require_broll=True,
    )
    if upload_enabled and final_blockers:
        raise RuntimeError("تم منع الرفع بعد فحص الوسائط النهائي: " + " | ".join(final_blockers))

    if args.private_staging:
        print("[PRIVATE_STAGING] All media passed; uploads remain PRIVATE for owner review only.")
    _min_long = int(os.getenv("NEWSFLOW_MIN_LONG_STORIES", "0") or 0)
    _shorts_only = evergreen_shorts_only()
    _skip_long = upload_enabled and (long_story_count < _min_long or _shorts_only)
    if _skip_long:
        print(f"[LONG_SKIPPED] shorts_only={_shorts_only} verified_stories={long_story_count} min={_min_long}; uploading Shorts only")
        for short_video, short_title, short_description, short_tags in staged_shorts:
            validate_youtube_metadata(short_title, short_description, short=True)
            youtube_upload(
                short_video, short_title, short_description, short_tags,
                privacy_override="private", credentials=auth_credentials,
                publish_if_verified=routine_public(),
            )
    elif upload_enabled:
        long_video_url = youtube_upload(
            long_video, video_title, description, tags,
            privacy_override="private", credentials=auth_credentials,
            publish_if_verified=routine_public() or (os.getenv("NEWSFLOW_LONG_VERIFIED_ONLY", "false").strip().lower() == "true"),
        )
        related_links = []
        for short_video, short_title, short_description, short_tags in staged_shorts:
            _long_ids = {str(s_.get("id")) for s_ in stories}
            if long_link_ok(long_video_url, _long_ids, short_story_ids.get(str(short_video))):
                linked_description = append_long_video_link(short_description, long_video_url)
            else:
                linked_description = short_description  # long is private/scheduled or not this story: no "full video" line
                print(f"[LONG_LINK_OMITTED] short={short_video} long is not public now or not the same story")
            validate_youtube_metadata(short_title, linked_description, short=True)
            short_url = youtube_upload(
                short_video, short_title, linked_description, short_tags,
                privacy_override="private", credentials=auth_credentials,
                publish_if_verified=routine_public() or bool(short_verified.get(str(short_video))),
            )
            related_links.append({"short": short_url, "long": long_video_url})
        # The YouTube Data API cannot set a Short's "Related video"; record the pairs so that single
        # Studio step can be done (or checked) per Short. The description link is set automatically.
        links_path = bulletin / "related_video_links.json"
        links_path.write_text(json.dumps({"pairs": related_links, "api_supported": False},
                                         ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[RELATED_VIDEO_PAIRS] {len(related_links)} Short(s) -> {long_video_url}; set 'Related video' in Studio")
        run_hold_audit(auth_credentials)  # list non-public uploads; force-hold anything on the held list
    else:
        print("[SAFE] Rendered videos remain workflow Artifacts; YouTube upload is disabled.")


if __name__ == "__main__":
    main()
