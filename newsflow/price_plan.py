"""Deterministic price plan, no LLM. A verified CBE exchange rate goes in, the plan object the Short flags read
comes out: headline_ar, key_number_ar, attribution_source, hook, body and the story fields around them.

The Arabic text is fixed templates filled with the sourced numbers only (buy, sell, the previous saved value and
the CBE values of other currencies). Nothing is estimated and nothing is advice. Fail closed: a page that is
older than three days, a value outside its plausible range, buy above sell, or a jump of more than 10 percent
against the previous saved value raises PriceDataError and no story is built for that currency.
Source page: the CBE exchange rates table (plain HTML, Arabic).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

CBE_URL = "https://www.cbe.org.eg/ar/economic-research/statistics/cbe-exchange-rates"
SOURCE_NAME = "البنك المركزي المصري"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")
# code: (page name after normalisation, spoken name, plausible range in EGP)
ASSETS = {
    "USD": ("دولار امريكي", "الدولار", (20.0, 120.0)),
    "EUR": ("يورو", "اليورو", (20.0, 150.0)),
    "GBP": ("جنيه استرليني", "الجنيه الإسترليني", (20.0, 170.0)),
    "SAR": ("ريال سعودي", "الريال السعودي", (4.0, 30.0)),
    "AED": ("درهم اماراتي", "الدرهم الإماراتي", (4.0, 30.0)),
    "KWD": ("دينار كويتي", "الدينار الكويتي", (60.0, 300.0)),
}
STYLE_WPS = {"A": 2.3, "B": 2.0, "C": 1.8}
TARGET_SECONDS = 40.0  # the Short must land between 35 and 45 s
MAX_JUMP = 0.10
MAX_PAGE_LAG_DAYS = 3  # a page this old is stale: the lane publishes nothing rather than an old number
MAX_SPREAD = 1.03
_TATWEEL = "\u0640"
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


class PriceDataError(ValueError):
    """The rate cannot be used. The caller builds no story for it."""


def _norm(text: str) -> str:
    text = str(text).replace(_TATWEEL, "").replace("ى", "ي")
    text = re.sub("[أإآ]", "ا", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_cbe_rates(html: str) -> dict:
    """Read the page date and every known currency row. Returns {"date": date, "rates": {code: (buy, sell)}}."""
    html = str(html or "").translate(_DIGITS)
    match = re.search(r"الأسعار\s*لتاريخ\s*:?\s*(\d{1,2})/(\d{1,2})/(\d{4})", html)
    if not match:
        raise PriceDataError("the page has no rates date")
    try:
        page_date = date(int(match.group(3)), int(match.group(2)), int(match.group(1)))
    except ValueError as exc:
        raise PriceDataError("the rates date is not a real date") from exc
    rates = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", cell)).strip()
                 for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        if len(cells) != 3:
            continue
        name = _norm(cells[0])
        for code, (key, _spoken, _range) in ASSETS.items():
            if name == key:
                try:
                    rates[code] = (float(cells[1]), float(cells[2]))
                except ValueError as exc:
                    raise PriceDataError(f"{code}: a rate is not a number") from exc
    return {"date": page_date, "rates": rates}


ARABIC_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
                 "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")


def _arabic_day(day: date) -> str:
    """The page's own date, spoken plainly: '3 ديسمبر 2026'."""
    return f"{day.day} {ARABIC_MONTHS[day.month - 1]} {day.year}"


def cairo_today() -> date:
    return datetime.now(ZoneInfo("Africa/Cairo")).date()


def check_rate(code: str, buy: float, sell: float, page_date: date, today: date, prior=None) -> None:
    lag = (today - page_date).days
    if lag < 0:
        raise PriceDataError(f"{code}: the page is dated {page_date}, after today {today}")
    if lag > MAX_PAGE_LAG_DAYS:
        raise PriceDataError(f"{code}: the page is dated {page_date}, {lag} days before today {today}")
    low, high = ASSETS[code][2]
    if not (low <= buy <= high and low <= sell <= high):
        raise PriceDataError(f"{code}: value outside {low}-{high}")
    if buy > sell or sell / buy > MAX_SPREAD:
        raise PriceDataError(f"{code}: buy and sell are not consistent")
    if prior and abs(sell / float(prior["sell"]) - 1) > MAX_JUMP:
        raise PriceDataError(f"{code}: more than {int(MAX_JUMP * 100)} percent away from the previous saved value")


