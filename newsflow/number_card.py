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


def card_source_line(story: dict, label: str = "") -> str:
    """Arabic source line for the card. A price card names the source the plan verified (attribution_source, e.g. the
    bank or central bank) and never falls back to a news agency; without one it points to the description."""
    from newsflow import format_log
    from newsflow.scriptwriter import PUBLISHER_ALIASES, publisher_name
    src = story.get("attribution_source") if story.get("fact_check_status") in ("supported_single_source", "supported_live_data") else None
    name = str(src.get("name") or "").strip() if isinstance(src, dict) else ""
    name = PUBLISHER_ALIASES.get(name, name)
    if not name and format_log.classify_topic(label) != "price" and story.get("source"):
        name = publisher_name(story)
    return "المصدر في وصف الفيديو" if not name or re.search(r"[A-Za-z]", name) else f"المصدر: {name}"


def apply_frame0(video: Path, story: dict, seconds: float = 2.0) -> bool:
    """Show the number card over the first `seconds` of a rendered Short (frame 0 = the number), in place.
    Audio and length are untouched. Fail-open: returns False and leaves the video as it was when the plan has no
    number, a text is not Arabic, or ffmpeg fails. Nothing is invented: number and label come from the plan."""
    import os
    import shutil
    import subprocess
    import tempfile
    plan = story.get("plan") if isinstance(story.get("plan"), dict) else {}
    number = str(plan.get("key_number_ar") or "").strip()
    label = str(plan.get("headline_ar") or "").strip()
    ffmpeg = shutil.which("ffmpeg")
    if not number or not label or not ffmpeg:
        return False
    if label.endswith(number):
        label = label[: -len(number)].rstrip(" :،-")
    source = card_source_line(story, label)
    video = Path(video)
    with tempfile.TemporaryDirectory(prefix="wr-card0-") as temp:
        png, out = Path(temp) / "card.png", Path(temp) / "out.mp4"
        try:
            make_number_card(number, label, [], source, "", png)
            subprocess.run(
                [ffmpeg, "-y", "-i", str(video), "-loop", "1", "-i", str(png), "-filter_complex",
                 f"[0:v][1:v]overlay=0:0:enable='lte(t,{seconds:.2f})':shortest=1[v]", "-map", "[v]", "-map", "0:a?",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy",
                 "-movflags", "+faststart", str(out)], check=True, capture_output=True)
        except (ValueError, subprocess.CalledProcessError, OSError):
            return False
        os.replace(out, video)
    return True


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
    number = broll.clean_visual_text(number)
    unit = ""
    label = broll.clean_visual_text(label)[:40]
    base = Image.new("RGBA", (w, h), broll.INK + (255,))
    draw = ImageDraw.Draw(base)
    margin = int(w * 0.07)
    avail = w - margin * 2
    # giant number (as large as the width allows, Latin digits in the brand face)
    n_size = int(h * 0.26)
    nfont = broll._brand_font(n_size, True)
    split = re.match(r"^(\S*\d\S*)\s+([\u0600-\u06FF].*)$", number)
    floor = 200 if split else 120
    while n_size > floor and draw.textlength(number, font=nfont) > avail:
        n_size -= 8
        nfont = broll._brand_font(n_size, True)
    extra = 0
    if split and draw.textlength(number, font=nfont) > avail:
        # Long unit ("17 مليار دولار"): the figure stays giant, the unit goes on its own line, whole, never cut.
        number, unit = split.group(1), split.group(2)
        n_size = int(h * 0.26)
        nfont = broll._brand_font(n_size, True)
        while n_size > 120 and draw.textlength(number, font=nfont) > avail:
            n_size -= 8
            nfont = broll._brand_font(n_size, True)
    cy = int(h * 0.30)
    if re.search(r"[\u0600-\u06FF]", number):
        # Arabic phrase card (evergreen): right-to-left shaping, wrapped to the width, never cut at the edges.
        a_size = int(h * 0.085)
        while True:
            afont = broll._heavy_font(a_size, number)
            lines = broll._wrap(draw, number, afont, avail)
            if (len(lines) <= 3 and all(draw.textlength(l, font=afont, direction="rtl", language="ar") <= avail for l in lines)) or a_size <= 72:
                break
            a_size -= 6
        gap = int(a_size * 0.2)
        total = len(lines) * a_size + (len(lines) - 1) * gap
        top = cy - total // 2
        for i, line in enumerate(lines):
            draw.text((w // 2, top + i * (a_size + gap)), line, font=afont, fill=broll.GOLD, anchor="ma", direction="rtl", language="ar")
        n_size = int((total / 2 + int(h * 0.02)) / 0.62)  # the label below keeps its spacing from the block
    else:
        draw.text((w // 2, cy), number, font=nfont, fill=broll.GOLD, anchor="mm")
    if unit:
        ufont = _fit_font(draw, unit, int(h * 0.07), 40, avail, heavy=True)
        uy = cy + int(n_size * 0.55)
        draw.text((w // 2, uy), unit, font=ufont, fill=broll.GOLD, anchor="ma", direction="rtl", language="ar")
        extra = draw.textbbox((w // 2, uy), unit, font=ufont, anchor="ma", direction="rtl", language="ar")[3] - uy + int(h * 0.015)
    # one-line label under it
    lfont = _fit_font(draw, label, int(h * 0.062), 44, avail, heavy=True)
    ly = cy + int(n_size * 0.62) + int(h * 0.03) + extra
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
