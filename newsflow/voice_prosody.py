"""Prosody planner for the free Edge neural Arabic voice.

The channel's narration used to be one flat sentence stream: every sentence at the same rate and
the same pitch, with an identical 0.4 s gap between all of them. Listeners hear that as robotic.
This module turns a script into a list of short breath groups, each with its own rate, pitch and
pause, so the delivery has a cadence instead of a metronome.

Everything here is deterministic and free: no network, no model, no key. The TTS layer only
consumes the plan.
"""
from __future__ import annotations

import re

# Pause after an utterance, in seconds.
CLAUSE_PAUSE = 0.22      # inside a sentence, after a comma / colon / semicolon
SENTENCE_PAUSE = 0.50    # after a full stop / question mark / exclamation
PARAGRAPH_PAUSE = 0.75   # before a new idea or a new script section
OPENING_PAUSE = 0.30     # very first utterance, so the video does not start mid-breath

# Longest breath group, in words. Anything longer is split at a natural conjunction.
MAX_CLAUSE_WORDS = 11

# Rate and pitch per utterance role. Pitch is in Hz because that is what edge-tts accepts.
ROLE_STYLE = {
    "hook":     {"rate": "+11%", "pitch": "+5Hz"},   # first line: a touch faster and brighter
    "question": {"rate": "+3%",  "pitch": "+8Hz"},   # rising feel
    "number":   {"rate": "+2%",  "pitch": "+0Hz"},   # slow down on figures
    "normal":   {"rate": "+8%",  "pitch": "+0Hz"},
    "close":    {"rate": "+5%",  "pitch": "-2Hz"},   # landing
}

_CLAUSE_BREAK = re.compile(r"(?<=[،؛:])\s+")
_SENTENCE_BREAK = re.compile(r"(?<=[\.؟!])\s+")
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n|\n")
# Words that usually open a new idea in the channel's scripts; a longer pause lands well before them.
_NEW_IDEA = re.compile(r"^(طيب|بس|والسؤال|السؤال|خلاصة|في نفس الوقت|من ناحية تانية|يعني|دلوقتي)\b")


def _words(value: str) -> int:
    return len([w for w in str(value or "").split() if w.strip()])


_CONJUNCTIONS = {"و", "بس", "لكن", "لأن", "عشان", "في", "من", "مع", "بعد", "قبل"}


def _split_long(clause: str, limit: int = MAX_CLAUSE_WORDS) -> list[str]:
    """Split an over-long clause at the most natural boundary near its middle, so the voice breathes
    without cutting a number or leaving a conjunction stranded at the end of a breath group."""
    words = clause.split()
    if len(words) <= limit:
        return [clause]
    # Candidate cut points: before a conjunction, or after a comma inside the clause.
    candidates = [i for i, w in enumerate(words) if i >= 3 and i <= len(words) - 3 and w in _CONJUNCTIONS]
    candidates += [i + 1 for i, w in enumerate(words) if w.endswith("،") and 3 <= i + 1 <= len(words) - 3]
    if not candidates:
        middle = len(words) // 2
        candidates = [middle]
    cut = min(candidates, key=lambda i: abs(i - len(words) / 2))
    head, tail = " ".join(words[:cut]), " ".join(words[cut:])
    return _split_long(head, limit) + _split_long(tail, limit)


def _role(text: str, index: int, total: int) -> str:
    stripped = text.strip()
    if index == 0:
        return "hook"
    if stripped.endswith("؟") or stripped.endswith("?"):
        return "question"
    if index == total - 1 and _words(stripped) <= 8 and stripped.endswith((".", "!")):
        return "close"
    digits = len(re.findall(r"\d", stripped))
    if digits >= 2 or re.search(r"(مليار|مليون|في المئة|دولار|جنيه)", stripped):
        return "number"
    return "normal"


def plan_utterances(text: str, paragraph_marks: int = 0) -> list[dict]:
    """Script text -> ordered utterances: [{text, pause_after, rate, pitch, role}].

    The plan keeps the script's own order and wording; it only decides where the voice breathes
    and how it colours each breath group.
    """
    raw = str(text or "")
    # A line break is a section change; keep it as a marker before splitting into sentences.
    blocks = [b for b in re.split(r"\n\s*\n|\n", raw) if b.strip()]
    utterances: list[dict] = []
    for block_index, block in enumerate(blocks):
        for sentence in [s for s in _SENTENCE_BREAK.split(block.strip()) if s.strip()]:
            clauses = [c for c in _CLAUSE_BREAK.split(sentence) if c.strip()]
            expanded: list[str] = []
            for clause in clauses:
                expanded.extend(_split_long(clause))
            for position, clause in enumerate(expanded):
                is_last = position == len(expanded) - 1
                pause = SENTENCE_PAUSE if is_last else CLAUSE_PAUSE
                utterances.append({
                    "text": clause.strip(),
                    "pause_after": pause,
                    "role": "normal",
                    "paragraph": block_index > 0 and position == 0,
                })
    if not utterances:
        return []

    # A new idea gets a longer beat before it, and the very first utterance gets a short lead-in.
    for index, item in enumerate(utterances):
        if index and _NEW_IDEA.match(item["text"]):
            utterances[index - 1]["pause_after"] = max(utterances[index - 1]["pause_after"], PARAGRAPH_PAUSE)
    utterances[0]["pause_after"] = max(utterances[0]["pause_after"], OPENING_PAUSE)

    total = len(utterances)
    for index, item in enumerate(utterances):
        role = _role(item["text"], index, total)
        style = ROLE_STYLE[role]
        item["role"] = role
        item["rate"] = style["rate"]
        item["pitch"] = style["pitch"]
    return utterances


def plan_summary(utterances: list[dict]) -> dict:
    """Small, loggable summary of a plan (used in run logs and tests)."""
    if not utterances:
        return {"utterances": 0}
    pauses = [u["pause_after"] for u in utterances]
    words = [_words(u["text"]) for u in utterances]
    return {
        "utterances": len(utterances),
        "mean_words": round(sum(words) / len(words), 1),
        "longest_words": max(words),
        "pause_min": round(min(pauses), 2),
        "pause_max": round(max(pauses), 2),
        "roles": sorted({u["role"] for u in utterances}),
        "rates": sorted({u["rate"] for u in utterances}),
        "pitches": sorted({u["pitch"] for u in utterances}),
    }
