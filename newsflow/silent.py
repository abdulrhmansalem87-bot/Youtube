"""Silent product/lifestyle Shorts for the نجوم lane (@nojoomstudio).

Built against docs/NOJOOM_LANE_SPEC.md (v2). The rules that shape this module:

- no voice, no dialect, soft licensed music or nothing;
- the first two seconds carry a large on-screen hook, at most four words;
- every video ends with a disclaimer card (2 s) and a source line (2 s) "المصدر: <name>";
- text stays inside the Shorts safe area (x 90-990, y 220-1500); the hook is at least 110 px
  tall, card text 64 px, the disclaimer 58 px, the source line 52 px;
- stock footage is allowed only with a logged license, scenery or generic objects, and never on
  its own: every video carries an original animated layer (drawn hero art, the mascot and the cards);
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
DISCLAIMER_SECONDS = 2.0
SOURCE_SECONDS = 2.0
LOOP_TAIL_SECONDS = 0.5
ROUNDING_RESERVE_SECONDS = 0.2  # keeps the encoded file under the lane ceiling after frame rounding
SHOT_MAX_SECONDS = 4.5
SILENT_MIN_SECONDS = 6.0
DEFAULT_MAX_SECONDS = 15.0
STEP_MAX_SECONDS = 18.0

SAFE = {"x0": 90, "x1": 990, "y0": 220, "y1": 1500}
HOOK_PX = 110
CARD_PX = 64
DISCLAIMER_PX = 58
SOURCE_PX = 52

GOLD = (233, 190, 88)
INK = (10, 12, 22)
WHITE = (255, 255, 255)
CHANNEL_TAG = "#Shorts"
BRAND = "نجوم"

LATIN = re.compile(r"[A-Za-z]")
VERDICT_WORDS = ("الأفضل", "أفضل", "مضمون", "يعالج", "يشفي", "الوحيد", "أقوى")
# A price drop is a claim that needs an old price from the same official source. Without one, the
# words that assert a fall are refused (owner decision, Dec 4 2026).
DROP_CLAIM_WORDS = ("انخفض", "انخفاض", "خصم", "تخفيض", "أرخص من قبل")

LANES = {
    "lowest-price": {
        "number": 1,
        "name": "أقل سعر",
        "palette": {"bg": (58, 14, 10), "accent": (244, 84, 32), "tag": (255, 200, 20)},
        "format": "old price struck out, new official price appears, one product, one number",
        "hook": "السعر الرسمي اليوم",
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
        "max_cards": 4,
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
    for word in DROP_CLAIM_WORDS:
        if word in text:
            raise RuntimeError(f"ادعاء انخفاض سعر بلا سعر قديم موثق: {word}")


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
    cards = cards[: config.get("max_cards", MAX_CARDS)]
    cards.append({"kind": "disclaimer", "text": config["disclaimer"], "seconds": DISCLAIMER_SECONDS})
    cards.append({"kind": "source", "text": source_line(source_name), "seconds": SOURCE_SECONDS})
    return cards


def plan_timeline(cards: list[dict], lane: str) -> list[float]:
    """Seconds per card, ending with the 1.5 s disclaimer and the 1 s source line."""
    config = lane_config(lane)
    content = [card for card in cards if card.get("kind") != "disclaimer" and card.get("kind") != "source"]
    if not content:
        raise RuntimeError("لا توجد كروت محتوى قبل كارت الإخلاء.")
    card_limit = config.get("max_cards", MAX_CARDS)
    if len(content) > card_limit:
        raise RuntimeError(f"أكثر من {card_limit} كروت في فيديو واحد.")
    if not any(card.get("kind") == "disclaimer" for card in cards) or not any(card.get("kind") == "source" for card in cards):
        raise RuntimeError("كارت الإخلاء وسطر المصدر إلزاميان في نهاية كل فيديو.")
    tail = DISCLAIMER_SECONDS + SOURCE_SECONDS
    budget = config["max_seconds"] - tail - LOOP_TAIL_SECONDS - ROUNDING_RESERVE_SECONDS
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


def _photo_base(photo: Path, size: tuple[int, int], darken: float = 0.42) -> Image.Image:
    """Cover-crop the licensed photo and darken it so the cards keep their contrast."""
    width, height = size
    image = Image.open(photo).convert("RGB")
    scale = max(width / image.width, height / image.height)
    image = image.resize((max(width, int(image.width * scale)), max(height, int(image.height * scale))),
                         Image.LANCZOS)
    left = (image.width - width) // 2
    top = (image.height - height) // 2
    image = image.crop((left, top, left + width, top + height))
    image = image.filter(ImageFilter.GaussianBlur(6))
    return Image.eval(image, lambda value: int(value * darken))


def background_frame(lane: str, index: int, seconds: float, size: tuple[int, int] = SIZE,
                     photo: Path | None = None) -> Image.Image:
    """One frame of the original animated layer: saturated lane gradient, glow, streak, mascot."""
    palette = lane_config(lane)["palette"]
    accent = palette["accent"]
    phase = (index / max(1.0, seconds * FRAME_RATE)) * 2 * math.pi
    width, height = size
    if photo is not None:
        image = _photo_base(photo, size).convert("RGBA")
        tint = _gradient_image(size, _mix(accent, WHITE, 0.10), _mix(accent, INK, 0.85)).convert("RGBA")
        tint.putalpha(96)
        image.alpha_composite(tint)
    else:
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

    # The mascot is drawn per frame in the motion layer, so the background keeps only light and dots.
    for dot in range(16):
        angle = phase * 0.4 + dot * 2 * math.pi / 16
        radius = width * (0.30 + 0.14 * ((dot % 3) / 3))
        x = width / 2 + radius * math.cos(angle)
        y = height * 0.58 + radius * 0.55 * math.sin(angle)
        ImageDraw.Draw(image).ellipse((x - 5, y - 5, x + 5, y + 5), fill=palette["tag"] + (120,))
    return image.convert("RGB")


def background_frames(lane: str, seconds: float, work: Path, photo: Path | None = None) -> list[Path]:
    work.mkdir(parents=True, exist_ok=True)
    count = max(2, int(round(seconds * FRAME_RATE)))
    paths = []
    for index in range(count):
        path = work / f"bg-{index:04d}.png"
        background_frame(lane, index, seconds, photo=photo).save(path)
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



def _rotate(image: Image.Image, angle: float) -> Image.Image:
    return image.rotate(angle, resample=Image.BICUBIC, expand=True)


def hero_png(lane: str, path: Path, size: tuple[int, int] = SIZE) -> Path | None:
    """Original drawn hero art for the lane, matching the approved covers.

    Lane 1: a yellow price tag with a red arrow and two shopping bags. Drawn here, never photographed,
    and never a real product photo.
    """
    from newsflow import rendering

    rendering._require_arabic_shaping()
    if lane != "lowest-price":
        return None
    width, height = size
    palette = lane_config(lane)["palette"]
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))

    # Two bags behind the tag: simple trapezoids with a handle arc.
    bags = Image.new("RGBA", size, (0, 0, 0, 0))
    bag_draw = ImageDraw.Draw(bags)
    for index, (cx, colour) in enumerate(((width * 0.66, (24, 92, 70, 255)), (width * 0.84, (18, 68, 52, 255)))):
        top = height * (0.20 + 0.02 * index)
        bag_w = width * 0.20
        bag_h = height * 0.20
        bag_draw.polygon(
            [(cx - bag_w / 2, top), (cx + bag_w / 2, top),
             (cx + bag_w / 2 * 0.92, top + bag_h), (cx - bag_w / 2 * 0.92, top + bag_h)],
            fill=colour,
        )
        bag_draw.arc((cx - bag_w * 0.28, top - bag_h * 0.20, cx + bag_w * 0.28, top + bag_h * 0.22),
                     180, 360, fill=(236, 236, 236, 220), width=max(4, int(width * 0.006)))
    canvas.alpha_composite(bags)

    # The price tag, tilted, with a punched hole and a red arrow pointing down.
    tag_w, tag_h = int(width * 0.52), int(height * 0.155)
    tag = Image.new("RGBA", (tag_w, tag_h), (0, 0, 0, 0))
    tag_draw = ImageDraw.Draw(tag)
    tag_draw.rounded_rectangle((6, 6, tag_w - 6, tag_h - 6), radius=int(tag_h * 0.22),
                               fill=palette["tag"] + (255,), outline=(255, 255, 255, 255), width=8)
    hole_r = int(tag_h * 0.075)
    tag_draw.ellipse((tag_w * 0.10 - hole_r, tag_h / 2 - hole_r, tag_w * 0.10 + hole_r, tag_h / 2 + hole_r),
                     fill=palette["bg"] + (255,))
    arrow_x = tag_w * 0.62
    tag_draw.polygon([(arrow_x - tag_h * 0.16, tag_h * 0.24), (arrow_x + tag_h * 0.16, tag_h * 0.24),
                      (arrow_x + tag_h * 0.16, tag_h * 0.54), (arrow_x + tag_h * 0.30, tag_h * 0.54),
                      (arrow_x, tag_h * 0.82), (arrow_x - tag_h * 0.30, tag_h * 0.54),
                      (arrow_x - tag_h * 0.16, tag_h * 0.54)], fill=palette["accent"] + (255,))
    tag = _rotate(tag, 8)
    canvas.alpha_composite(tag, (int(width * 0.06), int(height * 0.155)))
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)
    return path


# ---------------------------------------------------------------- motion

def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def arabic_number(value: int) -> str:
    """9270 -> ٩٬٢٧٠: Arabic-Indic digits with the Arabic thousands separator."""
    digits = "٠١٢٣٤٥٦٧٨٩"
    return "".join(digits[int(ch)] if ch.isdigit() else ("٬" if ch == "," else ch)
                   for ch in f"{int(value):,}")


def countdown_value(offset: float, t: float, start: int = 10) -> int:
    """The number a gift-lane countdown shows at time t of a card that starts at `offset` seconds."""
    return max(0, min(int(start), int(start) - int(offset + max(0.0, t))))


def draw_countdown_badge(image: Image.Image, lane: str, number: int) -> None:
    """The countdown badge: lane-coloured disc with the Arabic-Indic number, inside the safe area."""
    from newsflow import rendering

    palette = lane_config(lane)["palette"]
    radius = 88
    cx = SAFE["x1"] - radius - 20
    cy = SAFE["y0"] + radius + 210
    draw = ImageDraw.Draw(image)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=palette["tag"] + (240,), outline=(16, 10, 20, 245), width=8)
    text = arabic_number(int(number))
    font = ImageFont.truetype(rendering._font_path(True), 124)
    box = draw.textbbox((0, 0), text, font=font, **_text_kwargs(text))
    draw.text((cx - (box[2] - box[0]) / 2 - box[0], cy - (box[3] - box[1]) / 2 - box[1]),
              text, font=font, fill=(16, 12, 20, 255), **_text_kwargs(text))


def overlay_frames(card: dict, lane: str, duration: float, work: Path, index: int,
                   offset: float, start: int = 10) -> Path:
    """The card plus its price chip and countdown badge, one transparent PNG per background frame."""
    out = work / f"ov-{index:02d}"
    out.mkdir(parents=True, exist_ok=True)
    base = Image.open(card_png(card, work / f"card-{index:02d}.png", lane)["path"]).convert("RGBA")
    count_to = card.get("count_to")
    if count_to:
        chip = Image.open(chip_png(lane, work / f"chip-{index:02d}.png",
                                   f"{arabic_number(int(count_to))} جنيه", 470)).convert("RGBA")
        _place(base, chip, SIZE[0] / 2, 800)
    count = max(2, int(round(duration * FRAME_RATE)))
    for frame_index in range(count):
        frame = base.copy()
        if card.get("countdown"):
            draw_countdown_badge(frame, lane, countdown_value(offset, frame_index / FRAME_RATE, start))
        frame.save(out / f"ov-{frame_index:04d}.png")
    return out


def phone_png(lane: str, path: Path, height_px: int) -> Path:
    """A generic phone silhouette drawn here: no logo, no real product, no brand marks."""
    palette = lane_config(lane)["palette"]
    pad = 26
    width_px = int(height_px * 0.49)
    image = Image.new("RGBA", (width_px + pad * 2, height_px + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((pad, pad, pad + width_px, pad + height_px), radius=int(width_px * 0.19),
                           fill=(26, 24, 30, 255), outline=palette["tag"] + (255,), width=11)
    screen = (pad + int(width_px * 0.075), pad + int(height_px * 0.055),
              pad + width_px - int(width_px * 0.075), pad + height_px - int(height_px * 0.055))
    screen_layer = _gradient_image((screen[2] - screen[0], screen[3] - screen[1]),
                                   _mix(palette["accent"], WHITE, 0.55), _mix(palette["bg"], INK, 0.55))
    mask = Image.new("L", screen_layer.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, screen_layer.width - 1, screen_layer.height - 1),
                                           radius=int(width_px * 0.12), fill=255)
    image.paste(screen_layer.convert("RGBA"), (screen[0], screen[1]), mask)
    centre = pad + width_px / 2
    for dot in range(2):
        radius = max(4, int(width_px * 0.022))
        x = centre - int(width_px * 0.055) + dot * int(width_px * 0.11)
        draw.ellipse((x - radius, pad + height_px * 0.022 - radius,
                      x + radius, pad + height_px * 0.022 + radius), fill=(70, 66, 78, 255))
    draw.rounded_rectangle((centre - width_px * 0.16, screen[3] - int(height_px * 0.040),
                            centre + width_px * 0.16, screen[3] - int(height_px * 0.034)),
                           radius=3, fill=(150, 146, 158, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def tag_png(lane: str, path: Path, width_px: int, angle: float = -9.0) -> Path:
    palette = lane_config(lane)["palette"]
    height_px = int(width_px * 0.30)
    image = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((5, 5, width_px - 5, height_px - 5), radius=int(height_px * 0.24),
                           fill=palette["tag"] + (255,), outline=(255, 255, 255, 255), width=8)
    radius = int(height_px * 0.10)
    draw.ellipse((width_px * 0.09 - radius, height_px / 2 - radius,
                  width_px * 0.09 + radius, height_px / 2 + radius), fill=palette["bg"] + (255,))
    arrow = width_px * 0.62
    draw.polygon([(arrow - height_px * 0.13, height_px * 0.22), (arrow + height_px * 0.13, height_px * 0.22),
                  (arrow + height_px * 0.13, height_px * 0.50), (arrow + height_px * 0.26, height_px * 0.50),
                  (arrow, height_px * 0.80), (arrow - height_px * 0.26, height_px * 0.50),
                  (arrow - height_px * 0.13, height_px * 0.50)], fill=palette["accent"] + (255,))
    image = _rotate(image, angle)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def chip_png(lane: str, path: Path, text: str, min_width: int) -> Path:
    from newsflow import rendering

    palette = lane_config(lane)["palette"]
    font = ImageFont.truetype(rendering._font_path(True), 96)
    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    box = probe.textbbox((0, 0), text, font=font, **_text_kwargs(text))
    height_px = int((box[3] - box[1]) + 96 * 0.70)
    width_px = max(min_width, int((box[2] - box[0]) + 96 * 1.10))
    image = Image.new("RGBA", (width_px, height_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 6, width_px - 6, height_px - 6), radius=int(height_px * 0.32),
                           fill=palette["tag"] + (255,), outline=(16, 10, 20, 235), width=8)
    draw.text(((width_px - (box[2] - box[0])) / 2 - box[0], (height_px - (box[3] - box[1])) / 2 - box[1]),
              text, font=font, fill=(16, 12, 20, 255), **_text_kwargs(text))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def _place(canvas: Image.Image, layer: Image.Image, cx: float, cy: float,
           scale: float = 1.0, alpha: float = 1.0) -> None:
    if alpha <= 0.004:
        return
    if abs(scale - 1.0) > 0.001:
        layer = layer.resize((max(1, int(layer.width * scale)), max(1, int(layer.height * scale))),
                             Image.LANCZOS)
    if alpha < 0.999:
        layer = layer.copy()
        layer.putalpha(layer.split()[3].point(lambda value: int(value * alpha)))
    canvas.alpha_composite(layer, (max(0, int(cx - layer.width / 2)), max(0, int(cy - layer.height / 2))))


def animated_card_frames(card: dict, lane: str, duration: float, work: Path, index: int,
                         photo: Path | None = None) -> Path:
    """One card as real motion frames: hero art and panel slide and scale in, the price counts up."""
    backgrounds = background_frames(lane, duration, work / f"bg-{index:02d}", photo=photo)
    overlay = Image.open(card_png(card, work / f"panel-{index:02d}.png", lane,
                                  decorations=False)["path"]).convert("RGBA")
    from newsflow import rendering

    mark_font = ImageFont.truetype(rendering._font_path(True), 62)
    kind = card.get("kind") or "card"
    content = kind not in ("disclaimer", "source")
    phone = Image.open(phone_png(lane, work / "phone.png", int(SIZE[1] * 0.30))).convert("RGBA") if content else None
    tag = Image.open(tag_png(lane, work / "tag.png", 420)).convert("RGBA") if content else None
    count_to = card.get("count_to") if content else None
    out = work / f"final-{index:02d}"
    out.mkdir(parents=True, exist_ok=True)
    for frame_index, background in enumerate(backgrounds):
        t = frame_index / FRAME_RATE
        image = Image.open(background).convert("RGBA")
        if content:
            enter = _ease_out(t / 0.45)
            if phone is not None:
                _place(image, phone, SIZE[0] * 0.64, 690 + (1 - enter) * 240,
                       0.86 + 0.14 * enter, min(1.0, 0.25 + enter))
            if tag is not None:
                tag_enter = _ease_out((t - 0.08) / 0.40)
                _place(image, tag, SIZE[0] * 0.25 + (1 - tag_enter) * 260, 520,
                       0.78 + 0.22 * tag_enter, min(1.0, 0.20 + tag_enter))
        panel_enter = _ease_out((t - 0.10) / 0.35)
        _place(image, overlay, SIZE[0] / 2, SIZE[1] / 2 + (1 - panel_enter) * 90,
               0.94 + 0.06 * panel_enter, min(1.0, panel_enter))
        if count_to:
            chip_enter = _ease_out((t - 0.15) / 0.35)
            # One number only: the chip lands on the final price, so no frame shows a wrong one.
            chip = Image.open(chip_png(lane, work / f"chip-{frame_index:04d}.png",
                                       f"{arabic_number(int(count_to))} جنيه", 470)).convert("RGBA")
            _place(image, chip, SIZE[0] / 2, 800, 0.85 + 0.15 * chip_enter, min(1.0, chip_enter))
        if card.get("countdown"):
            draw_countdown_badge(image, lane, countdown_value(card.get("countdown_offset", 0.0), t))
        pulse = 0.0
        for beat in (0.35, 1.15):
            window = (t - beat) / 0.30
            if 0.0 <= window <= 1.0:
                pulse = max(pulse, math.sin(window * math.pi))
        draw = ImageDraw.Draw(image)
        draw_star(image, SAFE["x0"] + 54, SAFE["y0"] + 46, 46 * (1.0 + 0.28 * pulse), GOLD,
                  rotation=14 * pulse, outline=True)
        mark_box = draw.textbbox((0, 0), BRAND, font=mark_font, **_text_kwargs(BRAND))
        draw.text((SAFE["x1"] - (mark_box[2] - mark_box[0]) - mark_box[0], SAFE["y0"] - mark_box[1]),
                  BRAND, font=mark_font, fill=GOLD + (235,), **_text_kwargs(BRAND))
        image.convert("RGB").save(out / f"bg-{frame_index:04d}.png")
    return out



def card_png(card: dict, path: Path, lane: str, size: tuple[int, int] = SIZE,
              decorations: bool = True) -> dict:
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
        minimum, max_height, baseline = HOOK_PX, int((SAFE["y1"] - SAFE["y0"]) * 0.40), int(height * 0.64)
        band_top = int(height * 0.40)
        for row in range(height - band_top):
            alpha = int(215 * min(1.0, row / (height * 0.22)))
            draw.line([(0, band_top + row), (width, band_top + row)], fill=_mix(palette["bg"], INK, 0.45) + (alpha,))
    elif kind == "disclaimer":
        minimum, max_height, baseline = DISCLAIMER_PX, int(height * 0.10), int(height * 0.50)
        draw.rectangle((0, 0, width, height), fill=palette["bg"] + (120,))
    else:
        minimum, max_height, baseline = SOURCE_PX, int(height * 0.08), int(height * 0.50)
        draw.rectangle((0, 0, width, height), fill=palette["bg"] + (120,))

    font_path = rendering._font_path_for_text(text, bold=(kind == "card"))
    # The two-tone headline adds a gap between its words, so the fit keeps that much room.
    fit_width = safe_width - (int(minimum * 0.25) if kind == "card" else 0)
    lines = [text]
    gap = max(8, int(minimum * 0.12))
    # Any kind wraps to two lines rather than shrinking below its px floor: a long lane disclaimer
    # (lane 3) has to stay at 56 px and still fit the safe width.
    probe = _fit_font(draw, text, font_path, fit_width, max_height, minimum)
    probe_box = draw.textbbox((0, 0), text, font=probe, **_text_kwargs(text))
    if probe_box[2] - probe_box[0] > fit_width:
        words = card_words(text)
        if len(words) < 2:
            raise RuntimeError(f"كلمة واحدة لا تدخل في العرض الآمن: {text}")
        split = (len(words) + 1) // 2
        lines = [" ".join(words[:split]), " ".join(words[split:])]
    if len(lines) == 1:
        font = _fit_font(draw, text, font_path, fit_width, max_height, minimum)
        box = draw.textbbox((0, 0), text, font=font, **_text_kwargs(text))
    else:
        budget = (max_height - gap) // 2
        while True:
            fonts = [_fit_font(draw, line, font_path, fit_width, budget, minimum) for line in lines]
            font = min(fonts, key=lambda f: f.size)
            boxes = [draw.textbbox((0, 0), line, font=font, **_text_kwargs(line)) for line in lines]
            total = sum(b[3] - b[1] for b in boxes) + gap
            if total <= max_height or budget <= minimum:
                break
            budget -= max(4, budget // 20)
        box = (min(b[0] for b in boxes), 0, max(b[2] for b in boxes), total)
    if kind == "card":
        # Measure again with the outline, so the panel and the safe-area check cover the real ink.
        stroke = max(6, int(font.size * 0.11))
        if len(lines) == 1:
            box = draw.textbbox((0, 0), text, font=font, stroke_width=stroke, **_text_kwargs(text))
        else:
            ink = [draw.textbbox((0, 0), line, font=font, stroke_width=stroke, **_text_kwargs(line))
                   for line in lines]
            box = (min(b[0] for b in ink), 0, max(b[2] for b in ink),
                   sum(b[3] - b[1] for b in ink) + gap)
    text_width = box[2] - box[0]
    text_height = box[3] - box[1]
    x = SAFE["x0"] + (safe_width - text_width) // 2 - box[0]
    y = baseline - (box[3] - box[1]) // 2 - box[1]
    # A wrapped headline is taller than a single line, so the block is pulled up inside the safe area.
    y = min(y, SAFE["y1"] - box[3])
    y = max(y, SAFE["y0"] - box[1])

    if kind in ("disclaimer", "source"):
        pad = 52
        panel = (
            max(SAFE["x0"] - 20, int(x + box[0] - pad)),
            max(SAFE["y0"] - 20, int(y + box[1] - pad)),
            min(SAFE["x1"] + 20, int(x + box[2] + pad)),
            min(SAFE["y1"] + 20, int(y + box[3] + pad)),
        )
        draw.rounded_rectangle(panel, radius=44, fill=_mix(palette["accent"], INK, 0.74) + (225,),
                               outline=palette["tag"] + (255,), width=7)
    if kind == "card":
        pad = 46 + max(6, int(font.size * 0.11))
        panel = (
            max(SAFE["x0"] - 20, int(x + box[0] - pad)),
            max(SAFE["y0"] - 20, int(y + box[1] - pad)),
            min(SAFE["x1"] + 20, int(x + box[2] + pad)),
            min(SAFE["y1"] + 20, int(y + box[3] + pad)),
        )
        draw.rounded_rectangle(panel, radius=52, fill=_mix(palette["accent"], INK, 0.72) + (215,),
                               outline=palette["tag"] + (255,), width=9)
        # no underline: the outlined panel is the frame, and a bar inside it crossed the text

    if kind == "card":
        # Two-tone headline like the approved covers: the first word in the lane tag colour, the rest white,
        # both with the same thick dark outline. A wrapped headline keeps the two-tone split per line.
        stroke = max(6, int(font.size * 0.11))
        line_y = y
        left_edge = x + box[0]
        for line in lines:
            line_box = draw.textbbox((0, 0), line, font=font, stroke_width=stroke, **_text_kwargs(line))
            line_width = line_box[2] - line_box[0]
            line_left = left_edge + (text_width - line_width) // 2
            # Ink top sits on line_y, so the stacked lines match the measured block height.
            draw_y = line_y - line_box[1]
            draw.text((line_left - line_box[0], draw_y), line, font=font, fill=WHITE + (255,),
                      stroke_width=stroke, stroke_fill=(16, 10, 20, 240), **_text_kwargs(line))
            words = card_words(line)
            if len(words) > 1:
                # Arabic reads right to left: the first word is the rightmost one.
                head = words[0]
                head_box = draw.textbbox((0, 0), head, font=font, stroke_width=stroke, **_text_kwargs(head))
                head_left = line_left + line_width - (head_box[2] - head_box[0]) - head_box[0]
                draw.text((head_left, draw_y), head, font=font, fill=palette["tag"] + (255,),
                          stroke_width=stroke, stroke_fill=(16, 10, 20, 240), **_text_kwargs(head))
            line_y += (line_box[3] - line_box[1]) + gap
    else:
        fill = WHITE if kind != "source" else (236, 236, 236)
        if len(lines) == 1:
            draw.text((x, y), text, font=font, fill=fill + (255,), **_text_kwargs(text))
        else:
            # A wrapped disclaimer line is stacked and centred inside the measured block.
            line_y = y
            for line in lines:
                line_box = draw.textbbox((0, 0), line, font=font, **_text_kwargs(line))
                line_width = line_box[2] - line_box[0]
                line_left = x + box[0] + (text_width - line_width) // 2
                draw.text((line_left - line_box[0], line_y - line_box[1]), line, font=font,
                          fill=fill + (255,), **_text_kwargs(line))
                line_y += (line_box[3] - line_box[1]) + gap

    if not decorations:
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return {"path": str(path), "kind": kind, "text": text, "size": size,
                "box": box, "panel": None, "font_px": font.size}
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
    photo: Path | None = None,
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
        content_offset = 0.0
        for index, (card, duration) in enumerate(zip(cards, seconds)):
            metrics.append(check_safe_area(card_png(card, work / f"qa-{index:02d}.png", lane)))
            segment = work / f"seg-{index:02d}.mp4"
            if needs_stock and card.get("kind") not in ("disclaimer", "source") and stock_index < len(clips):
                overlay_path = card_png(card, work / f"card-{index:02d}.png", lane)["path"]
                source = work / f"clip-{index:02d}.mp4"
                _run([
                    ffmpeg, "-y", "-stream_loop", "-1", "-i", str(clips[stock_index]),
                    "-t", f"{duration:.3f}", "-an", "-r", str(FPS),
                    "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(source),
                ], f"فشل تجهيز اللقطة {stock_index + 1}")
                stock_index += 1
                if card.get("countdown") or card.get("count_to"):
                    overlay_dir = overlay_frames(card, lane, duration, work, index, content_offset)
                    overlay_input = ["-framerate", str(FRAME_RATE), "-i", str(overlay_dir / "ov-%04d.png")]
                else:
                    overlay_input = ["-loop", "1", "-i", str(overlay_path)]
                _run([
                    ffmpeg, "-y", "-i", str(source), *overlay_input,
                    "-filter_complex",
                    "[1:v]format=rgba,fade=in:st=0:d=0.30:alpha=1[ov];[0:v][ov]overlay=0:0:format=auto:shortest=1[v]",
                    "-map", "[v]", "-t", f"{duration:.3f}", "-an", "-r", str(FPS),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(segment),
                ], f"فشل تركيب الكارت {index + 1}")
            else:
                frames_dir = animated_card_frames(card, lane, duration, work, index, photo=photo)
                _run([
                    ffmpeg, "-y", "-framerate", str(FRAME_RATE), "-i", str(frames_dir / "bg-%04d.png"),
                    "-t", f"{duration:.3f}", "-r", str(FPS), "-an",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(segment),
                ], f"فشل رندر الكارت {index + 1}")
            segments.append(segment)
            if card.get("kind") not in ("disclaimer", "source"):
                content_offset += duration

        first_frame = work / "first.png"
        _run([ffmpeg, "-y", "-ss", "0", "-i", str(segments[0]), "-frames:v", "1", str(first_frame)],
             "فشل التقاط أول إطار")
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
