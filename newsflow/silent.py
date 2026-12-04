"""Silent product/lifestyle Shorts for the نجوم lane (@nojoomstudio).

Built against docs/NOJOOM_LANE_SPEC.md (v2). The rules that shape this module:

- no voice, no dialect, soft licensed music or nothing;
- the first two seconds carry a large on-screen hook, at most four words;
- every video ends with a disclaimer card (last 1.5 s) and a source line "المصدر: <name>";
- text stays inside the Shorts safe area (x 90-990, y 220-1500); the hook is at least 110 px
  tall, card text 64 px, the disclaimer 56 px, the source line 48 px;
- stock footage is allowed only with a logged license, scenery or generic objects, and never on
  its own: every video carries an original animated layer (the gold star and the cards);
- lanes 1, 4 and 7 are animation only (real products as animated cards, never photos);
- nothing invents a fact: the caller passes the one named source and the single fact or price.

The brand pass (cover art, final palette) is still being written, so the palettes here are the
lane colours from the spec, not a finished design system.
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

SIZE = (1080, 1920)
FPS = 30
FRAME_RATE = 15  # the animated background is drawn at 15 fps and lifted to 30 by ffmpeg
MAX_CARDS = 3
MAX_WORDS = 4
HOOK_MIN_SECONDS = 2.0
DISCLAIMER_SECONDS = 1.5
SOURCE_SECONDS = 1.0
LOOP_TAIL_SECONDS = 0.5
SHOT_MAX_SECONDS = 4.5
SILENT_MIN_SECONDS = 6.0
DEFAULT_MAX_SECONDS = 15.0
STEP_MAX_SECONDS = 18.0

SAFE = {"x0": 90, "x1": 990, "y0": 220, "y1": 1500}
HOOK_PX = 110
CARD_PX = 64
DISCLAIMER_PX = 56
SOURCE_PX = 48

GOLD = (233, 190, 88)
INK = (10, 12, 22)
WHITE = (255, 255, 255)
CHANNEL_TAG = "#Shorts"
BRAND = "نجوم"

LATIN = re.compile(r"[A-Za-z]")
VERDICT_WORDS = ("الأفضل", "أفضل", "مضمون", "يعالج", "يشفي", "الوحيد", "أرخص", "أقوى")

LANES = {
    "lowest-price": {
        "number": 1,
        "name": "أقل سعر",
        "palette": {"bg": (58, 14, 10), "accent": (244, 84, 32), "tag": (255, 200, 20)},
        "format": "old price struck out, new official price appears, one product, one number",
        "hook": "انخفض السعر",
        "footage": "A",
        "disclaimer": "الأسعار تتغير؛ تحقق من صفحة البائع.",
        "max_seconds": DEFAULT_MAX_SECONDS,
        "hashtags": ["#أسعار", "#توفير", "#مشتريات"],
    },
    "gift-10s": {
        "number": 2,
        "name": "هدية في عشر ثوان",
        "palette": {"bg": (52, 12, 76), "accent": (222, 62, 176), "tag": (255, 180, 226)},
        "format": "on-screen countdown ten to zero, one gift pick under a stated budget",
        "hook": "هدية في عشر ثوان",
        "footage": "A+B",
        "disclaimer": "الاقتراح للإلهام وليس توصية شراء.",
        "max_seconds": DEFAULT_MAX_SECONDS,
        "hashtags": ["#هدايا", "#أفكار_هدايا", "#مناسبات"],
    },
    "quiet-home": {
        "number": 3,
        "name": "بيت هادئ",
        "palette": {"bg": (8, 54, 62), "accent": (40, 206, 184), "tag": (255, 210, 150)},
        "format": "calm macro loop, one sentence per shot, calmest close-up first",
        "hook": "هدوء البيت",
        "footage": "B+A",
        "disclaimer": "للاسترخاء فقط، وليس بديلا عن نصيحة مختص.",
        "max_seconds": DEFAULT_MAX_SECONDS,
        "hashtags": ["#بيت_هادئ", "#أجواء", "#ديكور"],
    },
    "care-routine": {
        "number": 4,
        "name": "روتين العناية",
        "palette": {"bg": (86, 20, 40), "accent": (255, 110, 132), "tag": (150, 226, 255)},
        "format": "numbered one two three steps, order only, no result claims",
        "hook": "ثلاث خطوات فقط",
        "footage": "A",
        "disclaimer": "معلومات عامة وليست نصيحة طبية.",
        "max_seconds": STEP_MAX_SECONDS,
        "hashtags": ["#العناية_بالبشرة", "#روتين", "#نصائح"],
    },
    "mens-style": {
        "number": 5,
        "name": "أناقة الرجل",
        "palette": {"bg": (26, 24, 20), "accent": (214, 172, 92), "tag": (245, 245, 245)},
        "format": "one detail per Short, this-versus-that cards",
        "hook": "تفصيل يغيّر الإطلالة",
        "footage": "A+B",
        "disclaimer": "الذوق شخصي؛ الاقتراح عام.",
        "max_seconds": DEFAULT_MAX_SECONDS,
        "hashtags": ["#أناقة", "#ستايل_رجالي", "#تفاصيل"],
    },
    "outdoor": {
        "number": 6,
        "name": "خارج المنزل",
        "palette": {"bg": (10, 44, 92), "accent": (74, 168, 255), "tag": (255, 176, 92)},
        "format": "one place or gear fact in one scene, one figure with its source",
        "hook": "",
        "footage": "B+A",
        "disclaimer": "تحقق من الظروف وقواعد السلامة قبل السفر.",
        "max_seconds": DEFAULT_MAX_SECONDS,
        "hashtags": ["#خارج_المنزل", "#طبيعة", "#رحلة"],
    },
    "new-arrival": {
        "number": 7,
        "name": "وصل حديثا",
        "palette": {"bg": (8, 34, 84), "accent": (36, 216, 226), "tag": (255, 255, 255)},
        "format": "three spec cards from the maker page, no verdict",
        "hook": "وصل حديثا",
        "footage": "A",
        "disclaimer": "المواصفات من صفحة الصانع وقد تختلف حسب السوق.",
        "max_seconds": STEP_MAX_SECONDS,
        "hashtags": ["#جديد", "#وصل_حديثا", "#منتجات"],
    },
}

LANE_ORDER = ["lowest-price", "gift-10s", "quiet-home", "care-routine", "mens-style", "outdoor", "new-arrival"]


def lane_config(lane: str) -> dict:
    try:
        return LANES[lane]
    except KeyError:
        raise RuntimeError(f"لين غير معروف: {lane}") from None


def card_words(text: str) -> list[str]:
    return [word for word in re.split(r"\s+", str(text or "").strip()) if word]


def _check_no_verdict(text: str) -> None:
    for word in VERDICT_WORDS:
        if word in text:
            raise RuntimeError(f"حكم أو وعد غير مسموح في النص: {word}")


def validate_card_text(text: str, lane: str = "", max_words: int = MAX_WORDS) -> str:
    value = str(text or "").strip()
    if not value:
        raise RuntimeError("نص الكارت فارغ؛ أوقفنا الإنتاج.")
    if LATIN.search(value):
        raise RuntimeError(f"نص لاتيني على الشاشة غير مسموح: {value}")
    if len(card_words(value)) > max_words:
        raise RuntimeError(f"كارت بأكثر من {max_words} كلمات: {value}")
    _check_no_verdict(value)
    if lane:
        lane_config(lane)
    return value


def source_line(source_name: str) -> str:
    """The single line that names the one official source, e.g. المصدر: هيئة الغذاء."""
    name = str(source_name or "").strip()
    if not name:
        raise RuntimeError("لا يوجد اسم مصدر رسمي؛ أوقفنا الإنتاج.")
    if LATIN.search(name):
        raise RuntimeError(f"اسم المصدر يحتوي حروفاً لاتينية: {name}")
    return f"المصدر: {name}"


def disclaimer_line(lane: str) -> str:
    return lane_config(lane)["disclaimer"]


def build_cards(lane: str, hook: str, body: str, closing: str, source_name: str) -> list[dict]:
    """Content cards plus the mandatory disclaimer card and source card at the end."""
    config = lane_config(lane)
    cards: list[dict] = []
    for text in (hook, body, closing):
        value = str(text or "").strip()
        if not value:
            continue
        cards.append({"kind": "card", "text": validate_card_text(value, lane)})
    if not cards:
        raise RuntimeError("لا توجد كروت نصية للرندر؛ أوقفنا الإنتاج.")
    cards = cards[:MAX_CARDS]
    cards.append({"kind": "disclaimer", "text": config["disclaimer"], "seconds": DISCLAIMER_SECONDS})
    cards.append({"kind": "source", "text": source_line(source_name), "seconds": SOURCE_SECONDS})
    return cards


def plan_timeline(cards: list[dict], lane: str) -> list[float]:
    """Seconds per card, ending with the 1.5 s disclaimer and the 1 s source line."""
    config = lane_config(lane)
    content = [card for card in cards if card.get("kind") != "disclaimer" and card.get("kind") != "source"]
    if not content:
        raise RuntimeError("لا توجد كروت محتوى قبل كارت الإخلاء.")
    if len(content) > MAX_CARDS:
        raise RuntimeError(f"أكثر من {MAX_CARDS} كروت في فيديو واحد.")
    if not any(card.get("kind") == "disclaimer" for card in cards) or not any(card.get("kind") == "source" for card in cards):
        raise RuntimeError("كارت الإخلاء وسطر المصدر إلزاميان في نهاية كل فيديو.")
    tail = DISCLAIMER_SECONDS + SOURCE_SECONDS
    budget = config["max_seconds"] - tail - LOOP_TAIL_SECONDS
    if budget < HOOK_MIN_SECONDS:
        raise RuntimeError("لا توجد مساحة كافية للكروت داخل سقف اللين.")
    each = min(SHOT_MAX_SECONDS, budget / len(content))
    seconds = [each] * len(content)
    seconds[0] = max(HOOK_MIN_SECONDS, seconds[0])
    overflow = sum(seconds) - budget
    if overflow > 0:
        seconds[-1] = max(1.0, seconds[-1] - overflow)
    timeline = list(seconds) + [DISCLAIMER_SECONDS, SOURCE_SECONDS]
    total = sum(timeline) + LOOP_TAIL_SECONDS
    if total > config["max_seconds"] + 0.001:
        raise RuntimeError(f"المدة {total:.2f} تتجاوز سقف اللين {config['max_seconds']}.")
    if total < SILENT_MIN_SECONDS:
        raise RuntimeError(f"المدة {total:.2f} أقصر من الحد الأدنى {SILENT_MIN_SECONDS}.")
    return timeline


def validate_title(title: str, source_name: str) -> str:
    """Title carries the number and the source name, no hashtag, no question mark, under 60 chars."""
    value = str(title or "").strip()
    if not value:
        raise RuntimeError("العنوان فارغ؛ أوقفنا الإنتاج.")
    if "#" in value:
        raise RuntimeError(f"العنوان يحتوي هاشتاغ: {value}")
    if "?" in value or "؟" in value:
        raise RuntimeError(f"العنوان يحتوي علامة سؤال: {value}")
    if len(value) >= 60:
        raise RuntimeError(f"العنوان أطول من ٦٠ حرفاً ({len(value)}): {value}")
    if not re.search(r"[0-9٠-٩]", value):
        raise RuntimeError(f"العنوان بلا رقم: {value}")
    name = str(source_name or "").strip()
    if name and name not in value:
        raise RuntimeError(f"العنوان لا يذكر اسم المصدر: {value}")
    _check_no_verdict(value)
    return value


def description(title: str, lane: str, sentence: str, source_name: str, source_url: str) -> str:
    """One factual sentence, the source line with its URL, the topic disclaimer, four hashtags."""
    validate_title(title, source_name)
    url = str(source_url or "").strip()
    if not url.startswith("http"):
        raise RuntimeError("لا يوجد رابط مصدر مسجل؛ أوقفنا الإنتاج.")
    config = lane_config(lane)
    tags = [CHANNEL_TAG] + list(config["hashtags"])
    tags = tags[:4]
    while len(tags) < 4:
        tags.append(CHANNEL_TAG if tags.count(CHANNEL_TAG) < 2 else config["hashtags"][0])
    return "\n".join([
        str(sentence or "").strip() or title,
        f"المصدر: {source_name} - {url}",
        config["disclaimer"],
        " ".join(tags),
    ])


# ---------------------------------------------------------------- original animated layers

def _text_kwargs(text: str) -> dict:
    from newsflow import rendering

    return rendering._text_kwargs(text)


def star_points(cx: float, cy: float, outer: float, inner: float, rotation: float = 0.0) -> list[tuple[float, float]]:
    points = []
    for index in range(10):
        radius = outer if index % 2 == 0 else inner
        angle = -math.pi / 2 + rotation + index * math.pi / 5
        points.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
    return points


def draw_star(image: Image.Image, cx: float, cy: float, outer: float, color=GOLD, rotation: float = 0.0,
              outline: bool = False, face: bool = False) -> None:
    """The five-point gold star that is the channel's brand character.

    Drawn on a tile around the star rather than on a full-size layer: a full-frame blur per frame
    is what makes an animated background cost minutes instead of seconds.
    """
    pad = int(outer * 1.1)
    left = max(0, int(cx - outer - pad))
    top = max(0, int(cy - outer - pad))
    right = min(image.size[0], int(cx + outer + pad))
    bottom = min(image.size[1], int(cy + outer + pad))
    tile_size = (right - left, bottom - top)
    if tile_size[0] <= 0 or tile_size[1] <= 0:
        return
    points = star_points(cx - left, cy - top, outer, outer * 0.42, rotation)
    tile = Image.new("RGBA", tile_size, (0, 0, 0, 0))
    glow = Image.new("RGBA", tile_size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).polygon(points, fill=color + (150,))
    tile.alpha_composite(glow.filter(ImageFilter.GaussianBlur(outer * 0.30)))
    star_draw = ImageDraw.Draw(tile)
    if outline:
        star_draw.polygon(points, fill=color + (255,), outline=(20, 14, 6, 255), width=max(3, int(outer * 0.06)))
    else:
        star_draw.polygon(points, fill=color + (255,))
    if face:
        eyes = ImageDraw.Draw(tile)
        eye_r = max(2, int(outer * 0.10))
        for side in (-1, 1):
            ex = cx - left + side * outer * 0.22
            ey = cy - top - outer * 0.08
            eyes.ellipse((ex - eye_r, ey - eye_r * 1.3, ex + eye_r, ey + eye_r * 1.3), fill=(30, 20, 10, 255))
            eyes.ellipse((ex - eye_r * 0.35, ey - eye_r * 0.9, ex + eye_r * 0.2, ey - eye_r * 0.2),
                         fill=(255, 255, 255, 235))
        mouth_r = max(2, int(outer * 0.09))
        mx = cx - left
        my = cy - top + outer * 0.24
        eyes.ellipse((mx - mouth_r, my - mouth_r, mx + mouth_r, my + mouth_r), fill=(120, 40, 30, 255))
    image.alpha_composite(tile, (left, top))


_GRADIENT_CACHE: dict = {}


def _mix(a, b, t: float):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _gradient_image(size: tuple[int, int], top, bottom, angle: float = 0.55) -> Image.Image:
    """A two-stop diagonal gradient drawn small and scaled up: smooth, and cheap per frame."""
    key = (size, top, bottom, round(angle, 3))
    cached = _GRADIENT_CACHE.get(key)
    if cached is not None:
        return cached
    width, height = 36, 64
    strip = Image.new("RGB", (width, height))
    pixels = strip.load()
    for y in range(height):
        for x in range(width):
            t = (x / (width - 1)) * angle + (y / (height - 1)) * (1 - angle)
            pixels[x, y] = _mix(top, bottom, t)
    image = strip.resize(size, Image.BICUBIC)
    _GRADIENT_CACHE[key] = image
    return image


def _vignette(size: tuple[int, int]) -> Image.Image:
    key = (size, "vignette")
    cached = _GRADIENT_CACHE.get(key)
    if cached is not None:
        return cached
    small = (max(8, size[0] // 6), max(8, size[1] // 6))
    mask = Image.new("L", small, 0)
    ImageDraw.Draw(mask).ellipse((-small[0] * 0.25, -small[1] * 0.15,
                                  small[0] * 1.25, small[1] * 1.15), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(small[0] // 8)).resize(size, Image.BILINEAR)
    dark = Image.new("RGBA", size, (0, 0, 0, 0))
    dark.putalpha(mask.point(lambda v: int((255 - v) * 0.55)))
    _GRADIENT_CACHE[key] = dark
    return dark


def background_frame(lane: str, index: int, seconds: float, size: tuple[int, int] = SIZE) -> Image.Image:
    """One frame of the original animated layer: saturated lane gradient, glow, streak, mascot."""
    palette = lane_config(lane)["palette"]
    accent = palette["accent"]
    phase = (index / max(1.0, seconds * FRAME_RATE)) * 2 * math.pi
    width, height = size
    image = _gradient_image(size, _mix(accent, WHITE, 0.22), _mix(accent, INK, 0.78)).convert("RGBA")

    small = (max(8, width // 4), max(8, height // 4))
    glow = Image.new("RGBA", small, (0, 0, 0, 0))
    radius = int(small[0] * (0.44 + 0.04 * math.sin(phase)))
    ImageDraw.Draw(glow).ellipse(
        (small[0] // 2 - radius, int(small[1] * 0.28) - radius,
         small[0] // 2 + radius, int(small[1] * 0.28) + radius),
        fill=_mix(accent, WHITE, 0.35) + (110,),
    )
    image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(18)).resize(size, Image.BILINEAR))

    streak = Image.new("RGBA", size, (0, 0, 0, 0))
    offset = int(width * (0.10 * math.sin(phase * 0.7)))
    ImageDraw.Draw(streak).polygon(
        [(width * 0.05 + offset, height), (width * 0.34 + offset, height),
         (width * 0.62 + offset, 0), (width * 0.33 + offset, 0)],
        fill=(255, 255, 255, 26),
    )
    image.alpha_composite(streak)
    image.alpha_composite(_vignette(size))

    breathe = 1.0 + 0.06 * math.sin(phase * 2)
    draw_star(image, width / 2, height * 0.26, 152 * breathe, GOLD, rotation=phase * 0.12, outline=True, face=True)
    for dot in range(16):
        angle = phase * 0.4 + dot * 2 * math.pi / 16
        radius = width * (0.30 + 0.14 * ((dot % 3) / 3))
        x = width / 2 + radius * math.cos(angle)
        y = height * 0.58 + radius * 0.55 * math.sin(angle)
        ImageDraw.Draw(image).ellipse((x - 5, y - 5, x + 5, y + 5), fill=palette["tag"] + (120,))
    return image.convert("RGB")


def background_frames(lane: str, seconds: float, work: Path) -> list[Path]:
    work.mkdir(parents=True, exist_ok=True)
    count = max(2, int(round(seconds * FRAME_RATE)))
    paths = []
    for index in range(count):
        path = work / f"bg-{index:04d}.png"
        background_frame(lane, index, seconds).save(path)
        paths.append(path)
    return paths


# ---------------------------------------------------------------- cards

def _fit_font(draw: ImageDraw.ImageDraw, text: str, path: str, max_width: int, max_height: int,
              minimum: int) -> ImageFont.FreeTypeFont:
    size = min(230, max(minimum, 170))
    while size >= minimum:
        font = ImageFont.truetype(path, size)
        box = draw.textbbox((0, 0), text, font=font, **_text_kwargs(text))
        if box[2] - box[0] <= max_width and box[3] - box[1] <= max_height:
            return font
        size -= 4
    return ImageFont.truetype(path, minimum)


def card_png(card: dict, path: Path, lane: str, size: tuple[int, int] = SIZE) -> dict:
    """Draw one card inside the Shorts safe area and report the metrics the validator checks.

    Cover-level treatment rather than plain type on a dark frame: a saturated panel in the lane
    colour, big outlined white text, an accent underline and the gold star badge.
    """
    from newsflow import rendering

    rendering._require_arabic_shaping()
    config = lane_config(lane)
    palette = config["palette"]
    width, height = size
    kind = card.get("kind") or "card"
    text = str(card.get("text") or "").strip()
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    safe_width = SAFE["x1"] - SAFE["x0"]

    if kind == "card":
        minimum, max_height, baseline = HOOK_PX, int((SAFE["y1"] - SAFE["y0"]) * 0.42), int(height * 0.60)
        band_top = int(height * 0.40)
        for row in range(height - band_top):
            alpha = int(215 * min(1.0, row / (height * 0.22)))
            draw.line([(0, band_top + row), (width, band_top + row)], fill=_mix(palette["bg"], INK, 0.45) + (alpha,))
    elif kind == "disclaimer":
        minimum, max_height, baseline = DISCLAIMER_PX, int(height * 0.10), int(height * 0.50)
        draw.rectangle((0, 0, width, height), fill=palette["bg"] + (240,))
    else:
        minimum, max_height, baseline = SOURCE_PX, int(height * 0.08), int(height * 0.50)
        draw.rectangle((0, 0, width, height), fill=palette["bg"] + (240,))

    font_path = rendering._font_path_for_text(text, bold=(kind == "card"))
    # The two-tone headline adds a gap between its words, so the fit keeps that much room.
    fit_width = safe_width - (int(minimum * 0.25) if kind == "card" else 0)
    font = _fit_font(draw, text, font_path, fit_width, max_height, minimum)
    box = draw.textbbox((0, 0), text, font=font, **_text_kwargs(text))
    text_width = box[2] - box[0]
    text_height = box[3] - box[1]
    x = SAFE["x0"] + (safe_width - text_width) // 2 - box[0]
    y = baseline - box[1]

    if kind == "card":
        pad = 46
        panel = (
            max(SAFE["x0"] - 20, int(x + box[0] - pad)),
            max(SAFE["y0"] - 20, int(y + box[1] - pad)),
            min(SAFE["x1"] + 20, int(x + box[2] + pad)),
            min(SAFE["y1"] + 20, int(y + box[3] + pad)),
        )
        draw.rounded_rectangle(panel, radius=52, fill=_mix(palette["accent"], INK, 0.72) + (215,),
                               outline=palette["tag"] + (255,), width=9)
        bar_width = int(text_width * 0.62)
        bar_y = min(SAFE["y1"] - 12, panel[3] + 26)
        draw.rounded_rectangle(
            ((width - bar_width) // 2, bar_y, (width + bar_width) // 2, bar_y + 12),
            radius=6, fill=palette["tag"] + (255,),
        )

    if kind == "card":
        # Two-tone headline like the approved covers: the first word in the lane tag colour, the rest white,
        # both with the same thick dark outline.
        stroke = max(6, int(font.size * 0.11))
        words = card_words(text)
        head, tail = (words[0], " ".join(words[1:])) if len(words) > 1 else (text, "")
        cursor = x
        for part, colour in ((head, palette["tag"]), (tail, WHITE)):
            if not part:
                continue
            draw.text((cursor, y), part, font=font, fill=colour + (255,), stroke_width=stroke,
                      stroke_fill=(16, 10, 20, 240), **_text_kwargs(part))
            part_box = draw.textbbox((0, 0), part, font=font, **_text_kwargs(part))
            cursor += part_box[2] - part_box[0]
            if tail:
                cursor += int(font.size * 0.18)
    else:
        fill = WHITE if kind != "source" else (236, 236, 236)
        draw.text((x, y), text, font=font, fill=fill + (255,), **_text_kwargs(text))

    mark_font = ImageFont.truetype(rendering._font_path(True), 62)
    mark_box = draw.textbbox((0, 0), BRAND, font=mark_font, **_text_kwargs(BRAND))
    draw.text((SAFE["x1"] - (mark_box[2] - mark_box[0]) - mark_box[0], SAFE["y0"] - mark_box[1]),
              BRAND, font=mark_font, fill=GOLD + (235,), **_text_kwargs(BRAND))
    draw_star(image, SAFE["x0"] + 54, SAFE["y0"] + 46, 46, GOLD, outline=True)

    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return {
        "path": str(path),
        "kind": kind,
        "text": text,
        "font_px": int(font.size),
        "text_box": [int(box[0] + x), int(box[1] + y), int(box[2] + x), int(box[3] + y)],
        "minimum_px": minimum,
    }


def check_safe_area(metrics: dict) -> dict:
    """Text has to sit inside the Shorts safe area and respect its minimum size."""
    box = metrics["text_box"]
    if box[0] < SAFE["x0"] - 2 or box[2] > SAFE["x1"] + 2:
        raise RuntimeError(f"النص خارج العرض الآمن أفقياً: {box}")
    if box[1] < SAFE["y0"] - 2 or box[3] > SAFE["y1"] + 2:
        raise RuntimeError(f"النص خارج الارتفاع الآمن: {box}")
    if metrics["font_px"] < metrics["minimum_px"]:
        raise RuntimeError(f"حجم الخط {metrics['font_px']} أقل من الحد {metrics['minimum_px']}")
    return metrics


# ---------------------------------------------------------------- render

def _require_tools() -> tuple[str, str]:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("FFmpeg وFFprobe مطلوبان لإنتاج الفيديو الصامت.")
    return ffmpeg, ffprobe


def _run(command: list[str], what: str, timeout: int = 900) -> None:
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=timeout)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"{what}: {(exc.stderr or '')[-1200:]}") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{what}: انتهت المهلة.") from None


def make_silent_short(
    cards: list[dict],
    output: Path,
    lane: str,
    clips: list[Path] | None = None,
    music: Path | None = None,
) -> Path:
    """Render the silent Short. Animation-only lanes take no clips; stock lanes take one per card."""
    ffmpeg, _ = _require_tools()
    config = lane_config(lane)
    seconds = plan_timeline(cards, lane)
    needs_stock = config["footage"].startswith("B") or config["footage"].endswith("+B")
    clips = list(clips or [])
    content_count = len([card for card in cards if card.get("kind") not in ("disclaimer", "source")])
    if needs_stock and len(clips) < content_count:
        raise RuntimeError(f"اللين {config['name']} يحتاج {content_count} لقطات مرخّصة ووصل {len(clips)}.")
    if music is not None and not Path(music).is_file():
        raise RuntimeError("ملف الموسيقى غير موجود؛ أوقفنا الرندر.")
    width, height = SIZE
    output.parent.mkdir(parents=True, exist_ok=True)
    metrics: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="nojoom-silent-") as temp:
        work = Path(temp)
        segments: list[Path] = []
        stock_index = 0
        for index, (card, duration) in enumerate(zip(cards, seconds)):
            overlay = card_png(card, work / f"card-{index:02d}.png", lane, SIZE)
            metrics.append(check_safe_area(overlay))
            overlay_path = overlay["path"]
            segment = work / f"seg-{index:02d}.mp4"
            if needs_stock and card.get("kind") not in ("disclaimer", "source") and stock_index < len(clips):
                source = work / f"clip-{index:02d}.mp4"
                _run([
                    ffmpeg, "-y", "-stream_loop", "-1", "-i", str(clips[stock_index]),
                    "-t", f"{duration:.3f}", "-an", "-r", str(FPS),
                    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(source),
                ], f"فشل تجهيز اللقطة {stock_index + 1}")
                stock_index += 1
                base = source
            else:
                frames_dir = work / f"bg-{index:02d}"
                frames = background_frames(lane, duration, frames_dir)
                base = work / f"base-{index:02d}.mp4"
                _run([
                    ffmpeg, "-y", "-framerate", str(FRAME_RATE), "-i", str(frames_dir / "bg-%04d.png"),
                    "-t", f"{duration:.3f}", "-r", str(FPS), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(base),
                ], f"فشل رندر الخلفية المتحركة {index + 1}")
            _run([
                ffmpeg, "-y", "-i", str(base), "-loop", "1", "-i", str(overlay_path),
                "-filter_complex",
                "[1:v]format=rgba,fade=in:st=0:d=0.30:alpha=1[ov];[0:v][ov]overlay=0:0:format=auto:shortest=1[v]",
                "-map", "[v]", "-t", f"{duration:.3f}", "-an", "-r", str(FPS),
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", str(segment),
            ], f"فشل تركيب الكارت {index + 1}")
            segments.append(segment)

        first_frame = work / "first.png"
        _run([ffmpeg, "-y", "-i", str(segments[0]), "-frames:v", "1", str(first_frame)], "فشل التقاط أول إطار")
        tail = work / "tail.mp4"
        _run([
            ffmpeg, "-y", "-loop", "1", "-i", str(first_frame), "-t", f"{LOOP_TAIL_SECONDS:.3f}",
            "-r", str(FPS), "-an", "-vf", f"scale={width}:{height},setsar=1",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(tail),
        ], "فشل تجهيز إطار الإغلاق")
        segments.append(tail)

        concat = work / "concat.txt"
        concat.write_text("".join(f"file '{item.as_posix()}'\n" for item in segments), encoding="utf-8")
        visual = work / "visual.mp4"
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(visual)],
             "فشل دمج المقاطع")

        temporary = output.with_name(output.stem + ".partial.mp4")
        temporary.unlink(missing_ok=True)
        if music is None:
            _run([ffmpeg, "-y", "-i", str(visual), "-c", "copy", "-movflags", "+faststart", str(temporary)],
                 "فشل حفظ الفيديو الصامت")
        else:
            _run([
                ffmpeg, "-y", "-i", str(visual), "-i", str(music),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                "-af", "volume=0.18", "-shortest", "-movflags", "+faststart", str(temporary),
            ], "فشل تركيب الموسيقى")
        temporary.replace(output)
    return output


def frame_signature(path: Path, size: int = 32) -> bytes:
    image = Image.open(path).convert("L").resize((size, size))
    return image.tobytes()


def loop_matches(first: Path, last: Path, threshold: float = 6.0) -> bool:
    """The last frame has to look like the first one for the loop to be invisible."""
    a = frame_signature(first)
    b = frame_signature(last)
    if len(a) != len(b) or not a:
        return False
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a) <= threshold


def validate_silent_short(path: Path, lane: str, allow_music: bool = False) -> dict:
    """Duration, shape, audio, and a closed loop. Raises instead of returning a soft failure."""
    ffmpeg, ffprobe = _require_tools()
    config = lane_config(lane)
    if not Path(path).is_file():
        raise RuntimeError("ملف الفيديو غير موجود.")
    probe = subprocess.run(
        [ffprobe, "-v", "error",
         "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
        check=True, capture_output=True, text=True,
    )
    data = json.loads(probe.stdout or "{}")
    streams = data.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    if video is None:
        raise RuntimeError("فشل الفحص: لا يوجد مسار صورة.")
    if (int(video.get("width") or 0), int(video.get("height") or 0)) != SIZE:
        raise RuntimeError(f"فشل الفحص: المقاس {video.get('width')}×{video.get('height')} وليس {SIZE[0]}×{SIZE[1]}.")
    duration = float(data.get("format", {}).get("duration") or 0)
    if duration > config["max_seconds"] + 0.05:
        raise RuntimeError(f"فشل الفحص: المدة {duration:.2f} تتجاوز {config['max_seconds']} ثانية.")
    if duration < SILENT_MIN_SECONDS:
        raise RuntimeError(f"فشل الفحص: المدة {duration:.2f} أقصر من {SILENT_MIN_SECONDS} ثانية.")
    has_audio = any(item.get("codec_type") == "audio" for item in streams)
    if has_audio and not allow_music:
        raise RuntimeError("فشل الفحص: يوجد مسار صوت بلا إذن موسيقى.")
    with tempfile.TemporaryDirectory(prefix="nojoom-check-") as temp:
        work = Path(temp)
        first = work / "first.png"
        last = work / "last.png"
        _run([ffmpeg, "-y", "-i", str(path), "-frames:v", "1", str(first)], "فشل قراءة أول إطار")
        _run([ffmpeg, "-y", "-sseof", "-0.08", "-i", str(path), "-frames:v", "1", str(last)],
             "فشل قراءة آخر إطار")
        if not loop_matches(first, last):
            raise RuntimeError("فشل الفحص: آخر إطار لا يطابق أول إطار (الحلقة غير مغلقة).")
    return {"duration": round(duration, 3), "audio": has_audio, "lane": lane,
            "max_seconds": config["max_seconds"]}
