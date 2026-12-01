"""Parse Arabic-text RSS dates such as 'الثلاثاء، 01 ديسمبر 2026 09:30 م' (Youm7 publishes these).

feedparser leaves published_parsed empty for them, so the story got timestamp 0 and always ranked last.
Returns a UTC epoch float, or 0 when the text is not a recognisable Arabic date.
"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5, "يونيو": 6, "يونية": 6,
    "يوليو": 7, "يولية": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_PATTERN = re.compile(r"(\d{1,2})\s+(\S+)\s+(\d{4})(?:\s+(\d{1,2}):(\d{2}))?\s*([صم])?")


def parse_arabic_date(text: str, tz: str = "Africa/Cairo") -> float:
    value = str(text or "").translate(_DIGITS)
    match = _PATTERN.search(value)
    if not match:
        return 0
    day, month_name, year, hour, minute, meridiem = match.groups()
    month = _MONTHS.get(month_name)
    if not month:
        return 0
    h, m = int(hour or 0), int(minute or 0)
    if meridiem == "م" and h < 12:
        h += 12
    elif meridiem == "ص" and h == 12:
        h = 0
    try:
        return datetime(int(year), month, int(day), h, m, tzinfo=ZoneInfo(tz)).timestamp()
    except (ValueError, KeyError):
        return 0