def load_history(path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_history(path, history: dict) -> None:
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass


def prior_for(history: dict, code: str, today: date):
    older = [e for e in history.get(code, []) if str(e.get("date")) < today.isoformat()]
    return max(older, key=lambda e: e["date"]) if older else None


def record(history: dict, code: str, day: date, buy: float, sell: float) -> None:
    entries = [e for e in history.get(code, []) if e.get("date") != day.isoformat()]
    entries.append({"date": day.isoformat(), "buy": buy, "sell": sell})
    history[code] = sorted(entries, key=lambda e: e["date"])[-30:]


def _fmt(value: float) -> str:
    return f"{value:.2f}"


def build_price_story(code: str, rates: dict, page_date: date, today: date, prior=None, style: str = "A") -> dict:
    """Story dict with a ready plan. Raises PriceDataError when the data does not pass the checks."""
    if code not in rates:
        raise PriceDataError(f"{code}: not on the page")
    buy, sell = rates[code]
    check_rate(code, buy, sell, page_date, today, prior)
    spoken = ASSETS[code][1]
    number = f"{_fmt(sell)} جنيه"
    current = page_date == today
    when = "اليوم" if current else _arabic_day(page_date)
    headline = f"سعر {spoken} {when} في البنك المركزي {number}"
    hook = f"{number} هو سعر بيع {spoken} {when} في البنك المركزي."
    lines = [f"سعر الشراء {_fmt(buy)} جنيه، وسعر البيع {_fmt(sell)} جنيه."]
    if prior:
        before = _fmt(float(prior["sell"]))
        if _fmt(sell) == before:
            lines.append(f"وهو نفس آخر سعر بيع سجلناه، {before} جنيه.")
        elif sell > float(prior["sell"]):
            lines.append(f"وهذا أعلى من آخر سعر بيع سجلناه، وكان {before} جنيه.")
        else:
            lines.append(f"وهذا أقل من آخر سعر بيع سجلناه، وكان {before} جنيه.")
    if current:
        lines.append("هذه هي الأسعار الرسمية المعلنة اليوم على موقع البنك المركزي.")
    else:
        lines.append(f"هذه أسعار {when} المعلنة على موقع البنك المركزي، ولم يصدر تحديث أحدث حتى الآن.")
    others = [(ASSETS[c][1], rates[c][1]) for c in ("EUR", "SAR", "AED") if c in rates and c != code][:3]
    if others:
        parts = "، ".join(f"{name} {_fmt(value)} جنيه" for name, value in others)
        lines.append(f"وللمقارنة، سعر بيع {parts}.")
    more = [(ASSETS[c][1], rates[c][0]) for c in ("EUR", "SAR", "AED", "KWD", "GBP") if c in rates and c != code][:3]
    if more:
        parts = "، ".join(f"{name} {_fmt(value)} جنيه" for name, value in more)
    lines.append(f"وسعر الشراء الرسمي {when} للعملات التالية: {parts}.")
    lines.append("وقد تختلف أسعار البنوك وشركات الصرف قليلا عن السعر الرسمي.")
    lines.append("وتتغير الأسعار خلال اليوم، فراجع المصدر الأصلي في وصف الفيديو.")
    wps = STYLE_WPS.get(str(style).upper(), 2.0)
    want = int(TARGET_SECONDS * wps) - len(hook.split()) - 12  # 12: source prefix and closing line
    body, count = [], 0
    for line in lines:
        if count >= want and len(body) >= 1:
            break
        body.append(line)
        count += len(line.split())
    body_text = " ".join(body)
    plan = {
        "headline_ar": headline,
        "narration_ar": f"{hook} {body_text}",
        "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
        "short_hook_ar": hook,
        "short_body_ar": body_text,
        "key_number_ar": number,
        "hashtags": ["أسعار_العملات", spoken.replace(" ", "_")],
        "deterministic": True,
        "price": {"code": code, "buy": buy, "sell": sell, "date": page_date.isoformat()},
    }
    return {
        "id": f"cbe-{code.lower()}-{today.isoformat()}",
        "title": headline,
        "summary": f"{hook} {lines[0]}",
        "source": SOURCE_NAME,
        "link": CBE_URL,
        "source_url": CBE_URL,
        "fact_check_status": "supported_live_data",
        "attribution_source": {"name": SOURCE_NAME, "url": CBE_URL},
        "plan": plan,
    }


def fetch_cbe_html(timeout: int = 25) -> str:
    from urllib.request import Request, urlopen
    request = Request(CBE_URL, headers={"User-Agent": BROWSER_UA, "Accept-Language": "ar,en;q=0.8",
                                        "Accept": "text/html,application/xhtml+xml"})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed official host
        return response.read().decode("utf-8", errors="replace")


def build_price_stories(codes=("USD",), style: str = "A", today: date | None = None, history_path=None,
                        fetch=fetch_cbe_html) -> list[dict]:
    """Stories for the requested currencies. Anything that fails a check is skipped and logged, never guessed."""
    today = today or cairo_today()
    try:
        page = parse_cbe_rates(fetch())
    except Exception as exc:  # noqa: BLE001 - network, parse or date problems all mean no story
        print(f"[PRICE_PLAN_BLOCKED] page {type(exc).__name__}: {str(exc)[:160]}")
        return []
    history = load_history(history_path) if history_path else {}
    stories = []
    for code in codes:
        try:
            story = build_price_story(code, page["rates"], page["date"], today, prior_for(history, code, today), style)
        except PriceDataError as exc:
            print(f"[PRICE_PLAN_BLOCKED] {exc}")
            continue
        stories.append(story)
        record(history, code, today, *page["rates"][code])
        print(f"[PRICE_PLAN] {code} sell={_fmt(page['rates'][code][1])} date={page['date']} words={len(story['plan']['narration_ar'].split())}")
    if history_path and stories:
        save_history(history_path, history)
    return stories
