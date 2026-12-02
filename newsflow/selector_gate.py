"""Selector hard filter (R&D, default off: NEWSFLOW_SELECTOR_GATE=1).

Three rules that must hold before a finance story becomes a Short:
1. One Short per asset per batch (dollar, euro, gold, certificates, ...).
2. A story is allowed only when its own text ties it to Egypt or the Gulf AND names an effect
   (prices, rates, imports, wages, savings). Pure global news with no such text is rejected.
3. Aggregators and news feeds (Google News, Mubasher Banks, egyptbanks, Investing, ...) never count as the source.
Pure functions, no network.
"""
import os
import re
from urllib.parse import urlparse

ASSET_PATTERNS = {
    "dollar": r"الدولار|دولار|dollar|usd",
    "euro": r"اليورو|يورو|euro|eur\b",
    "gold": r"الذهب|ذهب|عيار|gold|bullion",
    "silver": r"الفضة|فضة|silver",
    "certificates": r"شهادات|شهادة ادخار|شهادة استثمار",
    "tbills": r"أذون|اذون|سندات الخزانة|treasury",
    "rates": r"سعر الفائدة|أسعار الفائدة|الفائدة",
    "oil": r"النفط|البترول|برنت|oil|brent",
}
EGYPT_GULF_TERMS = (
    "مصر", "جنيه", "المصري", "المصرية", "الجنيه", "القاهرة", "الخليج", "الخليجي", "السعودية", "السعودي", "الإمارات",
    "الاماراتي", "الإماراتي", "الكويت", "قطر", "عمان", "البحرين", "الريال", "الدرهم",
)
EFFECT_TERMS = (
    "أسعار", "سعر", "فائدة", "الفائدة", "واردات", "الواردات", "استيراد", "أجور", "الأجور", "رواتب", "مدخرات",
    "المدخرات", "ادخار", "تضخم", "التضخم", "الجنيه", "الدولار",
)
DENIED_SOURCE_NAMES = (
    "google news", "جوجل نيوز", "جوجل", "news.google", "مباشر", "mubasher", "egyptbanks", "investing", "إنفستنج",
    "rss", "feed",
)
DENIED_SOURCE_HOSTS = ("news.google.com", "egyptbanks.info", "mubasher.info", "investing.com", "exchangerate-api.com")


def gate_on() -> bool:
    return os.getenv("NEWSFLOW_SELECTOR_GATE", "0").strip() == "1"


def _text(story: dict) -> str:
    return f"{story.get('title', '')} {story.get('summary', '')}".casefold()


def asset_key(story: dict) -> str:
    """Asset named in the headline first, then in the summary; '' when the story is not about one asset."""
    title = str(story.get("title", "")).casefold()
    for key, pattern in ASSET_PATTERNS.items():
        if re.search(pattern, title):
            return key
    return ""


def is_denied_source(name_or_url: str) -> bool:
    value = str(name_or_url or "").strip().casefold()
    if not value:
        return False
    host = urlparse(value).netloc if "://" in value else ""
    if any(host == h or host.endswith("." + h) for h in DENIED_SOURCE_HOSTS):
        return True
    return any(term in value for term in DENIED_SOURCE_NAMES)


EGYPT_GULF_TERMS_EN = ("egypt", "egyptian", "cairo", "gulf", "saudi", "uae", "emirates", "emirati", "dubai", "abu dhabi", "riyadh",
                       "kuwait", "kuwaiti", "qatar", "qatari", "bahrain", "oman")
EFFECT_TERMS_EN = ("price", "prices", "rate", "rates", "import", "imports", "wages", "salaries", "savings", "inflation", "fuel",
                   "pound", "currency", "dollar", "interest")
_AR = "\u0621-\u064A"


def _has_word(text: str, terms) -> bool:
    """Whole-word match (Arabic terms may carry one clitic prefix), so 'عمان' does not hit inside another word."""
    for term in terms:
        if re.search(r"[A-Za-z]", term):
            if re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", text):
                return True
        elif re.search(rf"(?<![{_AR}])[وفبلك]?{re.escape(term)}(?![{_AR}])", text):
            return True
    return False


def source_text(story: dict) -> str:
    """The source's own words only (never the generated plan, which could confirm itself)."""
    return f"{story.get('title', '')} {story.get('summary', '')} {story.get('rss_summary', '')}".casefold()


def named_effect(story: dict) -> bool:
    """True only when the source text names Egypt or the Gulf AND an effect word (Arabic or English). Nothing is inferred."""
    text = source_text(story)
    return (_has_word(text, EGYPT_GULF_TERMS) or _has_word(text, EGYPT_GULF_TERMS_EN)) and \
           (_has_word(text, EFFECT_TERMS) or _has_word(text, EFFECT_TERMS_EN))


def has_egypt_gulf_effect(story: dict) -> bool:
    """True only when the story's own text names Egypt/Gulf and an effect word. Nothing is inferred."""
    return named_effect(story)


def mentions_egypt_gulf(story: dict) -> bool:
    text = _text(story)
    return any(t in text for t in EGYPT_GULF_TERMS)


def check(story: dict, taken_assets: set):
    """Return (allowed, reason). Caller records the asset after a True result."""
    key = asset_key(story)
    if key and key in taken_assets:
        return False, f"أصل مكرر في الدفعة: {key}"
    if not has_egypt_gulf_effect(story):
        return False, "خبر بلا أثر مذكور في نصه على مصر أو الخليج"
    if is_denied_source(story.get("source")):
        return False, "المصدر المعلن وكالة تجميع أو خلاصة أخبار"
    return True, ""
