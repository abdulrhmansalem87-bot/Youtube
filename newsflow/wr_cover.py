"""WealthRadar cover template (approved Dec 6, 2026).

Fixed composition, top to bottom: the number (hero), one big Arabic word, one small line, and one
element (a gold arrow). Brand bug top-left. No faces, no avatars, no Latin outside the brand bug.
Every value is passed in by the caller; the script invents nothing.

    python3 wr_cover.py --number 174.5235 --word "الدينار الكويتي" \
        --line "سعر البيع الرسمي، 3 ديسمبر" --out cover.png --orientation 16x9
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "cover_config.json"
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
C = CONFIG["colors"]
F = CONFIG["fonts"]


def load_config(path: Path) -> None:
    """Point the template at another cover_config.json (defaults to the one next to this file)."""
    global CONFIG
    CONFIG = json.loads(Path(path).read_text(encoding="utf-8"))


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, max(8, int(size)))


def _rtl(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06ff]", text))


def _width(draw, text, font) -> float:
    kw = {"direction": "rtl", "language": "ar"} if _rtl(text) else {}
    return draw.textlength(text, font=font, **kw)


def _fit(draw, text, path, size, limit, floor=20):
    font = _font(path, size)
    while size > floor and _width(draw, text, font) > limit:
        size -= 4
        font = _font(path, size)
    return font


def _wrap(draw, text, font, limit):
    rows, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if _width(draw, trial, font) <= limit:
            current = trial
        else:
            if current:
                rows.append(current)
            current = word
    if current:
        rows.append(current)
    return rows


def _bug(draw, layout, w, h):
    cfg = layout["bug"]
    font = _font(F["latin"], cfg["font"] * (w / 1280))
    text = CONFIG["brand"]
    pad_x, pad_y = int(font.size * 0.55), int(font.size * 0.35)
    tw = draw.textlength(text, font=font)
    x0 = int(w * cfg["margin_x"])
    y0 = int(h * cfg["top"])
    draw.rectangle([x0, y0, x0 + tw + pad_x * 2, y0 + font.size + pad_y * 2], fill=tuple(C["gold"]))
    draw.text((x0 + pad_x, y0 + pad_y), text, font=font, fill=tuple(C["ink"]))


def _arrow(draw, cfg, w, h):
    gold = tuple(C["gold"])
    ay = int(h * cfg["y"])
    x0 = int(w * cfg["x0"])
    tip = int(w * cfg["tip_x"])
    stroke = int(h * cfg["stroke"])
    half = int(h * cfg["head_half"])
    head_len = int(h * cfg["head_len"])
    margin = CONFIG["rules"]["min_edge_margin_px"]
    # keep the whole element inside the frame with the required margin
    tip = min(tip, w - margin)
    ay = max(half + margin, min(ay, h - half - margin))
    draw.line([(x0, ay), (tip - head_len, ay)], fill=gold, width=stroke)
    draw.polygon([(tip, ay), (tip - head_len, ay - half), (tip - head_len, ay + half)], fill=gold)


def make_cover(number: str, word: str, line: str, out: Path, orientation: str = "16x9") -> Path:
    layout = CONFIG["layouts"][orientation]
    w, h = layout["size"]
    image = Image.new("RGB", (w, h), tuple(C["bg"]))
    draw = ImageDraw.Draw(image)
    margin_x = int(w * layout["margin_x"])

    # 1. the number is the hero
    num_cfg = layout["number"]
    nfont = _fit(draw, number, F["latin"], int(h * num_cfg["max_font"]), int(w * num_cfg["max_width"]))
    draw.text((margin_x, int(h * num_cfg["y"])), number, font=nfont, fill=tuple(C["gold"]), anchor="lm")

    # 2. one big Arabic word
    word_cfg = layout["word"]
    limit = int(w * word_cfg["max_width"])
    wfont = _fit(draw, word, F["arabic"], int(h * word_cfg["max_font"]), limit)
    rows = _wrap(draw, word, wfont, limit)
    max_lines = int(word_cfg.get("max_lines", 1))
    while len(rows) > max_lines and wfont.size > 40:
        wfont = _font(F["arabic"], wfont.size - 4)
        rows = _wrap(draw, word, wfont, limit)
    step = int(wfont.size * 1.28)
    y = int(h * word_cfg["y"])
    for row in rows:
        draw.text((margin_x, y), row, font=wfont, fill=tuple(C["white"]), anchor="lm",
                  direction="rtl", language="ar")
        y += step

    # 3. one small line
    line_cfg = layout["line"]
    lfont = _fit(draw, line, F["arabic"], int(h * line_cfg["max_font"]), int(w * line_cfg["max_width"]))
    draw.text((margin_x, int(h * line_cfg["y"])), line, font=lfont, fill=tuple(C["muted"]), anchor="lm",
              direction="rtl", language="ar")

    # 4. one element: the arrow
    _arrow(draw, layout["arrow"], w, h)
    _bug(draw, layout, w, h)

    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, quality=94)
    return out


def density(path: Path) -> float:
    """Share of pixels that differ from the flat background, in percent (the measure used to pick the template)."""
    full = Image.open(path).convert("RGB")
    im = full.resize((320, max(1, int(320 * full.height / full.width))))
    bg = tuple(C["bg"])
    px = list(im.getdata())
    ink = sum(1 for r, g, b in px if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 36)
    return round(100 * ink / len(px), 1)


def main() -> None:
    ap = argparse.ArgumentParser(description="WealthRadar cover template")
    ap.add_argument("--number", required=True)
    ap.add_argument("--word", required=True)
    ap.add_argument("--line", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--orientation", choices=["16x9", "9x16"], default="16x9")
    ap.add_argument("--config", default=str(CONFIG_PATH), help="path to cover_config.json")
    args = ap.parse_args()
    if Path(args.config) != CONFIG_PATH:
        load_config(Path(args.config))
    out = make_cover(args.number, args.word, args.line, Path(args.out), args.orientation)
    print(f"{out}  density={density(out)}%")


if __name__ == "__main__":
    main()
