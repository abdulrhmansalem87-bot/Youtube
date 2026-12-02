"""Title patterns for the A/B/C format test (approved via the main agent, 2026-12-02). Pure functions, no network.

P1 control   "<item> اليوم <bank/country> <number>" (asset first, number last)
P2 curiosity "الفرق بين <item> و<other item> بالأرقام" (statement, no question mark; numbers are on screen)
P3 alert     "<item> اتحرك: الرقم الجديد <number>"  only when the value changed vs the previous sourced
             value, otherwise it falls back to P1.
Every title is <= 50 chars, Arabic only, no "?", calendar date or "|" suffix ("اليوم" is allowed), carries the number, and passes the banned-wording guardrail. The values come from the
caller (sourced live data); nothing here invents a number.
"""
from __future__ import annotations

import re

TITLE_LIMIT = 50
BANNED = ("؟", "?", "|", "اشتري", "اشتر ", "متشتريش", "لا تشتري", "قبل ما تفوتك", "قبل أن تفوتك", "فرصة", "خطر", "وقف فورا", "وقف فورًا", "إياك")
_DIGIT = re.compile(r"[0-9٠-٩۰-۹]")

# Day-of-test rotation of pattern per style (day 1 = first day of the 7-day test). The prose was ambiguous about
# days 4-7, so this is one table that is easy to change: days 1-3 R0, days 4-5 R1, days 6-7 R2.
ROTATIONS = (
    {"A": "P3", "B": "P2", "C": "P1"},
    {"A": "P2", "B": "P1", "C": "P3"},
    {"A": "P1", "B": "P3", "C": "P2"},
)


def pattern_for(style: str, day: int) -> str:
    index = 0 if day <= 3 else 1 if day <= 5 else 2
    return ROTATIONS[index].get(style, "P1")


def guardrail_problems(title: str) -> list[str]:
    problems = []
    if len(title) > TITLE_LIMIT:
        problems.append(f"title is {len(title)} chars, over {TITLE_LIMIT}")
    if not _DIGIT.search(title) and not title.endswith("بالأرقام"):
        problems.append("no number in the title")
    if re.search(r"[A-Za-z]", title):
        problems.append("English letters in the title")
    if re.search(r"\d{1,2}\s*[/\-]\s*\d{1,2}|(يناير|فبراير|مارس|أبريل|مايو|يونيو|يوليو|أغسطس|سبتمبر|أكتوبر|نوفمبر|ديسمبر)", title):
        problems.append("calendar date in the title")
    for word in BANNED:
        if word in title:
            problems.append(f"banned wording: {word.strip()}")
    return problems


_PREPOSITIONS = ("إلى", "الى", "في", "من", "حتى", "على", "عن", "عند", "بعد", "قبل", "مع", "ب", "ل")
_PRICE_WORDS = re.compile(r"جنيه|دولار|ريال|درهم|دينار|يورو|%|٪")
_BARE_YEAR = re.compile(r"^\s*(?:19|20)\d{2}\s*$")


def today_fits(subject: str, value: str) -> bool:
    """"اليوم" only reads right for a price or rate that is quoted today. Never before a bare year, never right after
    a preposition such as "إلى" ("... يُؤجل إلى اليوم 2027" was an awkward real title)."""
    subject, value = str(subject).strip(), str(value).strip()
    if not subject or _BARE_YEAR.match(value):
        return False
    if subject.split()[-1] in _PREPOSITIONS:
        return False
    return bool(_PRICE_WORDS.search(value)) or subject.startswith("سعر")


def _changed(value, previous) -> bool:
    return bool(previous) and str(value).strip() != str(previous).strip()


def _candidates(pattern: str, subject: str, value: str, previous, other, qualifier: str = ""):
    """Asset first, bank/country next, number last, statement style (no question mark, no date word)."""
    if pattern == "P3" and _changed(value, previous):
        yield "P3", f"{subject} اتحرك: الرقم الجديد {value}"
        yield "P3", f"{subject} اتحرك {value}"
    if pattern == "P2":
        if other:
            label = other[0]
            yield "P2", f"الفرق بين {subject} و{label} بالأرقام"
        yield "P2", f"{subject} بالأرقام {value}"
    if today_fits(subject, value):
        yield "P1", " ".join(x for x in (subject, "اليوم", qualifier, value) if x)
    yield "P1", f"{subject} {value}"


def from_plan(plan, style: str, day: int, previous=None):
    """Title from a story plan (headline_ar = asset + qualifier, key_number_ar = the number), or None.
    None means the caller keeps its own title: missing number, Latin text or any guardrail problem."""
    plan = plan if isinstance(plan, dict) else {}
    subject = str(plan.get("headline_ar") or "").strip()
    value = str(plan.get("key_number_ar") or "").strip()
    if not subject or not value:
        return None
    if subject.endswith(value):
        subject = subject[: -len(value)].rstrip(" :،-")
    head, _, qualifier = subject.partition(" اليوم ")
    if _:
        subject, qualifier = head.strip(), qualifier.strip()
    else:
        qualifier = ""
    try:
        return make_title(pattern_for(style, day), subject, value, previous=previous, qualifier=qualifier)[0]
    except ValueError:
        return None


def make_title(pattern: str, subject: str, value: str, previous=None, other=None, qualifier: str = "") -> tuple[str, str]:
    """Return (title, pattern_actually_used). Falls back P3->P1 when nothing changed, and to a shorter form when
    too long. Raises ValueError if even the shortest P1 form breaks a guardrail (caller keeps its own title)."""
    subject, value = str(subject).strip(), str(value).strip()
    last = []
    for used, title in _candidates(pattern, subject, value, previous, other, qualifier):
        problems = guardrail_problems(title)
        if not problems:
            return title, used
        last = problems
    raise ValueError("; ".join(last))
