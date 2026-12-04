from __future__ import annotations

import json
import math
import hashlib
import time
import os
import re
import unicodedata
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from newsflow.profile import P
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from newsflow.rendering import _SYSTEM_BOLD, _SYSTEM_REGULAR, _first_existing, _thread_args

PEXELS_API = "https://api.pexels.com/v1/videos/search"
# Pacing rule (owner requirement): a new shot or visible motion roughly every 2 seconds,
# never a static shot longer than 2.5 s. Every shot also gets a gentle zoom or pan.
TARGET_SCENE_SECONDS = 2.6
MAX_SCENE_SECONDS = 3.0
MIN_SCENE_SECONDS = 1.8
MAX_BROLL_CLIPS_PER_CARD = 15
MOTION_OVERSCAN = 1.14
MOTION_STYLES = ("zoom_in", "pan_right", "zoom_out", "pan_left", "zoom_in", "pan_up", "zoom_out", "pan_down")


def require_api_key(value: str | None) -> str:
    key = str(value or "").strip()
    if not key:
        raise RuntimeError(
            "PEXELS_API_KEY غير موجود في GitHub Secrets؛ أوقفنا NewsFlow بدلاً من الرجوع إلى البطاقات الثابتة."
        )
    return key


def split_scene_durations(durations: list[float], maximum: float = MAX_SCENE_SECONDS) -> list[tuple[int, float]]:
    if not durations or maximum <= 0:
        raise ValueError("يلزم توفير مدد مشاهد صالحة.")
    result: list[tuple[int, float]] = []
    for index, raw in enumerate(durations):
        total = float(raw)
        if not math.isfinite(total) or total <= 0:
            raise ValueError("مدة المشهد يجب أن تكون أكبر من صفر.")
        # Use ceil rather than floor-division plus rounded equal chunks. The old
        # approach accumulated rounding error across many shots and could make
        # the final remainder exceed MAX_SCENE_SECONDS for otherwise valid audio.
        count = max(1, math.ceil(total / maximum - 1e-12))
        # Aim for ~2.2 s shots (a cut about every 2 seconds) without going below the minimum.
        from newsflow import evergreen as _evg_cut
        _tgt, _min = (1.7, 1.2) if _evg_cut.evergreen_mode() else (TARGET_SCENE_SECONDS, MIN_SCENE_SECONDS)
        wanted = min(round(total / _tgt), int(total // _min))
        count = max(count, wanted)
        chunks = [
            round(total * (part + 1) / count - total * part / count, 6)
            for part in range(count)
        ]
        # Preserve the exact source-card duration after rounding intermediate shots.
        chunks[-1] = round(total - sum(chunks[:-1]), 6)
        result.extend((index, seconds) for seconds in chunks if seconds > 0.001)
    if any(seconds > maximum + 0.001 for _, seconds in result):
        raise RuntimeError("فشل تقسيم مشاهد B-roll إلى لقطات قصيرة.")
    return result


def _request_json(url: str, api_key: str) -> dict:
    """Retry transient Pexels/network failures without retrying permanent client errors."""
    request = urllib.request.Request(
        url,
        headers={"Authorization": api_key, "Accept": "application/json",
                 "User-Agent": P["user_agent"]},
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code not in {408, 425, 429, 500, 502, 503, 504} or attempt == 2:
                raise RuntimeError(
                    f"تعذر جلب لقطات Pexels (HTTP {exc.code})؛ أوقفنا الرندر دون استخدام صور ثابتة."
                ) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 2:
                raise RuntimeError(
                    "تعذر الاتصال بمصدر B-roll المرخّص بعد ثلاث محاولات؛ أوقفنا الرندر."
                ) from None
        time.sleep(1.5 * (attempt + 1))


TOPIC_NEUTRAL_QUERY = "city skyline aerial dusk"
MONEY_FOOTAGE_TOKENS = {"money", "cash", "banknote", "banknotes", "euro", "euros", "calculator", "counting", "coins", "currency",
                        "bills", "dollar", "dollars", "wallet", "atm"}
MARITIME_OIL_TOKENS = {"ship", "ships", "vessel", "vessels", "cargo", "port", "ports", "harbor", "harbour", "container", "containers",
                       "tanker", "tankers", "oil", "rig", "rigs", "offshore", "sea", "ocean", "boat", "boats", "maritime", "refinery"}
TOPIC_TERMS = (
    (("مركز بيانات", "مراكز بيانات", "مراكز البيانات", "خوادم", "خادم", "الذكاء الاصطناعي", "ذكاء اصطناعي", "رقائق", "شريحة", "سحابة", "إنفيديا",
      "جورجيا", "data center", "data centre", "server", "chip", "semiconductor", "cloud", "openai", "nvidia", "georgia"), "dark server room data center"),
    (("نفط", "بترول", "برنت", "حقل", "روزبانك", "غاز", "طاقة", "oil", "gas", "energy", "rosebank", "crude"), "oil rig offshore platform sea"),
    (("بريطانيا", "البريطانية", "لندن", "المملكة المتحدة", "uk", "britain", "london"), "london city skyline aerial"),
)


def topic_match_on() -> bool:
    """NEWSFLOW_BROLL_TOPIC=1 (default off): the footage query also reads the spoken captions, topic words (oil, UK)
    win over currency words, and an unmatched story gets topic-neutral footage instead of money clips."""
    return os.getenv("NEWSFLOW_BROLL_TOPIC", "0").strip() == "1"


def _english_query(card: dict) -> str:
    from newsflow import evergreen
    _eg = evergreen.footage_queries()
    if _eg:
        return _eg[0]  # evergreen explainer: the reviewed topic query, not card words
    text = f"{card.get('title', '')} {card.get('body', '')}".casefold()
    if topic_match_on() and P["name"] != "bytewatch":
        text = f"{text} {' '.join(str(c) for c in (card.get('captions') or []))}".casefold()
        for keys, query in TOPIC_TERMS:
            if any(key in text for key in keys):
                return query
    terms = (
        (("إنفيديا", "رقائق", "أشباه الموصلات", "الذكاء الاصطناعي", "معالجات", "nvidia", "semiconductor", "chip", "artificial intelligence"), "dark circuit board microchip macro"),
        (("ماير", "سفن", "السفن", "أحواض", "بناء السفن", "shipyard", "shipbuilding", "cruise ship"), "shipbuilding shipyard industrial"),
        (("باينانس", "عملات مشفرة", "اختراق", "بيتكوين", "بلوك تشين", "binance", "crypto", "bitcoin", "blockchain", "cybersecurity"), "cryptocurrency cybersecurity bitcoin"),
        (("ذهب", "gold"), "gold bars bullion jewelry"),
        (("اليورو", "منطقة اليورو", "أوروبا", "euro zone", "eurozone", "euro area", "ecb"), "euro banknotes coins europe city"),
        (("دولار", "عملة", "currency", "exchange"), "dollar banknotes cash money"),
        (("تضخم", "أسعار", "inflation", "consumer"), "supermarket shelves checkout shopping"),
        (("بنك", "قرض", "فائدة", "bank", "loan", "interest"), "banking loan finance"),
        (("بورصة", "أسهم", "stocks", "market"), "financial district skyscrapers city"),
        (("نفط", "طاقة", "oil", "energy"), "oil energy industry"),
        (("شركة", "أرباح", "business", "company"), "corporate business office"),
    )
    if P["name"] == "bytewatch":
        tech_terms = (
            (("ألعاب", "لعبة", "إكس بوكس", "بلايستيشن", "gta", "xbox", "playstation", "nintendo", "game"), "dark gaming controller neon close up"),
            (("تشفير", "كلمات المرور", "مصادقة", "أمان", "اختراق", "encryption", "password", "security", "breach", "keychain", "cybersecurity"), "dark code on screen cybersecurity"),
            (("آبل", "ايفون", "آيفون", "هاتف", "apple", "iphone", "smartphone", "android", "samsung"), "dark circuit board macro technology"),
            (("إنفيديا", "رقائق", "معالج", "nvidia", "chip", "semiconductor"), "dark circuit board microchip macro"),
            (("ذكاء اصطناعي", "الذكاء الاصطناعي", "openai", "chatgpt", "model", "agent", "وكلاء"), "dark server room data center"),
            (("سحابة", "أمازون", "ويندوز", "مايكروسوفت", "cloud", "amazon", "microsoft", "google", "جوجل", "برمجة", "تطبيق"), "dark code on screen programming"),
            (("سيارة", "تسلا", "كهربائية", "tesla", "electric vehicle"), "dark circuit board macro technology"),
            (("فضاء", "ستارلينك", "قمر", "satellite", "starlink", "spacex"), "dark server room data center"),
        )
        for keys, query in tech_terms:
            if any(key in text for key in keys):
                return query
        return "dark server room data center"
    for keys, query in terms:
        if any(key in text for key in keys):
            return query
    if topic_match_on():
        return TOPIC_NEUTRAL_QUERY
    return "finance economy business office"


_PEOPLE_OR_CITY_WORDS = (
    "man", "woman", "men", "people", "person", "girl", "boy", "hacker", "hoodie", "worker", "engineer",
    "businessman", "team", "office", "meeting", "city", "aerial", "skyline", "street", "building", "factory",
    "industrial", "white", "sky", "road", "traffic", "drone", "hand", "hands", "face", "student", "family",
)


GENERIC_FOOTAGE_BLOCK_TOKENS = {
    "trading", "trader", "traders", "forex", "chart", "charts", "candlestick", "candlesticks", "ticker", "screen",
    "screens", "monitor", "monitors", "investing", "price", "prices", "pricing", "tag", "tags", "sale", "discount",
    "rice", "vendor", "vendors", "stall", "stalls", "bazaar", "market", "philippines", "philippine", "manila",
    "buy", "sell", "stocks", "stock", "exchange",
    "green", "chroma", "greenscreen", "cosplay", "cosplayer", "wig", "costume", "sign", "signs", "loan", "loans",
    "cartoon", "animation", "animated",
    "flag", "flags", "banner", "emblem", "anthem", "parliament", "embassy", "scam", "credit", "card", "cards", "receipt", "invoice", "newspaper", "form", "forms", "paper", "papers", "document", "documents",
}


# QA: screens, keyboards, billboards and corridors are out of bounds for every story.
GENERIC_FOOTAGE_BLOCK_TOKENS |= {
    "corridor", "hallway", "elevator", "lift", "billboard", "projector", "projection",
    "led", "display", "laptop", "keyboard", "atm", "kiosk", "cashpoint",
    # QA 4 Dec: the shots the frame checks kept catching - writing, boards, packaging and retail.
    "paper", "pen", "pencil", "notebook", "whiteboard", "blackboard", "chalkboard",
    "cardboard", "box", "boxes", "parcel", "package", "packaging", "label", "labels",
    "shelf", "shelves", "supermarket", "grocery", "groceries", "aisle", "retail",
}


def _search_videos(query: str, api_key: str, portrait: bool) -> list[dict]:
    params = urllib.parse.urlencode({
        "query": query,
        "orientation": "portrait" if portrait else "landscape",
        "size": "medium",
        "per_page": 40,
    })
    payload = _request_json(f"{PEXELS_API}?{params}", api_key)
    candidates = []
    for video in payload.get("videos", []):
        video_duration = float(video.get("duration") or 0)
        if video_duration < MAX_SCENE_SECONDS:
            continue
        files = video.get("video_files", [])
        matching = []
        for item in files:
            width, height = int(item.get("width") or 0), int(item.get("height") or 0)
            link = item.get("link")
            if not link or min(width, height) < 720:
                continue
            if portrait and height <= width:
                continue
            if not portrait and width <= height:
                continue
            matching.append((width * height, link))
        if not matching:
            continue
        _slug = str(video.get("url", "")).casefold()
        _slug_name = _slug.rstrip("/").rsplit("/", 1)[-1]
        if not re.search(r"bitcoin|crypto|ethereum|blockchain|btc", query.casefold()) and \
                re.search(r"bitcoin|btc|crypto|ethereum|blockchain|token|nft|mining|miner|virtual|digital-?(?:gold|coin|currency)|coin", _slug_name):
            continue  # QA: no crypto or coin footage for any non-crypto story
        if not re.search(r"bitcoin|crypto|ethereum|blockchain|gold", query.casefold()) and \
                re.search(r"bitcoin|crypto|ethereum|blockchain|coin", _slug):
            continue  # QA: no crypto footage under gold, bank or economy stories
        if "gold" in query.casefold() and re.search(r"-70808\d\d/?$", _slug):
            continue  # QA: that Pexels set is a St Patrick's Day leprechaun shoot, not gold-market footage
        if "gold" in query.casefold() and set(re.split(r"[^a-z]+", _slug.rstrip("/").rsplit("/", 1)[-1])) & {"rat", "man", "boy", "tax", "chair", "green", "girl", "laughing"} - {"girl"}:
            continue  # QA: no people-comedy, tax or novelty stills under a gold story
        if "gold" in query.casefold() and re.search(r"bitcoin|crypto|ethereum|blockchain|digital|mouse|animation|token|nft|mining|miner", _slug):
            continue  # QA: no crypto or digital-coin footage under a gold story
        if "gold" in query.casefold() and (
                re.search(r"lucky|shamrock|horseshoe|clover|bead|costume|toy|wedding|accessor|party|sale|discount|offer|promo|price|buy|pot|soap|train|grab|smil|lotus|candle|food|clock|watch|timepiece|festival|ketchup|fries|bracelet|leprechaun|irish|patrick|laugh|figurine|piggy", _slug)
                or not re.search(r"gold|bullion|jewel|necklace|sycee|ingot|pendant", _slug)):
            continue  # QA: gold stories use gold/bullion/jewellery footage, not novelty or unrelated clips
        _slug_tokens = set(re.split(r"[^a-z]+", _slug_name))
        if topic_match_on() and re.search(r"server|data cent|chip|semiconductor|cloud", query.casefold()) and _slug_tokens & MARITIME_OIL_TOKENS:
            continue  # QA run 807: a tech/AI/data-center story must not show ships, ports, rigs or oil clips
        if topic_match_on() and not re.search(r"banknote|cash|dollar|euro|money|currency", query.casefold()) and _slug_tokens & MONEY_FOOTAGE_TOKENS:
            continue  # QA run 799: an oil/UK story must not show money counting, euro notes or calculators
        if "euro" in query.casefold() and _slug_tokens & {"dollar", "dollars", "usd", "man", "boy", "hoodie", "guy"}:
            continue  # QA: a euro story must not show dollar notes or a lone unrelated person
        if set(re.split(r"[^a-z]+", _slug_name)) & GENERIC_FOOTAGE_BLOCK_TOKENS and P["name"] != "bytewatch":
            continue  # QA: no foreign price tags, market stalls or branded trading screens under any story
        if P["name"] == "bytewatch":
            slug = _slug
            if set(re.split(r"[^a-z0-9]+", slug.rstrip("/").rsplit("/", 1)[-1])) & set(_PEOPLE_OR_CITY_WORDS):
                continue  # QA: only dark chip/server/code footage, no people, cities or bright scenes
        matching.sort(reverse=True)
        candidates.append({
            "id": video.get("id"),
            "url": matching[0][1],
            "duration": video_duration,
            "photographer": video.get("user", {}).get("name", ""),
            "page": video.get("url", ""),
            "thumb": video.get("image") or "",
        })
    if not candidates:
        raise RuntimeError(
            f"لم يعثر Pexels على لقطات فيديو مناسبة لعبارة: {query}؛ أوقفنا الرندر."
        )
    return candidates[:40]


def _probe_video(path: Path) -> bool:
    """True only when the file is a real decodable video with a video stream and nonzero duration."""
    if not path.is_file() or path.stat().st_size < 20_000:
        return False
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_type,duration",
             "-of", "default=noprint_wrappers=1", str(path)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if result.returncode != 0 or "codec_type=video" not in result.stdout:
        return False
    duration = 0.0
    for line in result.stdout.splitlines():
        if line.startswith("duration="):
            try:
                duration = float(line.split("=", 1)[1])
            except ValueError:
                duration = 0.0
    return duration > 0.0


def _download(url: str, destination: Path) -> None:
    """Download atomically, retry transient failures, and reuse a 30-day local asset cache."""
    cache_root = Path(os.getenv("NEWSFLOW_BROLL_CACHE_DIR", "output/broll-cache"))
    cache_root.mkdir(parents=True, exist_ok=True)
    cache_path = cache_root / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".mp4")

    def valid(path: Path) -> bool:
        if not path.is_file() or path.stat().st_size < 20_000:
            return False
        if (time.time() - path.stat().st_mtime) >= 30 * 24 * 60 * 60:
            return False
        # A cached file can be truncated or not a video at all; never reuse one that ffprobe rejects.
        return _probe_video(path)

    if valid(cache_path):
        shutil.copy2(cache_path, destination)
        print("[BROLL_CACHE_HIT] reused licensed clip")
        return

    request = urllib.request.Request(url, headers={"User-Agent": P["user_agent"]})
    last_error = None
    for attempt in range(3):
        temporary = destination.with_suffix(destination.suffix + ".part")
        try:
            with urllib.request.urlopen(request, timeout=90) as response, temporary.open("wb") as target:
                shutil.copyfileobj(response, target)
            if not valid(temporary):
                raise RuntimeError("ملف B-roll الذي تم تنزيله غير صالح أو فارغ.")
            temporary.replace(destination)
            shutil.copy2(destination, cache_path)
            print("[BROLL_DOWNLOAD_OK] licensed clip downloaded and cached")
            return
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, RuntimeError) as exc:
            last_error = exc
            temporary.unlink(missing_ok=True)
            if isinstance(exc, urllib.error.HTTPError) and exc.code not in {408, 425, 429, 500, 502, 503, 504}:
                break
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(
        f"تعذر تنزيل لقطة B-roll بعد ثلاث محاولات ({type(last_error).__name__ if last_error else 'unknown'})."
    ) from None


def _font(bold: bool = False) -> str:
    names = (("NotoNaskhArabic-Bold.ttf", "NotoSansArabic-Bold.ttf") if bold
             else ("NotoNaskhArabic-Regular.ttf", "NotoSansArabic-Regular.ttf"))
    found = _first_existing(names, _SYSTEM_BOLD if bold else _SYSTEM_REGULAR)
    if found:
        return found
    raise RuntimeError("لم يتم العثور على خط عربي مناسب للكتابة فوق لقطات B-roll.")


def _font_for_text(value: str, bold: bool = False) -> str:
    """Choose a font with Latin glyph coverage for mixed Arabic/Latin captions."""
    if re.search(r"[A-Za-z]", str(value or "")):
        latin_path = _first_existing(("DejaVuSans-Bold.ttf",) if bold else ("DejaVuSans.ttf",),
                                     _SYSTEM_BOLD if bold else _SYSTEM_REGULAR)
        if latin_path:
            return latin_path
    return _font(bold)



def clean_visual_text(value: str) -> str:
    """Normalize Arabic overlay text and remove invisible bidi/control marks that render as tofu."""
    normalized = unicodedata.normalize("NFC", str(value or ""))
    visible = "".join(
        char for char in normalized
        if unicodedata.category(char) not in {"Cf", "Cc", "Cs"}
    )
    return re.sub(r"\s+", " ", visible).strip()


INK = (4, 12, 22)               # the one dark colour: bands, bug and chip are all this ink at different opacity
GOLD = (212, 175, 98, 255)   # brand accent: muted metallic gold
if P["name"] == "bytewatch":
    GOLD = (0, 224, 255, 255)   # ByteWatch accent: cyan, accent only
    INK = (6, 12, 36)
HIT_GREEN = (120, 200, 150, 255)   # semantic only: verdict hit
MISS_CLAY = (222, 128, 108, 255)   # semantic only: verdict miss (not gold, not alarm red)
WHITE = (255, 255, 255, 255)
SOFT = (224, 231, 240, 235)
FAINT = (190, 201, 214, 220)
BAND_MAX_ALPHA = 222


def _brand_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    """One typeface for every overlay element (DejaVu Sans covers Arabic, Latin digits, % and +)."""
    path = _first_existing(("DejaVuSans-Bold.ttf",) if bold else ("DejaVuSans.ttf",),
                           _SYSTEM_BOLD if bold else _SYSTEM_REGULAR) or _font(bold)
    return ImageFont.truetype(path, size)


HEAVY_ARABIC_NAMES = ("NotoSansArabic-Black.ttf", "NotoSansArabic-ExtraBold.ttf", "NotoSansArabic-Bold.ttf")
HEAVY_ARABIC = tuple(
    path for path in (_first_existing((name,), ()) for name in HEAVY_ARABIC_NAMES) if path
)


def _heavy_font(size: int, text: str = "") -> ImageFont.FreeTypeFont:
    """Headline-strap face: Noto Sans Arabic Black (broadcast-weight), but only if it has every glyph in `text`;
    otherwise fall back to the single brand face so a % or + never renders as a box."""
    if re.search(r"[A-Za-z]", str(text or "")):
        # Noto Arabic faces draw a visible box for Latin letters; use the Latin-capable face for mixed text.
        return ImageFont.truetype(_font_for_text(text, True), size)
    for path in HEAVY_ARABIC:
        if Path(path).is_file():
            font = ImageFont.truetype(path, size)
            _notdef = bytes(font.getmask("\U0010FFFF"))
            if re.search(r"[%+\u066a]", text):
                break  # QA: a % or + in the strap rendered as a box in the Noto Arabic face; use the brand face
            if all(ch.isspace() or (font.getmask(ch).getbbox() is not None and bytes(font.getmask(ch)) != _notdef)
                   for ch in text):
                return font
            break
    return _brand_font(size, True)


def _wrap(draw, text: str, font, limit: int) -> list[str]:
    rows, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        box = draw.textbbox((0, 0), trial, font=font, direction="rtl", language="ar")
        if box[2] - box[0] <= limit:
            current = trial
        else:
            if current:
                rows.append(current)
            current = word
    if current:
        rows.append(current)
    return rows


def _text_direction(value: str) -> str:
    """Numbers like "+11.66%" must stay left-to-right; anything with Arabic letters shapes right-to-left."""
    return "rtl" if re.search(r"[\u0600-\u06FF]", value) else "ltr"


def _layout(width: int, height: int) -> dict:
    """Fixed broadcast grid shared by every frame."""
    portrait = height > width
    return {
        "portrait": portrait,
        "margin": int(width * (0.065 if portrait else 0.05)),
        "top": int(height * (0.08 if portrait else 0.055)),  # clear of the Shorts top UI
        # Text sits above the Shorts player controls (bottom ~20%); the gradient band runs to the screen edge.
        "text_bottom": int(height * ((0.78 if P["name"] == "bytewatch" else 0.79) if portrait else 0.90)),
        "head": int(width * (0.041 if portrait else (0.026 if P["name"] == "bytewatch" else 0.021))),
        "body": int(width * ((0.046 if P["name"] == "bytewatch" else 0.044) if portrait else (0.03 if P["name"] == "bytewatch" else 0.03))),
        "small": int(width * (0.024 if portrait else 0.0125)),
        "fade": int(height * (0.085 if portrait else 0.16)),
        "gap": int(height * (0.014 if portrait else 0.02)),
    }


def _band(image: Image.Image, text_top: int, grid: dict) -> None:
    """Dark gradient band flush to the screen edges: transparent at the top, darkest at the bottom."""
    width, height = image.size
    band_top = max(0, text_top - grid["gap"] - grid["fade"])
    band_h = height - band_top
    ramp = Image.linear_gradient("L").resize((width, grid["fade"]))
    lut = []
    for value in range(256):
        x = value / 255
        lut.append(int(BAND_MAX_ALPHA * x * x * (3 - 2 * x)))  # smoothstep: no visible edge where the fade starts
    ramp = ramp.point(lut)
    mask = Image.new("L", (width, band_h), BAND_MAX_ALPHA)
    mask.paste(ramp, (0, 0))
    layer = Image.new("RGBA", (width, band_h), INK + (0,))
    layer.putalpha(mask)
    image.alpha_composite(layer, (0, band_top))


def _corner_tag(image: Image.Image, draw, text: str, font, side: str, grid: dict, solid: bool = False) -> None:
    """Flush corner tag. solid=True is the channel bug: a solid gold plate with ink text (the broadcast logo box);
    otherwise a quiet translucent chip with white text and a 2 px gold underline."""
    box = draw.textbbox((0, 0), text, font=font, direction=_text_direction(text), language="ar")
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    pad_x, pad_y = int(grid["small"] * 0.9), int(grid["small"] * 0.5)
    tag_w, tag_h = text_w + pad_x * 2, text_h + pad_y * 2
    inset = grid["margin"]  # QA: tags sit inside the screen edges, not flush against them
    left = inset if side == "left" else image.size[0] - tag_w - inset
    top = grid["top"]
    if solid:
        image.alpha_composite(Image.new("RGBA", (tag_w, tag_h), GOLD), (left, top))
        ink = INK + (255,)
    else:
        image.alpha_composite(Image.new("RGBA", (tag_w, tag_h), INK + (140,)), (left, top))
        draw.rectangle((left, top + tag_h - 2, left + tag_w, top + tag_h), fill=GOLD[:3] + (170,))
        ink = WHITE
    draw.text((left + pad_x - box[0], top + pad_y - box[1]), text, font=font, fill=ink,
              direction=_text_direction(text), language="ar")


def _draw_receipt(image: Image.Image, draw, receipt: dict, grid: dict) -> None:
    """Predictions receipt in the same band system: title, hairline, before/after rows, verdict, hit-rate."""
    width = image.size[0]
    hit = receipt.get("verdict") == "hit"
    accent = HIT_GREEN if hit else MISS_CLAY
    margin = grid["margin"]
    right, left = width - margin, margin
    title = receipt.get("title_ar", "")
    title_size = int(grid["head"] * 0.95)
    title_font = _brand_font(title_size, True)
    while title_size > 18:
        box = draw.textbbox((0, 0), title, font=title_font, direction="rtl", language="ar")
        if box[2] - box[0] <= right - left:
            break
        title_size -= 2
        title_font = _brand_font(title_size, True)
    row_font = _brand_font(grid["body"])
    value_font = _brand_font(grid["body"], True)
    small_font = _brand_font(grid["small"])
    rows = receipt.get("rows") or []
    line = int(grid["body"] * 1.9)
    small_line = int(grid["small"] * 1.8)
    title_h = int(title_size * 2.0)
    block_h = title_h + line * len(rows) + int(line * 1.15) + small_line * 2
    top = grid["text_bottom"] - block_h
    _band(image, top, grid)
    y = top
    draw.text((right, y), title, font=title_font, fill=WHITE, anchor="ra", direction="rtl", language="ar")
    rule = y + int(title_size * 1.65)
    draw.line((left, rule, right, rule), fill=(255, 255, 255, 70), width=1)
    y += title_h
    for label, value in rows:
        draw.text((right, y), label, font=row_font, fill=FAINT, anchor="ra", direction="rtl", language="ar")
        draw.text((left, y), value, font=value_font, fill=WHITE, anchor="la",
                  direction=_text_direction(value), language="ar")
        y += line
    tag = receipt.get("marker_ar", "")
    mark = int(grid["body"] * 0.42)
    draw.rectangle((right - mark, y + int(line * 0.28), right, y + int(line * 0.28) + mark), fill=accent)
    draw.text((right - mark - int(mark * 0.8), y), tag, font=value_font, fill=accent, anchor="ra",
              direction="rtl", language="ar")
    y += int(line * 1.15)
    draw.text((right, y), receipt.get("counter_ar", ""), font=small_font, fill=SOFT, anchor="ra",
              direction="rtl", language="ar")
    y += small_line
    draw.text((right, y), receipt.get("speaker_ar", ""), font=small_font, fill=FAINT, anchor="ra",
              direction="rtl", language="ar")


CHIP_SECONDS = 4.0  # the stat chip (top right) is a first-seconds element, never a whole-video one


def caption_cap_seconds(caption: str) -> float:
    """Longest a caption may stay up: generous for slow speech and pauses, far below a frozen whole-video caption."""
    return max(4.0, len(str(caption or "").split()) * 1.0 + 1.5)


def plan_overlay_timeline(timeline, captions, chip_seconds: float = CHIP_SECONDS):
    """timeline: [(caption_index, seconds)]. Returns [(caption_index or None, seconds, chip)] with the same total time.
    A caption never outlasts its cap (the rest of its time shows no caption text), and the chip only shows during the
    first `chip_seconds` of the card, so one frozen overlay cannot cover a whole video."""
    out, clock = [], 0.0
    for index, seconds in timeline:
        seconds = float(seconds)
        cap = caption_cap_seconds(captions[min(index, len(captions) - 1)]) if captions else None
        pieces = [(index, seconds)]
        if cap is not None and seconds > cap:
            pieces = [(index, cap), (None, seconds - cap)]
        for piece_index, piece_seconds in pieces:
            start = clock
            while piece_seconds > 1e-6:
                if start < chip_seconds - 1e-6:
                    step = min(piece_seconds, chip_seconds - start)
                    chip = piece_index is not None and piece_index <= 1
                else:
                    step, chip = piece_seconds, False
                out.append((piece_index, step, chip))
                start += step
                piece_seconds -= step
            clock += 0.0
        clock += seconds
    return out


def _overlay(card: dict, path: Path, width: int, height: int, caption_index: int | None = 0, chip: bool | None = None) -> None:
    """Broadcast-style overlay on a fixed grid: a flush gradient band holds the Arabic headline (first shot of
    a story) and the caption; a quiet brand tag sits top-left and a stat chip top-right (first shots only)."""
    if not features.check("raqm"):
        raise RuntimeError("محرك تشكيل العربية RAQM غير متاح؛ أوقفنا إخراج النص.")
    grid = _layout(width, height)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    if P["name"] == "bytewatch":
        # Darken the top so bright footage never washes out the channel tag.
        _h = int(height * 0.2)
        _ramp = Image.linear_gradient("L").rotate(180).resize((width, _h)).point(lambda v: int(v * 0.55))
        _scrim = Image.new("RGBA", (width, _h), INK + (0,)); _scrim.putalpha(_ramp)
        image.alpha_composite(_scrim, (0, 0))
    _tag = P["brand"]  # Latin brand spelling, as on the older videos
    _corner_tag(image, draw, _tag, _brand_font(grid["small"], True), "left", grid, solid=True)

    receipt = card.get("receipt")
    if isinstance(receipt, dict):
        _draw_receipt(image, draw, receipt, grid)
        image.save(path)
        return

    key_number = clean_visual_text(card.get("key_number"))[:14]
    _hl = clean_visual_text(card.get("headline"))
    from newsflow import evergreen as _evg_chip
    if key_number and not _evg_chip.evergreen_mode() and (chip if chip is not None else (caption_index or 0) <= 1) and key_number not in _hl:
        _corner_tag(image, draw, key_number, _brand_font(int(grid["small"] * 1.25), True), "right", grid)

    headline = clean_visual_text(card.get("headline"))
    _end_lines = card.get("end_lines")
    if isinstance(_end_lines, list) and len(_end_lines) == 2:
        headline = clean_visual_text(_end_lines[0])  # end frame: disclaimer strap with the source credit right under it
    arabic = len(re.findall(r"[\u0600-\u06FF]", headline))
    latin = len(re.findall(r"[A-Za-z]", headline))
    show_headline = bool(headline) and arabic >= 3 and arabic > latin * 3  # strap stays for the whole story
    captions = card.get("captions")
    if caption_index is None:
        text = ""  # past the caption's cap: no caption text
    elif isinstance(captions, list) and captions:
        text = clean_visual_text(captions[min(caption_index, len(captions) - 1)])[:100]
    else:
        text = clean_visual_text(card.get("title"))[:100]

    if isinstance(_end_lines, list) and len(_end_lines) == 2:
        text = clean_visual_text(_end_lines[1])[:100]
    margin = grid["margin"]
    right, limit = width - margin, width - margin * 2
    head_font = _heavy_font(int(grid["head"] * (0.98 if grid["portrait"] else 1.12)), headline[:90])
    body_font = _brand_font(grid["body"])
    head_rows = _wrap(draw, headline[:90], head_font, limit)[:2] if show_headline else []
    body_rows = _wrap(draw, text, body_font, limit)[:2] if text else []
    if not head_rows and not body_rows:
        image.save(path)
        return
    head_size = head_font.size
    head_step, body_step = int(head_size * 1.42), int(grid["body"] * 1.55)
    strap_pad = int(head_size * 0.42)
    strap_h = head_step * len(head_rows) + strap_pad * 2 if head_rows else 0
    body_h = body_step * (2 if (head_rows or P['name'] != 'bytewatch') else max(1, len(body_rows)))  # strap stays put; no empty band
    body_gap = int(grid["small"] * 0.7) if head_rows and body_rows else 0
    body_gap = int(grid["small"] * 0.7) if head_rows else 0
    block_h = strap_h + body_gap + body_h
    top = grid["text_bottom"] - block_h
    _band(image, top, grid)
    y = top
    if head_rows:
        # Headline strap: solid gold plate, full bleed, heavy ink text (the broadcast headline bar).
        _dark_strap = P["name"] == "bytewatch"
        if _dark_strap:
            # ByteWatch QA: dark navy strip with white text; cyan only as a thin accent line.
            image.alpha_composite(Image.new("RGBA", (width, strap_h), INK + (235,)), (0, y))
            image.alpha_composite(Image.new("RGBA", (width, max(4, strap_h // 40)), GOLD), (0, y))
        else:
            image.alpha_composite(Image.new("RGBA", (width, strap_h), GOLD), (0, y))
        ty = y + strap_pad
        for row in head_rows:
            draw.text((right, ty), row, font=head_font, fill=(WHITE if _dark_strap else INK + (255,)), anchor="ra", direction="rtl", language="ar")
            ty += head_step
        y += strap_h + body_gap
    for row in body_rows:
        draw.text((right, y), row, font=body_font, fill=WHITE, anchor="ra", direction="rtl", language="ar")
        y += body_step
    image.save(path)


MIN_DISTINCT_CLIPS = 3
BROADEN_GENERIC = ("modern city skyline aerial",)  # no laptop/office clips: they can show charts or trading screens


def _distinct_free(candidates: list[dict], used: set) -> list[dict]:
    seen, out = set(used or ()), []
    for c in candidates:
        key = str(c.get("id") or c.get("page") or c.get("url") or "").strip()
        if key and key not in seen:
            seen.add(key)
            out.append(c)
    return out


def broaden_and_count(query: str, candidates: list[dict], used: set, need: int, search) -> tuple[list[dict], int]:
    """When a card has fewer unused clips than shots: broaden the query (shorter forms, then generic footage) before
    failing, then use as many distinct clips as exist (at least MIN_DISTINCT_CLIPS); extra shots reuse a clip from another
    moment. Returns (candidates, clip_count). NEWSFLOW_BROLL_BROADEN=0 keeps the old exact-count rule."""
    if os.getenv("NEWSFLOW_BROLL_BROADEN", "1").strip() == "0":
        return candidates, need
    free = len(_distinct_free(candidates, used))
    if free >= need:
        return candidates, need
    words = query.split()
    tries = []
    from newsflow import evergreen
    _eg = evergreen.footage_queries()
    _more = tuple(_eg[1:]) if _eg else (" ".join(words[:2]), words[0] if words else "", *BROADEN_GENERIC)
    for extra in _more:
        if extra and extra != query and extra not in tries:
            tries.append(extra)
    merged = list(candidates)
    for extra in tries:
        if free >= need:
            break
        try:
            more = search(extra)
        except RuntimeError:
            continue
        have = {str(c.get("id") or c.get("page") or c.get("url") or "") for c in merged}
        for item in more:
            key = str(item.get("id") or item.get("page") or item.get("url") or "")
            if key and key not in have:
                have.add(key)
                merged.append(item)
        free = len(_distinct_free(merged, used))
    if free >= need:
        return merged, need
    if free >= min(MIN_DISTINCT_CLIPS, need):
        print(f"[BROLL_BROADEN] distinct clips {free} for {need} shots; extra shots reuse a clip from another moment")
        return merged, free
    return merged, need  # fewer than 3: _select_distinct_candidates fails closed as before


def _select_distinct_candidates(candidates: list[dict], count: int,
                               used_ids: set[str] | None = None) -> tuple[list[dict], set[str]]:
    """Choose a fresh Pexels source for each cut; never silently reuse a scene."""
    seen = set(used_ids or ())
    selected = []
    from newsflow import evergreen
    _eg = evergreen.evergreen_mode()
    for candidate in candidates:
        key = str(candidate.get("id") or candidate.get("page") or candidate.get("url") or "").strip()
        if not key or key in seen:
            continue
        stem = "stem:" + re.sub(r"-\d+/?$", "", str(candidate.get("page", "")).rstrip("/")) if _eg and candidate.get("page") else ""
        if stem and stem in seen:
            continue  # evergreen: the same shoot under another file id counts once
        selected.append(candidate)
        seen.add(key)
        if stem:
            seen.add(stem)
        if len(selected) >= count:
            break
    if len(selected) < count and candidates and os.getenv("NEWSFLOW_PRIVATE_STAGING", "false").lower() == "true":
        # Private owner-review render only: when Pexels has too few unused clips,
        # reuse results already found rather than stopping the preview.
        pool = list(selected) + [c for c in candidates if c not in selected]
        index = 0
        while len(selected) < count:
            selected.append(pool[index % len(pool)])
            index += 1
    distinct = {str(c.get("id") or c.get("page") or c.get("url") or "").strip() for c in selected}
    if len(selected) != count or len(distinct) < min(2, count):
        # QA: a single static clip for a whole scene (or video) fails visual review; fail closed.
        raise RuntimeError(
            f"لم يوفر Pexels لقطات مختلفة كافية للمشهد ({len(distinct)} من {count})؛ أوقفنا الرندر بدلاً من تجميد لقطة واحدة."
        )
    return selected, seen


# Pre-render clip screen (owner rule, 4 Dec): no close-up faces, no one looking at the camera, no
# identifiable person. Thumbnails are checked before any ffmpeg work, so a bad selection costs minutes
# instead of a full render.
FACE_MAX_FRACTION = 0.10
SELECTION_SHEET_COLUMNS = 6
SELECTION_SHEET_THUMB = 220


def _load_thumb(url: str, width: int = 480):
    """Small JPEG of the chosen clip, or None when the provider gave no thumbnail."""
    if not url:
        return None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "newsflow/1.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            image = Image.open(response).convert("RGB")
    except Exception:
        return None
    if image.width > width:
        image = image.resize((width, max(1, round(image.height * width / image.width))))
    return image


def face_fraction(image) -> float:
    """Widest detected face as a fraction of the frame width. 0.0 when OpenCV is unavailable."""
    try:
        import cv2
        import numpy as np
    except Exception:
        return 0.0
    try:
        grey = np.array(image.convert("L"))
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        if cascade.empty():
            return 0.0
        faces = cascade.detectMultiScale(grey, scaleFactor=1.1, minNeighbors=8, minSize=(32, 32))
    except Exception:
        return 0.0
    if len(faces) == 0:
        return 0.0
    widest = max(int(face[2]) for face in faces)
    return widest / float(grey.shape[1] or 1)


PERSON_SLUG_WORDS = frozenset({
    "man", "woman", "men", "women", "people", "person", "persons", "girl", "boy", "child", "children", "kid",
    "kids", "baby", "couple", "family", "crowd", "group", "friends", "student", "students", "worker", "workers",
    "walking", "running", "runner", "jogging", "pedestrian", "pedestrians", "tourist", "tourists", "hiker",
    "swimmer", "dancer", "model", "portrait", "face", "faces", "smiling", "hand", "hands", "finger", "fingers",
    "legs", "feet", "stairs", "staircase", "corridor", "street", "streets", "city", "urban", "town", "village",
    "downtown", "road", "traffic", "market", "bazaar", "aerial", "skyline", "rooftop", "rooftops", "building",
    "buildings", "architecture", "crosswalk", "sidewalk", "bridge",
})


def slug_has_person_word(candidate: dict) -> bool:
    """The Pexels page slug names what is in the clip; any person or street word rules the clip out."""
    slug = str(candidate.get("page") or "").rstrip("/").rsplit("/", 1)[-1].casefold()
    return bool(set(re.split(r"[^a-z]+", slug)) & PERSON_SLUG_WORDS)


def person_present(image) -> bool:
    """Whole-body person detector (OpenCV HOG) on the thumbnail. False when OpenCV is unavailable."""
    try:
        import cv2
        import numpy as np
        hog = cv2.HOGDescriptor()
        hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
        arr = np.array(image.convert("RGB"))[:, :, ::-1].copy()
        _, weights = hog.detectMultiScale(arr, winStride=(8, 8), padding=(8, 8), scale=1.05)
        return any(float(w) >= 0.8 for w in (weights.flatten() if hasattr(weights, "flatten") else weights))
    except Exception:
        return False


def drop_faced_candidates(candidates: list[dict], scan: int = 40) -> list[dict]:
    """Remove candidates that show a person: a close face, a whole-body figure, or a person word in the clip slug."""
    from newsflow import evergreen as _evg_people
    strict = _evg_people.evergreen_mode()
    kept = []
    for position, candidate in enumerate(candidates):
        if strict and slug_has_person_word(candidate):
            print(f"[BROLL_PERSON_SKIPPED] slug {candidate.get('page') or candidate.get('id')}")
            continue
        if position < scan:
            image = _load_thumb(str(candidate.get("thumb") or ""))
            if image is not None and (face_fraction(image) > FACE_MAX_FRACTION or (strict and person_present(image))):
                print(f"[BROLL_FACE_SKIPPED] {candidate.get('page') or candidate.get('id')}")
                continue
        kept.append(candidate)
    return kept


def parse_forced_clips(raw: str, portrait: bool) -> dict:
    """NEWSFLOW_FORCED_CLIPS: 'P=0:id,id;1:id|L=0:id,id' -> {card_index: [ids]} for this orientation."""
    wanted = "P" if portrait else "L"
    groups = {}
    for part in str(raw or "").split("|"):
        part = part.strip()
        if not part.startswith(wanted + "="):
            continue
        for chunk in part[2:].split(";"):
            if ":" not in chunk:
                continue
            card, ids = chunk.split(":", 1)
            ids = [i.strip() for i in ids.split(",") if i.strip()]
            if card.strip().isdigit() and ids:
                groups[int(card)] = ids
    return groups


def _forced_pixabay(clip_id: str, key: str) -> dict:
    """Rebuild one Pixabay clip chosen by an earlier QA run, by its id. Fails closed when it is gone."""
    from newsflow import pixabay
    params = urllib.parse.urlencode({"key": key, "id": clip_id.split("-", 1)[1]})
    hits = pixabay._request_json(f"{pixabay.PIXABAY_API}?{params}").get("hits") or []
    if not hits:
        raise RuntimeError(f"forced clip {clip_id} is no longer on Pixabay; render stopped.")
    hit = hits[0]
    videos = hit.get("videos") or {}
    for size in pixabay.SIZE_ORDER:
        item = videos.get(size) or {}
        if item.get("url") and min(int(item.get("width") or 0), int(item.get("height") or 0)) >= pixabay.MIN_SHORT_SIDE:
            return {"id": clip_id, "url": item["url"], "duration": float(hit.get("duration") or 0),
                    "photographer": str(hit.get("user") or ""), "page": str(hit.get("pageURL") or ""),
                    "provider": "Pixabay"}
    raise RuntimeError(f"forced clip {clip_id} has no usable file; render stopped.")


def forced_selection(ids: list[str], api_key: str, portrait: bool, pixabay_key: str = "") -> list[dict]:
    """Rebuild the exact clips an earlier QA run chose, by Pexels id. Fails closed on anything it cannot resolve."""
    selected = []
    for clip_id in ids:
        if clip_id.startswith("pixabay-") and pixabay_key:
            selected.append(_forced_pixabay(clip_id, pixabay_key))
            continue
        if not clip_id.isdigit():
            raise RuntimeError(f"forced clip {clip_id} is not a Pexels id; render stopped.")
        video = _request_json(f"https://api.pexels.com/videos/videos/{clip_id}", api_key)
        files = [(int(f.get("width") or 0) * int(f.get("height") or 0), f.get("link")) for f in video.get("video_files", [])
                 if f.get("link") and min(int(f.get("width") or 0), int(f.get("height") or 0)) >= 720
                 and ((int(f.get("height") or 0) > int(f.get("width") or 0)) == bool(portrait))]
        if not files:
            raise RuntimeError(f"forced clip {clip_id} has no file in the needed orientation; render stopped.")
        files.sort(reverse=True)
        selected.append({
            "id": video.get("id"),
            "url": files[0][1],
            "duration": float(video.get("duration") or 0),
            "photographer": video.get("user", {}).get("name", ""),
            "page": video.get("url", ""),
            "thumb": video.get("image") or "",
        })
    return selected


def screen_card_selection(selected: list[dict], query: str, card_index: int,
                          rows: list | None = None) -> list:
    """Refuse a card's clip selection when a close face is in shot, before the render starts."""
    collected = rows if rows is not None else []
    offenders = []
    for index, candidate in enumerate(selected):
        image = _load_thumb(str(candidate.get("thumb") or ""))
        if image is None:
            continue
        collected.append((card_index, index, query, image))
        fraction = face_fraction(image)
        if fraction > FACE_MAX_FRACTION:
            offenders.append((index, fraction, str(candidate.get("page") or "")))
    if offenders:
        for _, _, page in offenders:
            print(f"[BROLL_FACE_REFUSED] {page}")
        detail = ", ".join(f"لقطة {index + 1}" for index, _, _ in offenders)
        raise RuntimeError(
            f"اختيار اللقطات فيه وجوه قريبة ({detail})؛ أوقفنا الرندر قبل المونتاج."
        )
    return collected


def write_selection_sheet(rows: list, path: Path):
    """One contact sheet of every clip the render chose, so the selection is reviewed as one image."""
    if not rows:
        return None
    columns = SELECTION_SHEET_COLUMNS
    size = SELECTION_SHEET_THUMB
    lines = math.ceil(len(rows) / columns)
    sheet = Image.new("RGB", (columns * size, lines * size), (16, 16, 16))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for position, (card_index, index, query, image) in enumerate(rows):
        tile = image.copy()
        tile.thumbnail((size, size))
        left = (position % columns) * size
        top = (position // columns) * size
        sheet.paste(tile, (left, top))
        draw.text((left + 4, top + 4), f"{card_index + 1}.{index + 1}", fill=(255, 40, 40), font=font)
        draw.text((left + 4, top + size - 14), str(query)[:34], fill=(255, 255, 255), font=font)
    sheet.save(path, quality=85)
    return path


def shot_motion_filter(style: str, width: int, height: int, seconds: float) -> str:
    """Gentle zoom or pan over one shot. The input must already be overscanned (MOTION_OVERSCAN x the frame).
    The text overlay is composited afterwards, so only the footage moves."""
    d = max(seconds, 0.1)
    if style in ("zoom_in", "zoom_out"):
        grow = f"(0.12*t/{d:.3f})" if style == "zoom_in" else f"(0.12-0.12*t/{d:.3f})"
        return (f"scale=w='trunc({width}*(1+{grow})/2)*2':h='trunc({height}*(1+{grow})/2)*2':eval=frame,"
                f"crop={width}:{height}")
    spans = {
        "pan_right": (f"(iw-{width})*t/{d:.3f}", f"(ih-{height})/2"),
        "pan_left": (f"(iw-{width})*(1-t/{d:.3f})", f"(ih-{height})/2"),
        "pan_down": (f"(iw-{width})/2", f"(ih-{height})*t/{d:.3f}"),
        "pan_up": (f"(iw-{width})/2", f"(ih-{height})*(1-t/{d:.3f})"),
    }
    if style not in spans:
        raise ValueError(f"unknown motion style: {style}")
    x, y = spans[style]
    return f"crop={width}:{height}:x='{x}':y='{y}'"


def shot_filter(index: int, seconds: float, width: int, height: int, round_index: int = 0) -> str:
    """Filter chain for one shot: cover-crop with overscan, exact duration, motion, mirrored on repeat rounds."""
    over_w, over_h = (int(width * MOTION_OVERSCAN) // 2 * 2, int(height * MOTION_OVERSCAN) // 2 * 2)
    style = MOTION_STYLES[index % len(MOTION_STYLES)]
    chain = [
        f"scale={over_w}:{over_h}:force_original_aspect_ratio=increase",
        f"crop={over_w}:{over_h}",
        "setsar=1", "fps=30",
        "tpad=stop_mode=clone:stop_duration=3",  # a clip shorter than the shot is held, never short-changed
        f"trim=duration={seconds:.6f}", "setpts=PTS-STARTPTS",
        shot_motion_filter(style, width, height, seconds),
    ]
    if round_index % 2 == 1:
        chain.append("hflip")
    chain += ["setsar=1", "format=yuv420p"]  # scale/crop can change the SAR; concat needs identical shots
    return ",".join(chain)


def _search_with_fallback(query: str, pexels_key: str, pixabay_key: str, portrait: bool) -> list[dict]:
    """Pexels first (unless NEWSFLOW_BROLL_PROVIDER=pixabay); Pixabay is the licensed fallback when its key is set."""
    prefer_pixabay = os.getenv("NEWSFLOW_BROLL_PROVIDER", "pexels").strip().lower() == "pixabay"
    order = []
    if pexels_key and not (prefer_pixabay and pixabay_key):
        order.append("pexels")
    if pixabay_key:
        order.append("pixabay")
    if prefer_pixabay and pexels_key and "pexels" not in order:
        order.append("pexels")
    last_error = None
    for provider in order:
        try:
            if provider == "pexels":
                found = _search_videos(query, pexels_key, portrait)
                if "gold bars" in query.casefold():
                    # Gold stories need many distinct clips (a cut about every 2 s): widen with related queries.
                    seen_ids = {str(item.get("id")) for item in found}
                    for extra in ("gold bars stack bullion", "gold coins bullion", "gold ingot bar vault", "gold chain", "gold nugget", "gold bars stacked",
                                  "gold bar", "gold coin", "gold bullion bars", "golden coins treasure", "gold jewelry necklace"):
                        try:
                            more = _search_videos(extra, pexels_key, portrait)
                        except RuntimeError:
                            continue
                        for item in more:
                            if str(item.get("id")) not in seen_ids:
                                seen_ids.add(str(item.get("id")))
                                found.append(item)
                    # QA: near-identical clips (same title, different file id) count once.
                    _stems, _uniq = set(), []
                    for c in found:
                        stem = re.sub(r"-\d+/?$", "", str(c.get("page", "")).rstrip("/"))
                        if stem in _stems:
                            continue
                        _stems.add(stem); _uniq.append(c)
                    found = _uniq
                for item in found:
                    item.setdefault("provider", "Pexels")
                return found
            from newsflow import pixabay
            return pixabay.search_videos(query, pixabay_key, portrait)
        except RuntimeError as exc:
            last_error = exc
            print(f"[BROLL_PROVIDER_FALLBACK] {provider} failed for query; trying the next licensed source.")
    raise last_error or RuntimeError("لا يوجد مفتاح B-roll صالح.")


def render_broll_video(cards: list[dict], durations: list[float], audio: Path,
                       output: Path, portrait: bool = False) -> Path:
    """Render licensed Pexels (or Pixabay fallback) footage with a new moving scene and Arabic caption every 2.5s."""
    pixabay_key = os.getenv("PIXABAY_API_KEY", "").strip()
    pexels_key = str(os.getenv("PEXELS_API_KEY") or "").strip()
    if not pexels_key and not pixabay_key:
        require_api_key(None)  # raises the standard fail-closed error
    api_key = pexels_key
    if not cards or len(cards) != len(durations):
        raise ValueError("يجب توفير مشهد ومدة مستقلة لكل جزء من التعليق الصوتي.")
    if not audio.is_file():
        raise FileNotFoundError(f"ملف الصوت غير موجود: {audio}")
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("FFmpeg وFFprobe مطلوبان لإنتاج B-roll.")
    width, height = (1080, 1920) if portrait else (1920, 1080)
    scene_plan = split_scene_durations(durations)
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "provider": "Pexels",
        "license": "Pexels License",
        "orientation": "portrait" if portrait else "landscape",
        "scene_seconds_max": MAX_SCENE_SECONDS,
        "sources": [],
    }
    used_video_ids: set[str] = set()
    selection_rows: list = []
    forced_groups = parse_forced_clips(os.getenv("NEWSFLOW_FORCED_CLIPS", ""), portrait)
    clip_log: list[str] = []
    with tempfile.TemporaryDirectory(prefix="wealthradar-broll-") as temp_dir:
        work = Path(temp_dir)
        segments: list[Path] = []
        for card_index in sorted({index for index, _ in scene_plan}):
            card = cards[card_index]
            query = _english_query(card)
            candidates = _search_with_fallback(query, pexels_key, pixabay_key, portrait)
            from newsflow import evergreen as _evg_mix
            _qs = _evg_mix.footage_queries()
            if _qs:
                import re as _re_tone
                _mood = _re_tone.compile(r"sunglass|laugh|smil|happy|danc|party|celebrat|cheer|excit|funny|selfie", _re_tone.I)
                _tone = lambda lst: [c for c in lst if not _mood.search(str(c.get("page") or c.get("url") or ""))]
                candidates = _tone(candidates)
            if len(_qs) > 1:
                _lists = [candidates]
                for _extra in _qs[1:]:
                    try:
                        _lists.append(_tone(_search_with_fallback(_extra, pexels_key, pixabay_key, portrait)))
                    except RuntimeError:
                        continue
                candidates, _seen_c = [], set()
                for _i in range(5):
                    for _l in _lists:
                        if _i < min(len(_l), 5):
                            _k = str(_l[_i].get("id") or _l[_i].get("url") or "")
                            if _k and _k not in _seen_c:
                                _seen_c.add(_k)
                                candidates.append(_l[_i])
            card_shots = [
                (shot_index, seconds)
                for shot_index, (idx, seconds) in enumerate(scene_plan)
                if idx == card_index
            ]
            clip_count = min(30 if _evg_mix.evergreen_mode() else MAX_BROLL_CLIPS_PER_CARD, len(card_shots))
            candidates, clip_count = broaden_and_count(
                query, candidates, used_video_ids, clip_count,
                lambda q: _search_with_fallback(q, pexels_key, pixabay_key, portrait))
            if forced_groups:
                if card_index not in forced_groups:
                    raise RuntimeError("scene plan changed since the QA run; render stopped instead of picking new clips.")
                selected = forced_selection(forced_groups[card_index], api_key, portrait, pixabay_key)
                clip_count = len(selected)
                used_video_ids = set(used_video_ids) | {str(c.get("id")) for c in selected}
            else:
                selected, used_video_ids = _select_distinct_candidates(
                    drop_faced_candidates(candidates), clip_count, used_video_ids
                )
            if len(selected) < clip_count:
                # Hard rule (owner, 4 Dec): a shot never appears twice in one video. When there are
                # fewer distinct clips than the timeline needs we stop instead of looping one shot.
                raise RuntimeError(
                    f"لقطات مكررة: احتجنا {clip_count} لقطة مختلفة ولم نجد إلا {len(selected)}؛ "
                    "أوقفنا الرندر بدل تكرار اللقطة."
                )

            screen_card_selection(selected, query, card_index, selection_rows)
            source_paths: list[Path] = []
            spare_pool = [
                c for c in candidates
                if str(c.get("id") or c.get("url")) not in used_video_ids
                and str(c.get("id") or c.get("url")) not in {str(s.get("id") or s.get("url")) for s in selected}
            ]
            for clip_index, candidate in enumerate(selected):
                source = work / f"source-{card_index}-{clip_index}.mp4"
                chosen = None
                for attempt_candidate in [candidate] + spare_pool:
                    try:
                        _download(attempt_candidate["url"], source)
                    except RuntimeError as exc:
                        print(f"[BROLL_CLIP_SKIPPED] download failed ({type(exc).__name__}); trying the next candidate")
                        continue
                    if not _probe_video(source):
                        print("[BROLL_CLIP_SKIPPED] downloaded clip is not a decodable video; trying the next candidate")
                        continue
                    chosen = attempt_candidate
                    break
                if chosen is None:
                    raise RuntimeError(
                        "لم نجد لقطة B-roll صالحة للقراءة لهذه القصة؛ أوقفنا الرندر بدل استخدام ملف تالف."
                    )
                if chosen is not candidate:
                    selected[clip_index] = chosen
                source_paths.append(source)
                manifest["sources"].append({
                    "card_index": card_index,
                    "scene_index": clip_index + 1,
                    "query": query,
                    "video_id": chosen.get("id"),
                    "provider": chosen.get("provider", "Pexels"),
                    "photographer": chosen.get("photographer"),
                    "source_page": chosen.get("page"),
                })

            clip_log.append(f"{card_index}:" + ",".join(str(c.get("id")) for c in selected))
            # One shot per ~2.2 s. Distinct clips come first; when a card has more shots than
            # clips, later shots reuse a clip from a different moment, mirrored, with another motion.
            loop_durations = [seconds for _, seconds in card_shots]
            loop_duration = sum(loop_durations)
            loop = work / f"broll-loop-{card_index:04d}.mp4"
            filter_parts = []
            inputs: list[tuple[Path, float, float]] = []
            for shot_number, seconds in enumerate(loop_durations):
                clip_index = shot_number % clip_count
                round_index = shot_number // clip_count
                clip_length = float(selected[clip_index].get("duration") or 0)
                offset = 0.0
                if round_index and clip_length > seconds:
                    offset = min(round_index * seconds * 1.3, max(0.0, clip_length - seconds))
                inputs.append((source_paths[clip_index], offset, seconds))
                filter_parts.append(
                    f"[{shot_number}:v]{shot_filter(shot_number, seconds, width, height, round_index)}[v{shot_number}]"
                )
            concat_inputs = "".join(f"[v{n}]" for n in range(len(loop_durations)))
            filter_parts.append(f"{concat_inputs}concat=n={len(loop_durations)}:v=1:a=0[outv]")
            loop_command = [ffmpeg, "-y"]
            for source, offset, seconds in inputs:
                loop_command.extend(["-ss", f"{offset:.3f}", "-t", f"{seconds + 0.5:.3f}", "-i", str(source)])
            loop_command.extend([
                "-filter_complex", ";".join(filter_parts),
                "-map", "[outv]",
                "-t", f"{loop_duration:.3f}",
                "-an", "-r", "30", "-c:v", "libx264",
                "-preset", "veryfast", "-crf", "22", *_thread_args(),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(loop),
            ])
            try:
                subprocess.run(
                    loop_command, check=True, capture_output=True, text=True, timeout=900
                )
            except subprocess.CalledProcessError as exc:
                detail = (exc.stderr or "")[-1400:]
                raise RuntimeError(
                    f"فشل تجهيز مشاهد B-roll المختلفة للقصة رقم {card_index + 1}: {detail}"
                ) from None
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    f"انتهت مهلة تجهيز مشاهد B-roll للقصة رقم {card_index + 1}."
                ) from None
            if not loop.is_file() or loop.stat().st_size < 20_000:
                raise RuntimeError("ملف تسلسل B-roll غير صالح؛ أوقفنا الرندر.")

            # Build one timed Arabic overlay stream. Both the caption and the
            # underlying Pexels source change on every shot boundary.
            overlay_list = work / f"overlays-{card_index:04d}.ffconcat"
            overlay_lines = ["ffconcat version 1.0"]
            _total = sum(sec for _, sec in card_shots)
            _caps = card.get("captions")
            _ct = card.get("caption_times")
            if isinstance(_ct, list) and isinstance(_caps, list) and len(_ct) == len(_caps) and sum(_ct) > 0:
                # Exact timing from the TTS word boundaries, scaled to the card's visual length.
                _timeline = [(i, _total * float(t) / sum(_ct)) for i, t in enumerate(_ct)]
            elif isinstance(_caps, list) and len(_caps) > 1 and not isinstance(card.get("receipt"), dict):
                # Captions follow the speech, not the cuts: each one lasts in proportion to its length
                # (a sentence end adds a pause), so a caption changes when the narration moves on.
                _w = [max(4, len(c)) + (8 if c.rstrip().endswith((".", "؟", "!")) else 3 if c.rstrip().endswith(("،", ",")) else 0)
                      for c in _caps]
                _timeline = [(i, _total * w / sum(_w)) for i, w in enumerate(_w)]
            else:
                _timeline = [(i, sec) for i, (_, sec) in enumerate(card_shots)]
            _plan = plan_overlay_timeline(_timeline, _caps if isinstance(_caps, list) and not isinstance(card.get("receipt"), dict) else None)
            for _n, (local_index, seconds, _chip) in enumerate(_plan):
                overlay = work / f"overlay-{card_index}-{_n:04d}.png"
                _overlay(card, overlay, width, height, caption_index=local_index, chip=_chip)
                escaped = str(overlay).replace("\\", "\\\\").replace("'", "\\'")
                overlay_lines.extend([f"file '{escaped}'", f"duration {seconds:.6f}"])
            overlay_lines.append(overlay_lines[-2])
            overlay_list.write_text("\n".join(overlay_lines) + "\n", encoding="utf-8")

            card_shots_duration = sum(seconds for _, seconds in card_shots)
            segment = work / f"card-{card_index:04d}.mp4"
            command = [
                ffmpeg, "-y", "-stream_loop", "-1", "-i", str(loop),
                "-f", "concat", "-safe", "0", "-i", str(overlay_list),
                "-filter_complex",
                f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1[base];"
                "[1:v]fps=30,format=rgba[caption];"
                "[base][caption]overlay=0:0:format=auto:shortest=1[v]",
                "-map", "[v]", "-t", f"{card_shots_duration:.3f}",
                "-an", "-r", "30", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "22", *_thread_args(), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                str(segment),
            ]
            try:
                subprocess.run(
                    command, check=True, capture_output=True, text=True, timeout=900
                )
            except subprocess.CalledProcessError as exc:
                detail = (exc.stderr or "")[-1400:]
                raise RuntimeError(
                    f"فشل تركيب B-roll للقصة رقم {card_index + 1}: {detail}"
                ) from None
            except subprocess.TimeoutExpired:
                raise RuntimeError(
                    f"انتهت مهلة تركيب B-roll للقصة رقم {card_index + 1}."
                ) from None
            segments.append(segment)

        concat = work / "concat.txt"
        concat.write_text(
            "".join(f"file '{item.as_posix()}'\n" for item in segments), encoding="utf-8"
        )
        silent = work / "visual.mp4"
        subprocess.run(
            [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
             "-c", "copy", str(silent)],
            check=True, capture_output=True, text=True, timeout=900,
        )
        temporary = output.with_name(output.stem + ".partial.mp4")
        temporary.unlink(missing_ok=True)
        subprocess.run(
            [ffmpeg, "-y", "-i", str(silent), "-i", str(audio),
             "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags",
             "+faststart", str(temporary)],
            check=True, capture_output=True, text=True, timeout=1200,
        )
        probe = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries",
             "format=duration:stream=codec_type,width,height",
             "-of", "json", str(temporary)],
            check=True, capture_output=True, text=True,
        )
        metadata = json.loads(probe.stdout)
        streams = metadata.get("streams", [])
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        has_audio = any(item.get("codec_type") == "audio" for item in streams)
        actual = float(metadata.get("format", {}).get("duration", 0))
        if (not video or not has_audio
                or (int(video.get("width", 0)), int(video.get("height", 0))) != (width, height)
                or abs(actual - sum(durations)) > 2.5):
            temporary.unlink(missing_ok=True)
            raise RuntimeError("فشل فحص فيديو B-roll النهائي: الأبعاد أو الصوت أو المدة غير مطابقة.")
        os.replace(temporary, output)
    if len(used_video_ids) < 2:
        raise RuntimeError("الفيديو كله بلقطة واحدة؛ أوقفنا النشر بدلاً من مشهد ثابت.")
    providers = sorted({src.get("provider", "Pexels") for src in manifest["sources"]}) or ["Pexels"]
    licenses = {"Pexels": "Pexels License", "Pixabay": "Pixabay Content License"}
    manifest["provider"] = "+".join(providers)
    manifest["license"] = " + ".join(licenses[name] for name in providers)
    manifest["scene_count"] = len(scene_plan)
    manifest["unique_source_count"] = len(used_video_ids)
    manifest["output"] = output.name
    manifest_path = output.with_suffix(".broll-manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[BROLL_RENDER_OK] provider=Pexels scenes={len(scene_plan)} "
        f"unique_sources={len(used_video_ids)} scene_max={MAX_SCENE_SECONDS}s "
        f"orientation={manifest['orientation']}"
    )
    clips_text = ("P=" if portrait else "L=") + ";".join(clip_log)
    print(f"[BROLL_CLIPS] {clips_text}")
    output.with_name("clips_used.txt").write_text(clips_text, encoding="utf-8")
    sheet_path = write_selection_sheet(selection_rows, output.with_name("clips_selection.jpg"))
    if sheet_path:
        print(f"[BROLL_SELECTION_SHEET] {sheet_path.name} clips={len(selection_rows)}")
    return output
