"""Scenario-calculator frame for price Shorts (style C): "لو معاك 100 ألف جنيه سنة X" and what each option became
by year Y, as one 1080x1920 ink/gold card. It is an example from historical annual averages, never advice or a
forecast, and says so on screen. Takes the results of wealthradar_audit.calculator.run_scenarios as given (any
objects with name_ar, end_value, real_end_value, status, verified); blocked or unverified results make it refuse.
Additive and not wired into the pipeline.
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

from newsflow import broll
from newsflow.profile import P

W, H = 1080, 1920
WHITE = (255, 255, 255, 255)
MUTED = (186, 196, 208, 255)
GRID = (40, 56, 76, 255)
EXAMPLE_AR = "مثال تاريخي"
DISCLAIMER_AR = "ليست نصيحة استثمارية"


def amount_ar(value: float) -> str:
    """100000 -> "100 ألف", 1500000 -> "1.5 مليون", 4500 -> "4,500" (Latin digits, brand face friendly)."""
    value = float(value)
    if value >= 1_000_000:
        n = value / 1_000_000
        return f"{n:g} مليون"
    if value >= 10_000:
        return f"{value / 1000:g} ألف"
    return f"{value:,.0f}"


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


def make_scenario_card(results, amount: float, start_year: int, end_year: int, source: str, caveat: str,
                       out: Path, size: tuple[int, int] = (W, H)) -> Path:
    _arabic_only(source, caveat, *[r.name_ar for r in results])
    ok = [r for r in results if getattr(r, "status", "ok") == "ok" and getattr(r, "verified", True)
          and r.end_value is not None]
    if len(ok) != len(list(results)) or len(ok) < 2:
        raise ValueError("every scenario must be ok and verified before it can be drawn")
    ok.sort(key=lambda r: r.end_value, reverse=True)
    w, h = size
    base = Image.new("RGBA", (w, h), broll.INK + (255,))
    d = ImageDraw.Draw(base)
    margin = int(w * 0.07)
    avail = w - margin * 2
    # headline: the example question, then the example tag
    head = f"لو معاك {amount_ar(amount)} جنيه سنة {start_year}"
    hfont = _fit(d, head, int(h * 0.058), 40, avail, heavy=True)
    d.text((w // 2, int(h * 0.15)), head, font=hfont, fill=broll.GOLD, anchor="mm", direction="rtl", language="ar")
    sub = f"بقت كام في {end_year}؟"
    sfont = _fit(d, sub, int(h * 0.05), 36, avail, heavy=True)
    d.text((w // 2, int(h * 0.205)), sub, font=sfont, fill=WHITE, anchor="mm", direction="rtl", language="ar")
    tag = f"{EXAMPLE_AR} | {DISCLAIMER_AR}"
    d.text((w // 2, int(h * 0.255)), tag, font=_fit(d, tag, int(h * 0.026), 22, avail), fill=MUTED, anchor="mm", direction="rtl", language="ar")
    # rows: bar proportional to the end value, name on the right, value in gold, real value muted
    top, row_h = int(h * 0.31), int(h * 0.138)
    top_value = max(r.end_value for r in ok)
    for i, r in enumerate(ok):
        y = top + i * row_h
        d.line((margin, y, w - margin, y), fill=GRID, width=3)
        nfont = _fit(d, r.name_ar, int(h * 0.043), 30, int(avail * 0.4), heavy=True)
        d.text((w - margin, y + int(row_h * 0.30)), r.name_ar, font=nfont, fill=WHITE, anchor="rm", direction="rtl", language="ar")
        vfont = broll._brand_font(int(h * 0.05), True)
        d.text((margin, y + int(row_h * 0.30)), f"{r.end_value:,.0f}", font=vfont, fill=broll.GOLD, anchor="lm")
        if r.real_end_value is not None:
            real = f"بعد التضخم: {r.real_end_value:,.0f}"
            rfont = _fit(d, real, int(h * 0.028), 22, avail * 0.7, bold=False)
            d.text((margin, y + int(row_h * 0.62)), real, font=rfont, fill=MUTED, anchor="lm", direction="rtl", language="ar")
        bar_w = max(8, int(avail * r.end_value / top_value))
        by = y + int(row_h * 0.80)
        d.rectangle((w - margin - bar_w, by, w - margin, by + int(row_h * 0.09)), fill=broll.GOLD)
    # footer: caveat and source
    foot_y = top + len(ok) * row_h + int(h * 0.02)
    cfont = _fit(d, caveat, int(h * 0.025), 20, avail, bold=False)
    d.text((w - margin, foot_y), caveat, font=cfont, fill=MUTED, anchor="ra", direction="rtl", language="ar")
    sfont2 = _fit(d, source, int(h * 0.025), 20, avail)
    d.text((w - margin, int(h * 0.955)), source, font=sfont2, fill=MUTED, anchor="rm", direction="rtl", language="ar")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    broll._corner_tag(layer, ImageDraw.Draw(layer), P["brand"], broll._brand_font(max(28, w // 36), True), "left",
                      {"margin": 0, "top": int(h * 0.05), "small": max(28, w // 36)}, solid=True)
    base.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=92)
    return out
