"""Title patterns for the A/B/C format test (approved via the main agent, 2026-12-02). Pure functions, no network.

P1 control   "<item> اليوم <number>"
P2 curiosity "<item> <number> و<other item> <number>: كام الفرق؟"  (or a how-much question with the number)
P3 alert     "<item> اتحرك النهارده: الرقم الجديد <number>"  only when the value changed vs the previous sourced
             value, otherwise it falls back to P1.
Every title is <= 55 chars, carries the number, and passes the banned-wording guardrail. The values come from the
caller (sourced live data); nothing here invents a number.
"""
from __future__ import annotations

import re

TITLE_LIMIT = 55
BANNED = ("اشتري", "اشتر ", "متشتريش", "لا تشتري", "قبل ما تفوتك", "قبل أن تفوتك", "فرصة", "خطر", "وقف فورا", "وقف فورًا", "إياك")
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
    if not _DIGIT.search(title):
        problems.append("no number in the title")
    for word in BANNED:
        if word in title:
            problems.append(f"banned wording: {word.strip()}")
    return problems


def _changed(value, previous) -> bool:
    return bool(previous) and str(value).strip() != str(previous).strip()


def _candidates(pattern: str, subject: str, value: str, previous, other):
    if pattern == "P3" and _changed(value, previous):
        yield "P3", f"{subject} اتحرك النهارده: الرقم الجديد {value}"
        yield "P3", f"{subject} اتحرك: الرقم الجديد {value}"
    if pattern == "P2":
        if other:
            label, other_value = other
            yield "P2", f"{subject} {value} و{label} {other_value}: كام الفرق؟"
            yield "P2", f"{subject} {value} و{label} {other_value}: الفرق كام؟"
        else:
            yield "P2", f"كام {subject} النهارده؟ الرقم {value}"
    yield "P1", f"{subject} اليوم {value}"
    yield "P1", f"{subject} {value}"


def make_title(pattern: str, subject: str, value: str, previous=None, other=None) -> tuple[str, str]:
    """Return (title, pattern_actually_used). Falls back P3->P1 when nothing changed, and to a shorter form when
    too long. Raises ValueError if even the shortest P1 form breaks a guardrail (caller keeps its own title)."""
    subject, value = str(subject).strip(), str(value).strip()
    last = []
    for used, title in _candidates(pattern, subject, value, previous, other):
        problems = guardrail_problems(title)
        if not problems:
            return title, used
        last = problems
    raise ValueError("; ".join(last))
