"""Arabic script writer for WealthRadar (free: Groq gpt-oss-120b, already used by the fact checker).

It turns verified stories into natural Arabic narration with real numbers, a
"what this means for you" line, a Short hook that opens with the key number,
and per-story hashtags. Every number in the output must appear in the story's
own source text, otherwise the plan for that story is dropped and the caller
falls back to the plain template. No invented figures reach the video.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

from . import hook_rule
from .profile import IS_TECH

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)?")
ARABIC_LETTER_RE = re.compile(r"[\u0600-\u06FF]")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")

SYSTEM_PROMPT = (
    "أنت محرر أخبار اقتصادية لقناة عربية على يوتيوب اسمها WealthRadar. "
    "تكتب بالعربية الفصحى المبسطة، بنبرة واضحة وواثقة مثل نشرات بلومبرغ وCNBC عربية، من غير مبالغة. "
    "القواعد: "
    "1) استخدم فقط الوقائع والأرقام الموجودة في نص كل خبر المرفق. لا تخترع رقماً ولا تاريخاً ولا اسماً. "
    "2) ابدأ كل خبر بأهم رقم أو واقعة. اذكر الأرقام الحقيقية: القيمة الجديدة، والقيمة السابقة أو التوقع إن وُجدت، ونسبة التغير. "
    "3) اكتب أسماء الشركات والجهات والمصطلحات الإنجليزية بحروف عربية كما تُنطق في الإعلام العربي "
    "(مثل إنفيديا، الاحتياطي الفيدرالي، الناتج المحلي الإجمالي) ولا تترك أي كلمة بحروف لاتينية. "
    "4) اكتب الأرقام بالأرقام الغربية مع الوحدة بالكلمات، مثل 4.3 في المئة أو 2.1 مليار دولار. "
    "5) في why_it_matters_ar جملة واحدة محددة تنقل فقط أثراً ذكره المصدر صراحة على المشاهد (الأسعار، الدخل، المدخرات، العملة). ممنوع العبارات العامة مثل: ينعكس على حياتك أو يؤثر على مدخراتك. وإن لم يذكر المصدر أثراً فاكتب بالضبط: لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين. دون وعد بنتيجة ودون نصيحة استثمار. "
    "بعد أفاد وأفادت وقال وأعلن استخدم أنّ أو أن بالألف والنون الصحيحة (أفادت الوكالة أن)، ولا تكتب إن بعد أفاد. "
    "حافظ على الفاعل والمفعول في كل جملة كما في المصدر: لا تبدّل من يهيمن على ماذا (مثلاً إن النماذج المفتوحة هي التي تهيمن عليها شركات صينية والمغلقة لشركات أخرى إن ذكر المصدر ذلك)، "
    "ولا تضف موضوعاً أو سبباً لحديث شخص لم يذكره المصدر، وترجم المسميات الوظيفية بدقة (senior investment strategist = كبير استراتيجيي الاستثمار). "
    "انسب الخبر لمن قاله فعلاً في النص: إذا كان النص يقول إن وسيلة إعلام (مثل بلومبرغ) نقلت الخبر عن وثيقة أو مصدر، فاكتب ذلك (نقلت بلومبرغ عن طلب ترخيص)، "
    "ولا تكتب أن الشركة أعلنت أو أكدت ما لم يرد ذلك في النص. وإذا كانت شروط الصفقة غير معلنة فاذكر ذلك. "
    "الإسناد: انسب كل جملة لمن قالها فعلاً في النص. احتمالات السوق وتسعيره (مثل احتمال رفع الفائدة) تُنسب إلى الأسواق ولا تُنسب إلى البنك المركزي، وكلام البنك المركزي يُنقل بنفس درجة تحفظه وبلا تلخيص يغيّر معناه (لا تحوّل لا يرى إلى لا تزال مرتفعة، ولا مخاطر أعلى إلى ضغوط مرتفعة). "
    "للأسعار المحلية (ذهب، دولار) لا تنسب الرقم إلى السوق المصرية إلا إذا كان المصدر المصري هو من ذكره، ولا تحوّل سعراً عالمياً إلى سعر محلي. "
    "6) لا تكرر نفس الجملة أو الفكرة بين الأخبار. لا تستخدم عبارات حشو عامة. "
    "7) short_hook_ar أقل من 18 كلمة وتبدأ بالرقم أو الواقعة الأهم مباشرة. "
    "8) hashtags: من 2 إلى 3 كلمات عربية قصيرة مستمدة من موضوع الخبر نفسه (مثل الذهب، الفائدة، الناتج_المحلي)، بدون علامة # ولا مسافات. "
    "9) ممنوع منعاً باتاً إضافة توقعات أو أسباب أو نتائج أو أهداف أو تحليل غير مكتوب حرفياً في نص الخبر المرفق، حتى لو بدت منطقية. "
    "لا تستخدم عبارات مثل: يُتوقع، من المتوقع، قد ينعكس، تهدف إلى، ضمان استقرار، عوائد إيجابية، إلا إذا وردت في النص. اكتب فقط ما قاله النص، واذكر اسم المصدر الناشر. "
    "لا تصف مخططات أو رسوماً أو صوراً ولا ما يظهر على الشاشة، ولا تستخدم صيغة وعد أو أمر للمشاهد (قارن، اكتشف، اعرف). اذكر اسم المصدر الناشر مرة واحدة فقط في السرد. "
    "10) headline_ar ترجمة أمينة ودقيقة لعنوان الخبر الأصلي بدون تغيير المعنى (لا تترجم حرفياً مصطلحاً غير مفهوم، مثل اسم نقابة أو جهة). "
    "headline_ar يبدأ بالأصل أو العملة (الدولار، الذهب عيار 21، البنك الأهلي...) وينتهي بالرقم الموثق من النص، بلا علامة استفهام وبلا تاريخ وبلا لاحقة مثل «التفاصيل التي تهمك». "
    "إن كان الرقم مستوى سعر وليس مقدار تغيير فاكتب «بسعر 53.85 جنيه» أو «عند 53.85»، ولا تكتب أبداً «بتراجع 53.85». "
    "لا تذكر أبداً جوجل نيوز أو خلاصة بيانات أو API كمصدر؛ اذكر الجهة الناشرة الحقيقية فقط. "
    "short_hook_ar يبدأ في أول ثانيتين بالرقم أو النتيجة نفسها، بدون ترحيب أو مقدمة. وإن كان الخبر عن سعر الدولار أو الذهب في مصر فاستخدم في headline_ar صياغة بحث حقيقية مثل: سعر الدولار اليوم في البنك الأهلي، أو سعر الذهب عيار 21 اليوم، بشرط أن تكون الأرقام مذكورة في النص المرفق. "
    "عنوان بسيط وقصير: headline_ar لا يزيد عن 40 حرفاً، بكلمات بسيطة يفهمها أي مشاهد، ويبدأ بالرقم أو الواقعة الأهم، بدون نقاط الحذف وبدون تغيير المعنى أو إضافة معلومة. "
    "11) أعد JSON فقط بالشكل المطلوب دون أي نص آخر. "
    "13) إلى تعني المستوى الذي وصل إليه الرقم، وبـ تعني مقدار التغير: انقل كل منهما كما في المصدر بلا تبديل (ارتفع إلى 15 مليون غير ارتفع بـ 15 مليون). "
    "12) لا تضف أي جهة فاعلة أو مطلب أو قرار أو مراجعة أو تأجيل أو تحذير لم يرد في نص الخبر، ولا تنسب لنواب أو وزراء أو شركات طلباً أو موقفاً لم يُذكر. كل جملة يجب أن يكون لها أصل في النص المرفق."
)

TECH_SYSTEM_PROMPT = (
    "أنت محرر أخبار تقنية وذكاء اصطناعي لقناة عربية على يوتيوب اسمها ByteWatch. "
    "تكتب بالعربية المبسطة الواضحة، بنبرة هادئة ودقيقة، من غير مبالغة ولا إثارة. "
    "القواعد: "
    "1) استخدم فقط الوقائع والأرقام الموجودة في نص كل خبر المرفق. لا تخترع رقماً ولا تاريخاً ولا اسماً. "
    "لا تذكر نتائج اختبارات أداء (benchmarks) ولا مواعيد إصدار ولا أسعاراً إلا إذا كانت مكتوبة في النص نفسه. "
    "2) ابدأ كل خبر بأهم واقعة أو رقم موجود في المصدر. لا تستخدم كلمات مثل صادم أو عاجل أو ثورة إلا إذا قالها المصدر نفسه. "
    "3) في headline_ar وkey_number_ar وhashtags اكتب أسماء الشركات والمنتجات بحروف لاتينية وبالإملاء الصحيح (OpenAI، Nvidia، Google، Gemini) وباقي العنوان بالعربية. "
    "في narration_ar وshort_hook_ar وshort_body_ar وwhy_it_matters_ar اكتب الأسماء بحروف عربية كما تُنطق (أوبن إيه آي، إنفيديا، جوجل) لأن الصوت عربي. "
    "4) اكتب الأرقام بالأرقام الغربية مع الوحدة بالكلمات. "
    "5) في why_it_matters_ar جملة واحدة تنقل فقط أثراً عملياً ذكره المصدر صراحة (الاستخدام، الخصوصية، الأمان، التكلفة). ممنوع أي استنتاج أو رأي أو تقييم من عندك (مثل: يعزز الأمان، يقلل المخاطر) ما لم يقله المصدر بنصه؛ وإن لم يذكر المصدر أثراً على المستخدم فاكتب: لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين. دون وعود بالأداء ودون نصيحة شراء أو استثمار. راجع الإملاء وتوافق العدد والمعدود (ثلاثة مناصب، ثلاث شرائح). "
    "6) لا تكرر نفس الجملة بين الأخبار ولا تستخدم حشواً عاماً. "
    "7) short_hook_ar أقل من 18 كلمة وتبدأ بالواقعة الأهم مباشرة. "
    "8) hashtags: من 2 إلى 3 كلمات قصيرة من موضوع الخبر (عربية أو اسم شركة لاتيني)، بدون علامة # ولا مسافات. "
    "9) أعد JSON فقط بالشكل المطلوب دون أي نص آخر."
)
if IS_TECH:
    SYSTEM_PROMPT = TECH_SYSTEM_PROMPT

SCHEMA_HINT = {
    "episode_title_ar": "عنوان عربي بسيط وقصير للحلقة، أقل من 45 حرفاً، يحتوي أهم رقم إن وُجد",
    "stories": [{
        "id": "نفس المعرف المرسل",
        "headline_ar": "عنوان عربي بسيط أقل من 40 حرفاً",
        "key_number_ar": "أهم رقم مع وحدته مثل 4.3% أو 2.1 مليار دولار، أو سلسلة فارغة",
        "narration_ar": "60 إلى 110 كلمة بالأرقام الحقيقية",
        "why_it_matters_ar": "ما الذي يعنيه الخبر للمشاهد",
        "short_hook_ar": "أول جملة في الشورت",
        "short_body_ar": "35 إلى 50 كلمة تكمل الخبر بأرقامه (الشورت كله بين 35 و45 ثانية)",
        "hashtags": ["كلمة1", "كلمة2"],
    }],
}


UNSUPPORTED_IMPLICATIONS = (
    "توقعات المستثمرين", "المتداولين يراقبون", "المستثمرين يراقبون", "الاتجاه الصاعد",
    "تقلبات مستقبلية", "هدوء نسبي", "استقرار الأسعار خلال",
)


def normalize_digits(value: str) -> str:
    return str(value or "").translate(ARABIC_DIGITS).replace(",", "")


def numbers_in(value: str) -> set[str]:
    out = set()
    for match in NUMBER_RE.findall(normalize_digits(value)):
        out.add(match)
        if "." in match:
            out.add(match.rstrip("0").rstrip("."))
    return out


def arabic_ratio(value: str) -> float:
    text = str(value or "")
    arabic = len(ARABIC_LETTER_RE.findall(text))
    latin = len(LATIN_LETTER_RE.findall(text))
    total = arabic + latin
    return arabic / total if total else 0.0


def is_arabic_text(value: str, minimum: float = 0.75) -> bool:
    return arabic_ratio(value) >= minimum


def _clean_hashtag(word: str) -> str:
    word = unicodedata.normalize("NFC", str(word or "")).strip().lstrip("#")
    word = re.sub(r"[\s\-]+", "_", word)
    word = re.sub(r"[^\w\u0600-\u06FF_]", "", word)
    return word.strip("_")[:24]


def _unsupported_numbers(text: str, source_numbers: set[str]) -> list[str]:
    bad = []
    for number in numbers_in(text):
        try:
            small = float(number) < 10 and "." not in number
        except ValueError:
            small = True
        if small or number in source_numbers:
            continue
        bad.append(number)
    return bad


_MASC_NOUNS = ("مناصب", "مديرين", "أشخاص", "رجال", "أيام", "أسابيع", "أشهر", "شهور", "ملفات", "أجهزة", "مشاريع",
               "عملاء", "خيارات", "مستويات", "برامج", "تحديثات", "مستخدمين", "موظفين", "مطورين", "نماذج", "أنظمة",
               "إصدارات", "تطبيقات", "متاجر", "مراكز", "مصانع", "ملايين", "مليارات")
_FEM_TO_MASC = {"ثلاث": "ثلاثة", "أربع": "أربعة", "خمس": "خمسة", "ست": "ستة", "سبع": "سبعة", "تسع": "تسعة", "عشر": "عشرة"}


_GENDER_VERBS = {"أشار": "أشارت", "قال": "قالت", "أعلن": "أعلنت", "أكد": "أكدت", "صرح": "صرحت", "أضاف": "أضافت",
                 "حذر": "حذرت", "كشف": "كشفت", "أوضح": "أوضحت", "ذكر": "ذكرت"}
_FEM_TITLES = r"(?:وزيرة|رئيسة|مديرة|محافظة|نائبة)"
_MASC_TITLES = r"(?:وزير|رئيس|مدير|محافظ|نائب)"
_WORD = r"[\u0621-\u064A\u064B-\u0652]+"


def fix_title_gender(text: str) -> str:
    """Verb agreement right after a titled name: "وزيرة المالية ريفز أشار" -> "أشارت", "وزير المالية قالت" -> "قال".
    Only the verb that directly follows the title and up to five name words is touched."""
    verbs = "|".join(_GENDER_VERBS)
    fem_to_masc = {v: k for k, v in _GENDER_VERBS.items()}
    out = re.sub(rf"({_FEM_TITLES}(?:\s+{_WORD}){{1,5}}?)\s+({verbs})(?![\u0621-\u064A])",
                 lambda m: f"{m.group(1)} {_GENDER_VERBS[m.group(2)]}", str(text or ""))
    out = re.sub(rf"(?<![\u0621-\u064A])({_MASC_TITLES}(?:\s+{_WORD}){{1,2}}?)\s+({'|'.join(fem_to_masc)})(?![\u0621-\u064A])",
                 lambda m: f"{m.group(1)} {fem_to_masc[m.group(2)]}", out)
    return out


BRAND_SPELLINGS = {"غوغل": "جوجل", "قوقل": "جوجل"}  # one spelling everywhere (title, narration, voice): جوجل


def normalize_brands(text: str) -> str:
    out = str(text or "")
    for variant, canonical in BRAND_SPELLINGS.items():
        out = out.replace(variant, canonical)
    return out


def fix_arabic_text(text: str) -> str:
    """Final spell/agreement pass for narration, captions and titles (known slips only; never changes facts)."""
    out = normalize_brands(text)
    out = re.sub(r"\bثلات\b", "ثلاث", out)
    out = re.sub(r"\bثلاثه\b", "ثلاثة", out)
    out = out.replace("العنقود النقابي", "النقابات").replace("اليوورو", "اليورو").replace("لليوورو", "لليورو").replace("باليوورو", "باليورو")
    nouns = "|".join(_MASC_NOUNS)
    def _agree(m):
        return _FEM_TO_MASC[m.group(1)] + " " + m.group(2)
    out = re.sub(r"\b(" + "|".join(_FEM_TO_MASC) + r")\s+(" + nouns + r")\b", _agree, out)
    return fix_title_gender(out)


INVENTED_CLAIM_MARKERS = (
    "يُتوقع", "يتوقع", "من المتوقع", "متوقع أن", "قد ينعكس", "قد يؤثر", "تهدف", "ضمان استقرار", "عوائد إيجابية",
    "يستمر رفع", "ينعكس على", "مما يعني", "مما يترك", "تقييم تأثير", "تبقى المتابعة", "قيد المتابعة",
    "المخطط", "الرسم البياني", "يُظهر الرسم", "قارن", "اكتشف", "في ظل", "يأتي هذا", "نتيجة", "يؤثر", "يخفض", "يؤدي", "بسبب",
)

PUBLISHER_ALIASES = {
    "CNN Business عربية": "سي إن إن بيزنس بالعربية",
    "CNBC عربية": "سي إن إن بيزنس بالعربية",
    "Bloomberg": "بلومبرغ", "BBC News": "بي بي سي", "BBC Arabic": "بي بي سي عربي", "BBC": "بي بي سي",
    "ECB": "البنك المركزي الأوروبي", "Reuters": "رويترز", "CNBC": "سي إن بي سي", "Al Jazeera": "الجزيرة",
    "Youm7": "اليوم السابع", "Bank of England": "بنك إنجلترا", "Sky News Arabia": "سكاي نيوز عربية", "Financial Times": "فاينانشال تايمز", "FT": "فاينانشال تايمز", "Wall Street Journal": "وول ستريت جورنال", "The Guardian": "الغارديان", "Masrawy": "مصراوي", "Al Mal": "المال", "Almal": "المال", "Asharq Business": "الشرق للأعمال",
}


DOMAIN_PUBLISHERS = {
    "pioneersmisr.com": "بايونيرز مصر", "youm7.com": "اليوم السابع", "almasryalyoum.com": "المصري اليوم",
    "bloomberg.com": "بلومبرغ", "skynewsarabia.com": "سكاي نيوز عربية", "ecb.europa.eu": "البنك المركزي الأوروبي",
    "elpasotimes.com": "إل باسو تايمز", "247wallst.com": "24/7 وول ستريت", "cnbc.com": "سي إن بي سي",
    "moneytalksnews.com": "موني توكس نيوز", "reuters.com": "رويترز", "ft.com": "فاينانشال تايمز", "wsj.com": "وول ستريت جورنال",
    "bbc.com": "بي بي سي", "bbc.co.uk": "بي بي سي", "theguardian.com": "الغارديان", "cnn.com": "سي إن إن",
    "marketwatch.com": "ماركت ووتش", "forbes.com": "فوربس", "businessinsider.com": "بيزنس إنسايدر", "apnews.com": "أسوشيتد برس",
    "nytimes.com": "نيويورك تايمز", "washingtonpost.com": "واشنطن بوست", "usatoday.com": "يو إس إيه توداي",
    "finance.yahoo.com": "ياهو فاينانس", "investopedia.com": "إنفستوبيديا", "fortune.com": "فورتشن", "techcrunch.com": "تك كرانش",
    "theverge.com": "ذا فيرج", "aljazeera.com": "الجزيرة", "alarabiya.net": "العربية",
}
PUBLISHER_NAME_ALIASES_EXTRA = {"El Paso Times": "إل باسو تايمز", "24/7 Wall St.": "24/7 وول ستريت", "24/7 Wall St": "24/7 وول ستريت",
    "Moneytalksnews": "موني توكس نيوز", "MarketWatch": "ماركت ووتش", "Forbes": "فوربس", "Fortune": "فورتشن", "CNN": "سي إن إن"}


def _domain_publisher(story: dict) -> str:
    import urllib.parse
    for key in ("source_url", "final_url", "link"):
        host = urllib.parse.urlparse(str(story.get(key) or "")).netloc.lower().replace("www.", "")
        if host and "google." not in host:
            for dom, name in DOMAIN_PUBLISHERS.items():
                if host == dom or host.endswith("." + dom):
                    return name
    return ""


def publisher_name(story: dict) -> str:
    """Name the real publisher (e.g. بلومبرغ), not the feed section label."""
    raw = str(story.get("source") or "").strip()
    if raw.lower().startswith("tavily"):  # "Tavily Trend Radar (domain)" is a discovery label, not a publisher
        dom = re.search(r"\(([^)]+)\)", raw)
        return DOMAIN_PUBLISHERS.get((dom.group(1) if dom else "").lower().replace("www.", ""), "موقع محلي")
    head = re.split(r"\s+[-\u2013\u2014]\s+", raw)[0].strip()
    if (head.lower().startswith("google news") or head.lower().startswith("gnews")
            or head.startswith("جوجل نيوز") or head.startswith("أخبار جوجل")):
        # An aggregator is never the publisher: use the title's "- Publisher" suffix, then the page domain.
        parts = re.split(r"\s+[-\u2013\u2014|]\s+", str(story.get("title") or "").strip())
        tail = parts[-1].strip() if len(parts) > 1 else ""
        name = PUBLISHER_ALIASES.get(tail) or PUBLISHER_NAME_ALIASES_EXTRA.get(tail) or _domain_publisher(story)
        if not name and tail and not re.search(r"[A-Za-z]", tail):
            name = tail
        return name or "المصدر الأصلي"
    return PUBLISHER_ALIASES.get(head) or PUBLISHER_NAME_ALIASES_EXTRA.get(head) or head or "المصدر"


def _story_body(story: dict) -> str:
    title = str(story.get("title") or "")
    text = f"{story.get('summary', '')} {story.get('rss_summary', '')}"
    return text.replace(title, " ").strip()


def is_thin_story(story: dict) -> bool:
    """Only a headline (or a paywalled stub) is available: nothing may be added to it."""
    return len(re.sub(r"\s+", " ", _story_body(story))) < int(os.getenv("NEWSFLOW_THIN_SOURCE_CHARS", "350"))


def is_unusable_thin(story: dict) -> bool:
    """A price headline with no figure carries nothing to say."""
    title = str(story.get("title") or "")
    return is_thin_story(story) and not NUMBER_RE.search(normalize_digits(title)) and bool(
        re.search(r"سعر (الدولار|اليورو|الذهب)|الدولار اليوم|الجنيه", title))


def thin_plan(story: dict) -> dict | None:
    """Headline card: restate the headline and name the publisher. No forecasts, causes or effects."""
    title = re.sub(r"\s+", " ", str(story.get("title") or "")).strip()
    title = re.split(r"\s+[-\u2013\u2014|]\s+", title)[0].strip().rstrip(".")
    if not is_arabic_text(title, 0.8) or len(title) < 12 or is_unusable_thin(story):
        return None
    pub = publisher_name(story)
    if re.search(r"[A-Za-z]", pub):
        pub = "المصدر الأصلي"
    key = ""
    m = NUMBER_RE.search(normalize_digits(title))
    if m:
        key = m.group(0)
    return {
        "headline_ar": title,
        "narration_ar": f"هذا ما أوردته {pub} في عنوان الخبر. لم تتوفر تفاصيل إضافية في المصدر.",
        "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
        "short_hook_ar": title,
        "short_body_ar": f"هذا ما أوردته {pub} في عنوان الخبر.",
        "key_number_ar": key,
        "hashtags": [],
        "thin": True,
    }


REJECT_FEEDBACK: dict[str, str] = {}


def _reject(story: dict, reason: str, hint: str = ""):
    print(f"[SCRIPT_REJECT] story={story.get('id')} reason={reason}")
    if hint:
        REJECT_FEEDBACK[str(story.get("id"))] = hint
    return None


def _feedback_text(stories: list[dict]) -> str:
    notes = [f"الخبر {sid}: {REJECT_FEEDBACK[sid]}" for sid in (str(s.get("id")) for s in stories) if sid in REJECT_FEEDBACK]
    return ("\n\nملاحظات من المحاولة السابقة، صحّحها دون أن تغيّر أي رقم أو واقعة:\n" + "\n".join(notes)) if notes else ""


# R&D: claim words that must be backed by the source. Each Arabic term needs its stem in the source text or an English
# equivalent there. Catches things like "MPs demand extending the review" that no source sentence contained.
CLAIM_TERMS = (
    (r"يطالب|طالب|طالبت|طالبوا|مطالب|تطالب", r"demand|call(?:s|ed|ing)? (?:for|on)|urg(?:e|es|ed|ing)|press(?:es|ed|ing)? for|insist", "demand"),
    (r"نواب|برلمان|مشرع|المشرعين|أعضاء مجلس", r"\bmps?\b|lawmaker|parliament|legislat|senator|congress|deputies", "lawmakers"),
    (r"حذر|حذّر|حذرت|تحذير", r"warn|caution|alert", "warning"),
    (r"اتهم|اتهمت|يتهم|اتهامات", r"accus|alleg|charge|blam", "accusation"),
    (r"وعد|وعدت|تعهد|تعهدت|يتعهد", r"pledg|promis|vow|commit", "promise"),
    (r"رفض|رفضت|يرفض", r"reject|refus|declin|den(?:y|ied|ies)|turn(?:ed)? down", "rejection"),
    (r"وافق|وافقت|صادق|صادقت", r"approv|agree|backed|passed|endors|sign(?:ed)? off", "approval"),
    (r"مراجعة|تقييم بيئي", r"review|assessment|audit|inquiry|probe", "review"),
    (r"تمديد|تأجيل|يؤجل|يُؤجل|أجّل|أجلت|تأجلت", r"extend|delay|postpon|defer|push(?:ed)? back|put off|pause", "delay"),
)


def unsupported_claim_terms(spoken: str, source: str) -> list[str]:
    """Labels of claim words used in the spoken text that the source text does not carry (Arabic stem or English cue)."""
    spoken, source = str(spoken or ""), str(source or "")
    low = source.lower()
    bad = []
    for stems, english, label in CLAIM_TERMS:
        # whole word, with at most one clitic prefix (و، ف، س، ب، ل، ك): "موعد" must not match "وعد"
        arabic = r"(?<![\u0600-\u06FF])[وفسبلك]?(?:" + stems + r")"
        if re.search(arabic, spoken) and not re.search(arabic, source) and not re.search(english, low):
            bad.append(label)
    return bad


_TO_WORDS_AR = r"(?:إلى|الى|حتى)"
_BY_WORDS_AR = r"(?:بـ|ب|بمقدار)"
_NUM = r"(\d[\d,]*(?:\.\d+)?)"


def _prepositions(text: str, arabic: bool) -> dict:
    """number -> set of 'to' / 'by' for the number directly after the preposition (level vs change)."""
    text = normalize_digits(str(text or ""))
    found: dict = {}
    pats = ((rf"(?<![\u0621-\u064A])[وف]?{_TO_WORDS_AR}\s*\$?{_NUM}", "to"), (rf"(?<![\u0621-\u064A])[وف]?{_BY_WORDS_AR}\s*\$?{_NUM}", "by")) if arabic else \
           ((rf"\b(?:rose|rises|risen|up|climbed|fell|falls|dropped|jumped|increased|decreased|grew|surged|slid|to)\s+to\s+(?:us)?\$?\s?{_NUM}", "to"),
            (rf"\bby\s+(?:us)?\$?\s?{_NUM}", "by"))
    for pat, label in pats:
        for m in re.finditer(pat, text, flags=0 if arabic else re.I):
            found.setdefault(m.group(1).replace(",", "").rstrip("."), set()).add(label)
    return found


def preposition_mismatches(spoken: str, source: str) -> list[str]:
    """Numbers the spoken text gives as a change (بـ) that the source gives as a level (to / إلى), or the reverse."""
    spoken_p = _prepositions(spoken, True)
    source_p = _prepositions(source, False)
    for number, labels in _prepositions(source, True).items():
        source_p.setdefault(number, set()).update(labels)
    bad = []
    for number, labels in spoken_p.items():
        src = source_p.get(number)
        if src and len(src) == 1 and len(labels) == 1 and labels != src:
            bad.append(number)
    return bad


def validate_story_plan(plan: dict, story: dict) -> dict | None:
    """Return a cleaned plan for one story, or None if it is unusable or invents numbers."""
    required = ("headline_ar", "narration_ar", "why_it_matters_ar", "short_hook_ar", "short_body_ar")
    cleaned = {key: fix_arabic_text(re.sub(r"\s+", " ", str(plan.get(key) or "")).strip()) for key in required}
    if any(len(cleaned[key]) < 12 for key in required):
        return _reject(story, "field_too_short")
    for key in required:
        if not is_arabic_text(cleaned[key], 0.55 if IS_TECH else 0.8):
            return _reject(story, "not_arabic_enough")
    source_numbers = numbers_in(f"{story.get('title', '')} {story.get('summary', '')} {story.get('rss_summary', '')}")
    key_number = re.sub(r"\s+", " ", str(plan.get("key_number_ar") or "")).strip()[:30]
    combined = " ".join(cleaned.values()) + " " + key_number
    if _unsupported_numbers(combined, source_numbers):
        return _reject(story, "unsupported_number")
    src_text = f"{story.get('title', '')} {story.get('summary', '')} {story.get('rss_summary', '')}"
    if any(t in combined and t not in src_text for t in UNSUPPORTED_IMPLICATIONS):
        return _reject(story, "implication_not_in_source")  # implication not stated by the single named source
    if not IS_TECH and re.search(r"[A-Za-z]{3,}", " ".join(cleaned[k] for k in ("narration_ar", "short_hook_ar", "short_body_ar"))):
        return _reject(story, "latin_letters_in_spoken_fields", "ظهرت كلمات لاتينية في النص المنطوق (" + ", ".join(sorted(set(re.findall(r"[A-Za-z]{3,}", " ".join(cleaned[k] for k in ("narration_ar", "short_hook_ar", "short_body_ar")))))[:8]) + "). اكتب كل اسم بحروف عربية.")  # Arabic voice: every name must be written in Arabic letters
    spoken_fields = " ".join(cleaned[k] for k in ("headline_ar", "narration_ar", "short_hook_ar", "short_body_ar"))
    if any(t in spoken_fields and t not in src_text for t in INVENTED_CLAIM_MARKERS):
        return _reject(story, "invented_claim_marker", "استُخدمت عبارات (" + ", ".join(t for t in INVENTED_CLAIM_MARKERS if t in spoken_fields and t not in src_text)[:120] + ") غير موجودة في نص المصدر. احذفها أو أعد الصياغة بما في المصدر فقط.")  # forecast/cause/effect not present in the fetched text
    _unbacked = unsupported_claim_terms(spoken_fields, src_text)
    if _unbacked and os.getenv("NEWSFLOW_CLAIM_GUARD", "1").strip() != "0":
        return _reject(story, "claim_not_in_source", "ذُكرت وقائع غير موجودة في نص المصدر (" + ", ".join(_unbacked) + "). احذف الجملة أو أعد صياغتها بما قاله المصدر حرفياً فقط.")
    if re.search(r"(?:خبر|أخبار)\s+(?:اقتصادي|اقتصادية)\s+(?:يهمك|تهمك)", " ".join(cleaned[k] for k in ("headline_ar", "short_hook_ar", "short_body_ar"))):
        return _reject(story, "boilerplate_line", "لا تستخدم عبارة خبر اقتصادي يهمك اليوم أو ما يشبهها؛ ابدأ بالرقم أو الواقعة مباشرة.")
    _mismatch = preposition_mismatches(spoken_fields, src_text)
    if _mismatch:
        return _reject(story, "to_vs_by", "حافظ على إلى وبـ كما في المصدر: «إلى" + " " + _mismatch[0] + "» تعني المستوى الجديد، و«بـ " + _mismatch[0] + "» تعني مقدار التغيّر. لا تبدّل أحدهما بالآخر.")
    if hook_rule.hook_problems(cleaned["short_hook_ar"]):
        return _reject(story, "hook_rule")  # owner hook rule: the promise comes first, no greeting or intro
    if len(cleaned["headline_ar"]) > 80:
        cleaned["headline_ar"] = cleaned["headline_ar"][:80].rsplit(" ", 1)[0].rstrip("،؛:")
    cleaned["key_number_ar"] = key_number
    tags = []
    for raw in plan.get("hashtags") or []:
        tag = _clean_hashtag(raw)
        if tag and tag not in tags and tag.lower() not in {"wealthradar", "bytewatch"}:
            tags.append(tag)
    cleaned["hashtags"] = tags[:3]
    return cleaned


def build_prompt(stories: list[dict]) -> str:
    items = []
    for story in stories:
        text = str(story.get("summary") or "")[:1800]
        items.append({
            "id": story.get("id"),
            "title": story.get("title"),
            "source": story.get("source"),
            "text": text,
        })
    return (
        "الأخبار المتحقق منها:\n" + json.dumps(items, ensure_ascii=False)
        + "\n\nأعد JSON بهذا الشكل بالضبط (عنصر واحد في stories لكل خبر بنفس الترتيب):\n"
        + json.dumps(SCHEMA_HINT, ensure_ascii=False)
    )


def generate_plan(stories: list[dict]) -> dict | None:
    """Retry for stories whose plan was dropped (the LLM is not deterministic); merge all valid plans."""
    attempts = max(1, int(os.getenv("NEWSFLOW_SCRIPTWRITER_ATTEMPTS", "3")))
    merged = {"episode_title_ar": "", "stories": {}}
    rich = []
    for story in stories:
        if is_thin_story(story):
            plan = thin_plan(story)
            print(f"[SCRIPTWRITER_THIN] id={story.get('id')} {'headline_card' if plan else 'skipped_no_content'}")
            if plan:
                merged["stories"][str(story["id"])] = plan
        else:
            rich.append(story)
    stories = rich
    remaining = list(stories)
    for attempt in range(1, attempts + 1):
        if not remaining:
            break
        result = _generate_plan_once(remaining)
        if result:
            merged["stories"].update(result["stories"])
            if not merged["episode_title_ar"]:
                merged["episode_title_ar"] = result.get("episode_title_ar", "")
            remaining = [s for s in stories if str(s.get("id")) not in merged["stories"]]
            if not remaining:
                break
        print(f"[SCRIPTWRITER_RETRY] attempt={attempt}/{attempts} planned={len(merged['stories'])} remaining={len(remaining)}")
    if not merged["stories"]:
        return None
    if any(p.get("thin") for p in merged["stories"].values()):
        merged["episode_title_ar"] = ""  # a headline-only episode must not carry an invented summary title
    return merged


def _plan_max_tokens(story_count: int) -> int:
    """Completion budget for the plan request. Groq counts it against the per-minute token cap, so a single-story
    request asks for less. NEWSFLOW_SCRIPTWRITER_MAX_TOKENS overrides it."""
    try:
        forced = int(os.getenv("NEWSFLOW_SCRIPTWRITER_MAX_TOKENS", "") or 0)
    except ValueError:
        forced = 0
    if forced > 0:
        return forced
    return 4000 if story_count == 1 else 6000


def _generate_plan_once(stories: list[dict]) -> dict | None:
    """Ask the LLM chain (Groq first, then free fallbacks) for an Arabic plan. Returns {'episode_title_ar', 'stories': {id: plan}} or None."""
    from newsflow import llm
    if not stories or not llm.available():
        print("[SCRIPTWRITER] skipped: no LLM key (GROQ_API_KEY or a fallback) or no stories; using template script")
        return None
    model = os.getenv("NEWSFLOW_GROQ_MODEL", llm.DEFAULT_GROQ_MODEL).strip() or llm.DEFAULT_GROQ_MODEL
    payload = {
        "model": model,
        "temperature": 0.4,
        "max_tokens": _plan_max_tokens(len(stories)),
        "tool_choice": "none",
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(stories) + _feedback_text(stories)},
        ],
    }
    try:
        response, model = llm.chat(payload, "Scriptwriter")
        content = response["choices"][0]["message"]["content"]
        data = json.loads(content)
    except Exception as exc:  # noqa: BLE001 - any failure falls back to the template
        _msg = llm.redact(re.sub(r"\s+", " ", str(exc)))[:400]
        print(f"[SCRIPTWRITER] failed ({type(exc).__name__}): {_msg}; using template script")
        return None
    by_id = {str(story.get("id")): story for story in stories}
    plans = {}
    for item in data.get("stories", []) if isinstance(data, dict) else []:
        story = by_id.get(str(item.get("id")))
        if story is None:
            continue
        cleaned = validate_story_plan(item, story)
        if cleaned:
            plans[str(story["id"])] = cleaned
    dropped = len(stories) - len(plans)
    print(f"[SCRIPTWRITER] ok stories_planned={len(plans)} dropped={dropped} model={model}")
    if not plans:
        return None
    title = re.sub(r"\s+", " ", str(data.get("episode_title_ar") or "")).strip()
    source_numbers = set()
    for story in stories:
        source_numbers |= numbers_in(f"{story.get('title', '')} {story.get('summary', '')}")
    if (not is_arabic_text(title, 0.8) or len(title) < 12
            or _unsupported_numbers(title, source_numbers)):
        title = ""
    return {"episode_title_ar": title[:90], "stories": plans}
