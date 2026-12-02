"""Voice pre-processing for Shorts narration (style test, default off, not wired): turns written text into text
the Arabic TTS voice reads the way a presenter would, and plans the pauses.

- Currency decimals become spoken parts: "54.77 جنيه" -> "54 جنيه و77 قرش".
- Other decimals: "3.5" -> "3 فاصلة 5".
- The brand is spoken in Arabic: "WealthRadar" -> "ويلث رادار".
- Sentences longer than MAX_WORDS are split at an Arabic comma or a connecting "و".
- Pauses (milliseconds): between sentences 150-250, before the main number 300-400, never above 500.
Values are never changed, only re-spelled. No new numbers are introduced.
"""
from __future__ import annotations

import re

BRAND_SPOKEN = "ويلث رادار"
MIN_WORDS, MAX_WORDS = 8, 12
PAUSE_MS = {"sentence": 200, "before_number": 350}
PAUSE_LIMITS_MS = {"sentence": (150, 250), "before_number": (300, 400)}
PAUSE_HARD_MAX_MS = 500

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
_CURRENCY = re.compile(r"(\d+)[.,٫](\d{1,2})(\s*)(جنيه|جنيها)")
_DECIMAL = re.compile(r"(?<![\d,])(\d+)[.٫](\d+)(?![\d])")
_BRAND = re.compile(r"wealth\s*radar", re.I)


def spell_decimals(text: str) -> str:
    text = text.translate(_AR_DIGITS)

    def money(m):
        whole, frac = m.group(1), m.group(2).ljust(2, "0")
        frac = str(int(frac))
        return f"{whole} جنيه و{frac} قرش" if int(frac) else f"{whole} جنيه"

    text = _CURRENCY.sub(money, text)
    return _DECIMAL.sub(lambda m: f"{m.group(1)} فاصلة {m.group(2)}", text)


# Spoken respellings for names the Arabic voice mispronounces (spoken text only; captions and titles keep the usual spelling).
PRONUNCIATIONS = {"روزبانك": "روز بانك"}


def speak_names(text: str) -> str:
    for written, spoken in PRONUNCIATIONS.items():
        text = text.replace(written, spoken)
    return text


def speak_brand(text: str) -> str:
    return _BRAND.sub(BRAND_SPOKEN, text)


def split_long_sentence(sentence: str, max_words: int = MAX_WORDS) -> list[str]:
    words = sentence.split()
    if len(words) <= max_words:
        return [sentence.strip()]
    # prefer the comma nearest the middle, else a connecting و word
    mid = len(words) // 2
    cuts = [i + 1 for i, w in enumerate(words[:-1]) if w.endswith("،")]
    if not cuts:
        cuts = [i for i, w in enumerate(words) if i > 2 and w.startswith("و") and len(w) > 2 and i < len(words) - 2]
    if not cuts:
        cuts = [mid]
    cut = min(cuts, key=lambda i: abs(i - mid))
    first, second = " ".join(words[:cut]).rstrip("،"), " ".join(words[cut:])
    return split_long_sentence(first, max_words) + split_long_sentence(second, max_words)


def prepare(text: str) -> list[str]:
    """Written text -> list of sentences ready for the voice (one TTS call each)."""
    text = speak_names(speak_brand(spell_decimals(re.sub(r"\s+", " ", str(text or "")).strip())))
    sentences = [s.strip() for s in re.split(r"(?<=[\.؟!])\s+", text) if s.strip()]
    out = []
    for sentence in sentences:
        out.extend(split_long_sentence(sentence.rstrip(".")))
    return out


def pause_ms(kind: str) -> int:
    lo, hi = PAUSE_LIMITS_MS[kind]
    return min(PAUSE_HARD_MAX_MS, max(lo, min(hi, PAUSE_MS[kind])))


def gap_seconds(next_sentence: str) -> float:
    """Pause before the next sentence: the longer one when it opens with the main number, else the sentence pause."""
    first = (str(next_sentence).split() or [""])[0]
    return pause_ms("before_number" if re.search(r"[0-9٠-٩]", first) else "sentence") / 1000


def words_per_second(text: str, seconds: float) -> float:
    """Measured speaking rate of a render: spoken words over audio seconds (include pauses, as the viewer hears it)."""
    if seconds <= 0:
        raise ValueError("seconds must be positive")
    return len(str(text).split()) / seconds
