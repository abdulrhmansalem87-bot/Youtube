"""Broadcast-style 1280x720 thumbnail: tight-cropped footage frame, solid gold headline strap in a heavy face,
solid gold channel bug, optional stat chip. Built from a frame of the already-rendered video, so it costs nothing."""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from newsflow import broll
from newsflow.profile import P

W, H = 1280, 720


def extract_frame(video: Path, seconds: float = 1.2) -> Image.Image:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg مطلوب لاستخراج لقطة الصورة المصغرة.")
    with tempfile.TemporaryDirectory(prefix="wr-thumb-") as directory:
        frame = Path(directory) / "frame.png"
        subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{seconds}", "-i", str(video), "-frames:v", "1", str(frame)],
                       check=True, timeout=60)
        return Image.open(frame).convert("RGB").copy()


def _cover(image: Image.Image) -> Image.Image:
    """Fill 1280x720 with a slight punch-in (tight crop is the broadcast thumbnail convention)."""
    scale = max(W / image.width, H / image.height) * 1.08
    resized = image.resize((int(image.width * scale), int(image.height * scale)), Image.LANCZOS)
    left, top = (resized.width - W) // 2, (resized.height - H) // 2
    return resized.crop((left, top, left + W, top + H))


def make_thumbnail(frame: Image.Image, headline: str, out: Path, key_number: str = "") -> Path:
    headline = broll.clean_visual_text(headline)[:70]
    base = _cover(frame).convert("RGBA")
    grid = broll._layout(W, H)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    margin = int(W * 0.05)
    size = 62
    font = broll._heavy_font(size, headline)
    rows = broll._wrap(draw, headline, font, W - margin * 2)
    while len(rows) > 2 and size > 44:
        size -= 4
        font = broll._heavy_font(size, headline)
        rows = broll._wrap(draw, headline, font, W - margin * 2)
    rows = rows[:2]
    step, pad = int(size * 1.4), int(size * 0.4)
    strap_h = step * len(rows) + pad * 2
    top = int(H * 0.90) - strap_h
    broll._band(layer, top - int(H * 0.04), {**grid, "fade": int(H * 0.2), "gap": int(H * 0.04)})
    layer.alpha_composite(Image.new("RGBA", (W, strap_h), broll.GOLD), (0, top))
    y = top + pad
    for row in rows:
        draw.text((W - margin, y), row, font=font, fill=broll.INK + (255,), anchor="ra", direction="rtl", language="ar")
        y += step
    broll._corner_tag(layer, draw, P["brand"], broll._brand_font(30, True), "left", {**grid, "margin": 0, "top": 28, "small": 30}, solid=True)
    number = broll.clean_visual_text(key_number)[:14]
    if number:
        broll._corner_tag(layer, draw, number, broll._brand_font(44, True), "right", {**grid, "margin": 0, "top": 28, "small": 36})
    base.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=92)
    return out


# --- Price-Short template -------------------------------------------------------------------------------------
# One big number, one short word, high contrast, readable at feed-thumbnail size (about 160 px wide).
SHORT_W, SHORT_H = 1080, 1920


def contrast_ratio(a: tuple, b: tuple) -> float:
    """WCAG contrast ratio between two RGB colours (>= 4.5 is readable, >= 7 is strong)."""
    def lum(c):
        vals = []
        for v in c[:3]:
            v = v / 255
            vals.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def make_price_thumbnail(number: str, word: str, out: Path, frame: Image.Image | None = None,
                         size: tuple[int, int] = (SHORT_W, SHORT_H)) -> Path:
    """Ink background (or a heavily darkened footage frame), the number as large as fits in gold, one short
    Arabic word in white under it, brand bug on top. Text never sits on raw footage."""
    w, h = size
    number = broll.clean_visual_text(number)[:10]
    word = broll.clean_visual_text(word)[:14]
    if frame is not None:
        scale = max(w / frame.width, h / frame.height)
        fr = frame.convert("RGB").resize((int(frame.width * scale) + 1, int(frame.height * scale) + 1), Image.LANCZOS)
        left, top = (fr.width - w) // 2, (fr.height - h) // 2
        base = fr.crop((left, top, left + w, top + h)).convert("RGBA")
        base.alpha_composite(Image.new("RGBA", (w, h), broll.INK + (205,)))  # dark scrim keeps contrast >= 7
    else:
        base = Image.new("RGBA", (w, h), broll.INK + (255,))
    draw = ImageDraw.Draw(base)
    margin = int(w * 0.06)
    avail = w - margin * 2
    # the number: grow the font until the text fills the width (capped by height), Latin digits in the brand face
    n_size = int(h * 0.30)
    font = broll._brand_font(n_size, True)
    while n_size > 80 and draw.textlength(number, font=font) > avail:
        n_size -= 8
        font = broll._brand_font(n_size, True)
    cy = int(h * 0.47)
    draw.text((w // 2, cy), number, font=font, fill=broll.GOLD, anchor="mm")
    # the word: white, heavy Arabic face, one line
    w_size = int(h * 0.085)
    wfont = broll._heavy_font(w_size, word)
    while w_size > 40 and draw.textlength(word, font=wfont, direction="rtl", language="ar") > avail:
        w_size -= 4
        wfont = broll._heavy_font(w_size, word)
    wy = cy + int(n_size * 0.62) + int(h * 0.05)
    draw.text((w // 2, wy), word, font=wfont, fill=(255, 255, 255, 255), anchor="ma", direction="rtl", language="ar")
    # gold rule under the word, brand bug on top
    word_bottom = draw.textbbox((w // 2, wy), word, font=wfont, anchor="ma", direction="rtl", language="ar")[3]
    rule_y = word_bottom + int(h * 0.02)
    draw.rectangle((w // 2 - int(w * 0.12), rule_y, w // 2 + int(w * 0.12), rule_y + max(6, h // 240)), fill=broll.GOLD)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)
    broll._corner_tag(layer, ldraw, P["brand"], broll._brand_font(max(28, w // 36), True), "left",
                      {"margin": 0, "top": int(h * 0.05), "small": max(28, w // 36)}, solid=True)
    base.alpha_composite(layer)
    out.parent.mkdir(parents=True, exist_ok=True)
    base.convert("RGB").save(out, quality=92)
    return out
