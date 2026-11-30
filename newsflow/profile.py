"""Channel profile: every channel-specific string lives here.

NEWSFLOW_CHANNEL selects the profile. The default, "wealthradar", keeps the
original WealthRadar behaviour byte for byte; "bytewatch" is the tech/AI channel.
"""
from __future__ import annotations

import os

NAME = (os.getenv("NEWSFLOW_CHANNEL", "wealthradar") or "wealthradar").strip().lower()

_WEALTHRADAR = {
    "name": "wealthradar",
    "brand": "WealthRadar",
    "spoken": "ويلث رادار",
    "hashtag": "#WealthRadar",
    "expected_title": "WealthRadar",
    "user_agent": "WealthRadar-NewsFlow/1.0",
    "sources_file": "sources.yml",
    "relevance": "finance",
    "renderer_version": "wealthradar-mobile-safe-v3",
    "tagline": "أهم الأخبار المالية والاقتصادية",
    "footer": "المال والاقتصاد ببساطة",
    "empty_hook": "ما أبرز ما يحرك الأسواق اليوم؟ إليك الصورة ببساطة.",
    "intro_many": "أهلاً بكم في {spoken}. {count} أخبار اقتصادية تهمك اليوم{lead_number}.",
    "intro_one": "أهلاً بكم في {spoken}. خبر اقتصادي يهمك اليوم: {headline}.",
    "intro_plain": "أهلاً بكم. إليكم أهم الأخبار الاقتصادية والمالية، ببساطة ووضوح.",
    "outro": (
        "كانت هذه أبرز أخبار المال والاقتصاد لهذا اليوم. "
        "روابط المصادر في وصف الفيديو، وقد تتغير الأرقام مع صدور بيانات جديدة. "
        "تذكّروا أن الأخبار والمعلومات الواردة من المصادر قد تتغير، "
        "وأن هذا الموجز لا يمثل نصيحة استثمارية. "
        "تابعوا التحديثات القادمة، وشاركونا آراءكم وتعليقاتكم."
    ),
    "teaser_hook": "ماذا يعني هذا لك بالتحديد؟ التفاصيل الكاملة في الفيديو الكامل على قناة ويلث رادار.",
    "disclaimer": "هذا المحتوى للتوعية وليس نصيحة استثمارية.",
    "short_cta": "تابع ويلث رادار لأخبار الاقتصاد كل يوم، وهذا المحتوى للتوعية وليس نصيحة استثمارية.",
    "default_short_title": "خبر اقتصادي يهمك اليوم",
    "default_long_title": "أهم أخبار المال والأسواق اليوم",
    "long_title_multi": "{lead} | وأهم أخبار المال اليوم",
    "long_title_one": "{lead} | التفاصيل التي تهمك",
    "short_desc_disclaimer": "محتوى إخباري وتثقيفي، وليس نصيحة استثمارية. تحقق من المصدر الأصلي قبل أي قرار مالي.",
    "long_desc_intro": "أهم أخبار المال والاقتصاد والأسواق بالأرقام، مع شرح لما تعنيه لك وروابط المصادر الأصلية.",
    "long_desc_disclaimer": (
        "هذا المحتوى إخباري وتثقيفي، ولا يُعد توصية أو نصيحة استثمارية. "
        "تحقق من المصدر الأصلي قبل اتخاذ أي قرار مالي."
    ),
    "default_topics": ("الاقتصاد", "الأسواق", "أخبار_المال"),
    "base_tags_short": ["WealthRadar", "Shorts", "أخبار اقتصادية"],
    "base_tags_long": ["WealthRadar", "أخبار اقتصادية", "أخبار المال", "الاقتصاد", "الأسواق"],
    "card_intro_heading_body": "أهم تطورات المال والأسواق، من غير تهويل وبالمصادر",
    "accent_alternate": True,
    "headline_arabic_ratio": 0.8,
    "bg": (7, 16, 31),
}

_BYTEWATCH = {
    **_WEALTHRADAR,
    "name": "bytewatch",
    "brand": "ByteWatch",
    "spoken": "بايت ووتش",
    "hashtag": "#ByteWatch",
    "expected_title": "ByteWatch",
    "user_agent": "ByteWatch-NewsFlow/1.0",
    "sources_file": "sources_bytewatch.yml",
    "relevance": "tech",
    "renderer_version": "bytewatch-mobile-safe-v1",
    "tagline": "أخبار التقنية والذكاء الاصطناعي",
    "footer": "التقنية والذكاء الاصطناعي ببساطة",
    "empty_hook": "ما أبرز ما حدث في عالم التقنية والذكاء الاصطناعي اليوم؟",
    "intro_many": "أهلاً بكم في {spoken}. {count} أخبار تقنية تهمك اليوم{lead_number}.",
    "intro_one": "أهلاً بكم في {spoken}. خبر تقني يهمك اليوم: {headline}.",
    "intro_plain": "أهلاً بكم. إليكم أهم أخبار التقنية والذكاء الاصطناعي، ببساطة ووضوح.",
    "outro": (
        "كانت هذه أبرز أخبار التقنية والذكاء الاصطناعي لهذا اليوم. "
        "روابط المصادر في وصف الفيديو، وقد تتغير التفاصيل مع صدور إعلانات جديدة. "
        "هذا الموجز تعليمي وإخباري. "
        "تابعوا التحديثات القادمة، وشاركونا آراءكم وتعليقاتكم."
    ),
    "teaser_hook": "ماذا يعني هذا لك عملياً؟ التفاصيل الكاملة في الفيديو الكامل على قناة بايت ووتش.",
    "disclaimer": "هذا المحتوى تعليمي وإخباري.",
    "short_cta": "تابع بايت ووتش لأخبار التقنية والذكاء الاصطناعي كل يوم. هذا المحتوى تعليمي وإخباري.",
    "default_short_title": "خبر تقني يهمك اليوم",
    "default_long_title": "أهم أخبار التقنية والذكاء الاصطناعي اليوم",
    "long_title_multi": "{lead} | وأهم أخبار التقنية اليوم",
    "long_title_one": "{lead} | التفاصيل التي تهمك",
    "short_desc_disclaimer": "محتوى إخباري وتعليمي. تحقق من المصدر الأصلي قبل أي قرار شراء أو استخدام.",
    "long_desc_intro": "أهم أخبار التقنية والذكاء الاصطناعي بالأرقام، مع شرح لما تعنيه لك وروابط المصادر الأصلية.",
    "long_desc_disclaimer": "هذا المحتوى إخباري وتعليمي. تحقق من المصدر الأصلي قبل اتخاذ أي قرار شراء أو استخدام.",
    "default_topics": ("تقنية", "الذكاء_الاصطناعي", "أخبار_التقنية"),
    "base_tags_short": ["ByteWatch", "Shorts", "أخبار التقنية"],
    "base_tags_long": ["ByteWatch", "أخبار التقنية", "الذكاء الاصطناعي", "تقنية", "AI"],
    "card_intro_heading_body": "أهم أخبار التقنية والذكاء الاصطناعي، من غير تهويل وبالمصادر",
    "accent_alternate": False,
    "headline_arabic_ratio": 0.55,
    "bg": (8, 14, 40),
}

PROFILES = {"wealthradar": _WEALTHRADAR, "bytewatch": _BYTEWATCH}
P = PROFILES.get(NAME, _WEALTHRADAR)
IS_TECH = P["relevance"] == "tech"
