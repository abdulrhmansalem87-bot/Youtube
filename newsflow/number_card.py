"""Number-first card for price Shorts (style A). One full-screen 1080x1920 frame meant for second 0:
a giant number, a one-line label, 2-3 supporting numbers, a source line and a date stamp. High-contrast gold and
white on ink so it reads muted and at thumbnail size. Pure rendering: every value is passed in by the caller from
sourced data; this module invents nothing and is not wired into the pipeline.
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

from newsflow import broll
from newsflow.profile import P

W, H = 1080, 1920
WHITE = (255, 255, 255, 255)
MUTED = (186, 196, 208, 255)  # secondary text, still above 7:1 on ink


def _fit_font(draw, text, size, floor, avail, heavy=False):
    make = (lambda s: broll._heavy_font(s, text)) if heavy else (lambda s: broll._brand_font(s, True))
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


def make_number_card(number: str, label: str, supports, source: str, date_text: str, out: Path,
                     size: tuple[int, int] = (W, H)) -> Path:
    """supports: up to 3 (label, value) pairs. source: e.g. "المصدر: البنك المركزي المصري". date_text: e.g. "٢ ديسمبر 2026"."""
    _arabic_only(label, source, date_text, *[x for pair in list(supports or [])[:3] for x in pair])
    w, h = size
    number = broll.clean_visual_text(number)[:12]
    label = broll.clean_visual_text(label)[:40]
    base = Image.new("RGBA", (w, h), broll.INK + (255,))
    draw = ImageDraw.Draw(base)
    margin = int(w * 0.07)
    avail = w - margin * 2
    # giant number (as large as the width allows, Latin digits in the brand face)
    n_size = int(h * 0.26)
    nfont = broll._brand_font(n_size, True)
    while n_size > 120 and draw.textlength(number, font=nfont) > avail:
        n_size -= 8
        nfont = broll._brand_font(n_size, True)
    cy = int(h * 0.30)
    draw.text((w // 2, cy), number, font=nfont, fill=broll.GOLD, anchor="mm")
    # one-line label under it
    lfont = _fit_font(draw, label, int(h * 0.062), 44, avail, heavy=True)
    ly = cy + int(n_size * 0.62) + int(h * 0.03)
    draw.text((w // 2, ly), label, font=lfont, fill=WHITE, anchor="ma", direction="rtl", language="ar")
    bottom = draw.textbbox((w // 2, ly), label, font=lfont, anchor="ma", direction="rtl", language="ar")[3]
    rule = bottom + int(h * 0.025)
    draw.rectangle((w // 2 - int(w * 0.13), rule, w // 2 + int(w * 0.13), rule + max(6, h // 240)), fill=broll.GOLD)
    # supporting numbers: label right, value left, thin dividers
    rows = [(broll.clean_visual_text(a)[:26], broll.clean_visual_text(b)[:14]) for a, b in list(supports or [])[:3]]
    y = rule + int(h * 0.07)
    step = int(h * 0.105)
    for name, value in rows:
        vfont = broll._brand_font(int(h * 0.05), True)
        nfont2 = _fit_font(draw, name, int(h * 0.04), 30, int(avail * 0.62))
        draw.text((margin, y), value, font=vfont, fill=broll.GOLD, anchor="lm")
        draw.text((w - margin, y), name, font=nfont2, fill=WHITE, anchor="rm", direction="rtl", language="ar")
        draw.line((margin, y + step // 2, w - margin, y + step // 2), fill=broll.INK[:3] + (255,) if False else (40, 56, 76, 255), width=3)
        y += step
    # footer: source line and date stamp, then the brand bug on top
    sfont = _fit_font(draw, source, int(h * 0.027), 24, avail)
    draw.text((w - margin, int(h * 0.915)), source, font=sfont, fill=MUTED, anchor="rm", direction="rtl", language="ar")
    dfont = _fit_font(draw, date_text, int(h * 0.027), 24, avail)
    draw.text((w - margin, int(h * 0.955)), date_text, font=dfont, fill=MUTED, anchor="rm", direction="rtl", language="ar")
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    broll._corner_tag(layer, ldraw, P["brand"], broll._brand_font(max(28, w // 36), True), "left",
                      {"margin": 0, "top": int(h * 0.05), "small": max(28, w // 36)}, solid=True)
    base.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=92)
    return out
