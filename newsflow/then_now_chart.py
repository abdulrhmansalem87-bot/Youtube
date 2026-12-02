"""Then-vs-now chart for price Shorts (style B): a vertical 1080x1920 line chart of one sourced series, the %
change as the giant number, first and last values labelled, source line and date stamp. Ink and gold, large type.
Additive and not wired into the pipeline. Values come only from the caller: `monthly_points` reads dated daily
snapshots of the free currency-api (the same source predictions.py uses); annual series come from
wealthradar_audit.data. No inflation line until a monthly CPI source is verified.
"""
from __future__ import annotations

import calendar
import re
from datetime import date
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw

from newsflow import broll, predictions
from newsflow.profile import P

W, H = 1080, 1920
WHITE = (255, 255, 255, 255)
MUTED = (186, 196, 208, 255)
GRID = (40, 56, 76, 255)
MONTHS_AR = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")


def month_dates(end: date, count: int = 12) -> list[date]:
    """`count` dates, one per month, same day-of-month as `end` (clamped), oldest first, ending on `end`."""
    out = []
    for back in range(count - 1, -1, -1):
        month_index = end.year * 12 + (end.month - 1) - back
        year, month = divmod(month_index, 12)
        month += 1
        out.append(date(year, month, min(end.day, calendar.monthrange(year, month)[1])))
    return out


def monthly_points(asset: str, end: date, count: int = 12,
                   getter: Callable[[str], dict] = predictions._get_json) -> list[tuple[date, float]]:
    """(date, value) per month from dated snapshots (asset: usd_egp or gold_usd_oz). A month whose snapshot can
    not be read is skipped, never filled; the caller decides if enough points remain (>= 6 recommended)."""
    points = []
    for day in month_dates(end, count):
        try:
            points.append((day, predictions.fetch_actual(asset, day.isoformat(), getter)))
        except Exception:  # noqa: BLE001
            continue
    return points


def pct_change(first: float, last: float) -> float:
    if not first:
        raise ValueError("first value is zero")
    return (last - first) / first * 100.0


def _fit(draw, text, size, floor, avail, bold=True, heavy=False):
    make = (lambda s: broll._heavy_font(s, text)) if heavy else (lambda s: broll._brand_font(s, bold))
    font = make(size)
    while size > floor and draw.textlength(text, font=font, direction="rtl", language="ar") > avail:
        size -= 4
        font = make(size)
    return font


def _arabic_only(*texts) -> None:
    """On-screen text rule: no Latin script except the WealthRadar badge (drawn separately)."""
    for text in texts:
        if re.search(r"[A-Za-z]", str(text or "")):
            raise ValueError("on-screen text must be Arabic only (no Latin letters): " + str(text)[:40])


def make_then_now_chart(points, label: str, unit: str, source: str, date_text: str, out: Path,
                        size: tuple[int, int] = (W, H), decimals: int = 2) -> Path:
    """points: [(date, value)] oldest first, at least 2. label: e.g. "الدولار مقابل الجنيه". unit: e.g. "جنيه"."""
    if len(points) < 2:
        raise ValueError("need at least two points")
    _arabic_only(label, unit, source, date_text)
    w, h = size
    dates = [p[0] for p in points]
    values = [float(p[1]) for p in points]
    change = pct_change(values[0], values[-1])
    base = Image.new("RGBA", (w, h), broll.INK + (255,))
    d = ImageDraw.Draw(base)
    margin = int(w * 0.07)
    avail = w - margin * 2
    number = f"{'+' if change >= 0 else '-'}{abs(change):.1f}%"
    n_size = int(h * 0.17)
    nfont = broll._brand_font(n_size, True)
    while n_size > 100 and d.textlength(number, font=nfont) > avail:
        n_size -= 8
        nfont = broll._brand_font(n_size, True)
    cy = int(h * 0.22)
    d.text((w // 2, cy), number, font=nfont, fill=broll.GOLD, anchor="mm")
    span_text = f"{label} خلال {len(points) - 1} شهر" if len(points) > 2 else label
    lfont = _fit(d, span_text, int(h * 0.05), 36, avail, heavy=True)
    ly = cy + int(n_size * 0.62) + int(h * 0.02)
    d.text((w // 2, ly), span_text, font=lfont, fill=WHITE, anchor="ma", direction="rtl", language="ar")
    left, right = margin + int(w * 0.02), w - margin - int(w * 0.02)
    top, bottom = int(h * 0.42), int(h * 0.76)
    vmin, vmax = min(values), max(values)
    pad = (vmax - vmin) * 0.12 or abs(vmax) * 0.05 or 1.0
    lo, hi = vmin - pad, vmax + pad

    def xy(i, v):
        return (left + (right - left) * i / (len(values) - 1), bottom - (bottom - top) * (v - lo) / (hi - lo))

    for k in range(4):
        gy = top + (bottom - top) * k / 3
        d.line((left, gy, right, gy), fill=GRID, width=3)
    pts = [xy(i, v) for i, v in enumerate(values)]
    d.line(pts, fill=broll.GOLD, width=12, joint="curve")
    for i in (0, len(pts) - 1):
        x, y = pts[i]
        d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=broll.GOLD)
    vfont = broll._brand_font(int(h * 0.046), True)
    fmt = lambda v: f"{v:,.{decimals}f}"
    (x0, y0) = pts[0]
    y1 = pts[-1][1]
    # put each end label on the side of its dot that the line is not on (below when the neighbour is higher)
    below0 = pts[1][1] < y0
    below1 = pts[-2][1] < y1
    for (px, py), val, below, anchor in ((pts[0], values[0], below0, "l"), (pts[-1], values[-1], below1, "r")):
        ty = py + 44 if below else py - 44
        anc = anchor + ("t" if below else "b")
        box = d.textbbox((px, ty), fmt(val), font=vfont, anchor=anc)
        d.rectangle((box[0] - 10, box[1] - 6, box[2] + 10, box[3] + 6), fill=broll.INK + (255,))  # keeps the label clear of the line
        d.text((px, ty), fmt(val), font=vfont, fill=WHITE, anchor=anc)
    afont = broll._brand_font(int(h * 0.034), False)
    first_lab = f"{MONTHS_AR[dates[0].month - 1]} {dates[0].year}"
    last_lab = f"{MONTHS_AR[dates[-1].month - 1]} {dates[-1].year}"
    d.text((left, bottom + int(h * 0.025)), first_lab, font=afont, fill=MUTED, anchor="la", direction="rtl", language="ar")
    d.text((right, bottom + int(h * 0.025)), last_lab, font=afont, fill=MUTED, anchor="ra", direction="rtl", language="ar")
    unit_font = _fit(d, unit, int(h * 0.034), 24, avail, bold=False)
    d.text((w // 2, bottom + int(h * 0.075)), f"القيمة بـ{unit}", font=unit_font, fill=MUTED, anchor="ma", direction="rtl", language="ar")
    sfont = _fit(d, source, int(h * 0.027), 24, avail)
    d.text((w - margin, int(h * 0.915)), source, font=sfont, fill=MUTED, anchor="rm", direction="rtl", language="ar")
    dfont = _fit(d, date_text, int(h * 0.027), 24, avail)
    d.text((w - margin, int(h * 0.955)), date_text, font=dfont, fill=MUTED, anchor="rm", direction="rtl", language="ar")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    broll._corner_tag(layer, ImageDraw.Draw(layer), P["brand"], broll._brand_font(max(28, w // 36), True), "left",
                      {"margin": 0, "top": int(h * 0.05), "small": max(28, w // 36)}, solid=True)
    base.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=92)
    return out
