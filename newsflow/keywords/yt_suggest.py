#!/usr/bin/env python3
"""YouTube autocomplete = free keyword demand. No API key, no browser extension.

الفكرة: اقتراحات بحث يوتيوب بترتيبها بتعكس اللي الناس بتكتبه فعلًا. بنسأل نفس الـendpoint
اللي بيغذي مربع البحث في يوتيوب، بأكتر من لهجة/بلد، وبنطلع ملف JSON جاهز لـlane-scripts.

الاستخدام:
    python -m newsflow.keywords.yt_suggest --seed "ميزانية شهرية" --seed "تنظيم المطبخ"
    python -m newsflow.keywords.yt_suggest --seeds-file seeds.txt --out output/keywords.json
    python -m newsflow.keywords.yt_suggest --seed "سعر الدينار" --refresh-history

المخرج: JSON فيه seeds[] (اقتراحات كل كلمة بذرة) وtopics[] (قائمة مسطحة مرتبة بالأولوية،
فيها done=هل عملناه قبل كده). الملف الافتراضي: output/keywords/keyword_ideas.json
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SUGGEST_URL = "https://suggestqueries.google.com/complete/search"
# مصر الأول (السوق الأساسي)، وبعدها الخليج زي ما الطلب.
DEFAULT_LOCALES = (("ar", "EG"), ("ar", "AE"), ("ar", "SA"))
# حروف وبادئات بتتضاف للكلمة البذرة عشان نطلع 20-30 اقتراح بدل 10 بس
EXPAND_SUFFIXES = (
    "ا", "ب", "ت", "ج", "ح", "خ", "د", "ر", "س", "ش", "ص", "ط", "ع", "ف", "ق", "ك", "ل", "م", "ن", "ه", "و", "ي",
)
EXPAND_PREFIXES = ("ازاي", "طريقة", "افضل", "سعر", "هل", "ليه", "امتى")
DEFAULT_HISTORY = Path("newsflow/keywords/published_titles.json")
DEFAULT_OUT = Path("output/keywords/keyword_ideas.json")
DONE_SIMILARITY = 0.72


def _request(url: str, timeout: float = 8.0) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; newsflow-keywords/1.0)",
        "Accept": "application/json,text/javascript,*/*",
    })
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def fetch_suggestions(seed: str, hl: str = "ar", gl: str = "EG", timeout: float = 8.0) -> list[str]:
    """اقتراحات يوتيوب لكلمة بذرة، بترتيب يوتيوب نفسه (الأول = الأكثر كتابة)."""
    query = urllib.parse.urlencode({
        "client": "firefox", "ds": "yt", "hl": hl, "gl": gl, "q": seed,
    })
    try:
        raw = _request(f"{SUGGEST_URL}?{query}", timeout=timeout).decode("utf-8", "replace")
        payload = json.loads(raw)
    except Exception:
        return []
    if not isinstance(payload, list) or len(payload) < 2:
        return []
    items = payload[1] if isinstance(payload[1], list) else []
    out: list[str] = []
    for item in items:
        text = item if isinstance(item, str) else (item[0] if isinstance(item, list) and item else "")
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if text and text not in out:
            out.append(text)
    return out


def normalize(value: str) -> str:
    """تطبيع عربي للمقارنة: تشكيل، تطويل، همزات، punctuation."""
    text = unicodedata.normalize("NFC", str(value or "")).casefold()
    text = "".join(
        char for char in text
        if unicodedata.category(char) not in {"Mn", "Cf"} and char != "ـ"
    )
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"}))
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def load_history(path: Path) -> list[str]:
    """عناوين اللي نشرناه قبل كده. لو الملف مش موجود بيتولّد أوتوماتيك من RSS القنوات."""
    if not path.exists():
        refresh_history(path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, dict):
        data = data.get("titles") or []
    titles: list[str] = []
    for item in data:
        if isinstance(item, str):
            titles.append(item)
        elif isinstance(item, dict):
            title = item.get("title") or item.get("text")
            if title:
                titles.append(str(title))
    return [t for t in (str(x).strip() for x in titles) if t]


def best_match(suggestion: str, history_norm: list[tuple[str, str]]) -> tuple[bool, str, float, bool]:
    """أقرب عنوان منشور للاقتراح.

    done=True لما الاقتراح يبقى هو العنوان نفسه أو معظم كلماته موجودة في عنوان منشور.
    related=True لما فيه تشابه أقل — يفضل ياخد باله إنه قريب من حاجة عملناها.
    """
    target = normalize(suggestion)
    if not target:
        return False, "", 0.0, False
    target_tokens = set(target.split())
    best_title, best_ratio, best_overlap, best_norm = "", 0.0, 0.0, ""
    for title, norm in history_norm:
        if not norm:
            continue
        title_tokens = set(norm.split())
        ratio = difflib.SequenceMatcher(None, target, norm).ratio()
        overlap = (len(target_tokens & title_tokens) / len(target_tokens)) if target_tokens else 0.0
        score = max(ratio, overlap)
        if score > max(best_ratio, best_overlap):
            best_title, best_ratio, best_overlap, best_norm = title, ratio, overlap, norm
    if best_ratio >= 0.8 or (target and (target in best_norm or best_norm in target)):
        return True, best_title, round(max(best_ratio, best_overlap), 2), True
    if best_overlap >= 0.5 or best_ratio >= 0.6:
        return False, best_title, round(max(best_ratio, best_overlap), 2), True
    return False, "", round(max(best_ratio, best_overlap), 2), False


def _seed_tokens(seed: str) -> set[str]:
    return {tok for tok in normalize(seed).split() if len(tok) > 1}


def collect_seed(seed: str, locales=DEFAULT_LOCALES, timeout: float = 8.0,
                 expand: bool = True) -> dict[str, dict]:
    """اقتراحات الكلمة البذرة: القاعدة بكل اللهجات + توسيع بالحروف والبادئات في لهجة السوق الأساسية."""
    merged: dict[str, dict] = {}
    tokens = _seed_tokens(seed)

    def add(suggestion: str, rank: int, locale: str) -> None:
        suggestion = re.sub(r"\s+", " ", suggestion).strip()
        if not suggestion:
            return
        norm = normalize(suggestion)
        if tokens and not (tokens & set(norm.split())):
            return
        entry = merged.setdefault(norm, {"text": suggestion, "best_rank": rank, "locales": [], "hits": 0})
        entry["best_rank"] = min(entry["best_rank"], rank)
        entry["hits"] = entry.get("hits", 0) + 1
        if locale not in entry["locales"]:
            entry["locales"].append(locale)
        if len(suggestion) > len(entry["text"]):
            entry["text"] = suggestion

    for hl, gl in locales:
        locale = f"{hl}-{gl}"
        for rank, suggestion in enumerate(fetch_suggestions(seed, hl, gl, timeout=timeout), start=1):
            add(suggestion, rank, locale)

    if expand:
        hl, gl = locales[0]
        locale = f"{hl}-{gl}"
        variants = [f"{seed} {suffix}" for suffix in EXPAND_SUFFIXES]
        variants += [f"{prefix} {seed}" for prefix in EXPAND_PREFIXES]
        for variant in variants:
            for rank, suggestion in enumerate(fetch_suggestions(variant, hl, gl, timeout=timeout), start=1):
                add(suggestion, rank, locale)
    return merged


def build(seeds: list[str], locales=DEFAULT_LOCALES, history_path: Path = DEFAULT_HISTORY,
          per_seed_limit: int = 30, timeout: float = 8.0, expand: bool = True) -> dict:
    history_norm = [(t, normalize(t)) for t in load_history(history_path)]
    seed_blocks = []
    flat: dict[str, dict] = {}

    for seed in seeds:
        merged = collect_seed(seed, locales=locales, timeout=timeout, expand=expand)

        rows = []
        max_hits = max((e.get("hits", 1) for e in merged.values()), default=1)
        for entry in merged.values():
            rank_score = max(0.0, 1.0 - (entry["best_rank"] - 1) / 10.0)
            breadth = min(1.0, (len(entry["locales"]) - 1) / max(1, len(locales) - 1))
            frequency = min(1.0, entry.get("hits", 1) / max(1, max_hits))
            done, matched, similarity, related = best_match(entry["text"], history_norm)
            score = round(100 * (0.5 * rank_score + 0.25 * breadth + 0.25 * frequency) * (0.35 if done else 1.0), 1)
            row = {
                "text": entry["text"],
                "rank": entry["best_rank"],
                "locales": entry["locales"],
                "hits": entry.get("hits", 1),
                "done": done,
                "related": related,
                "matched_title": matched,
                "similarity": similarity,
                "score": score,
            }
            rows.append(row)
            existing = flat.get(normalize(entry["text"]))
            if not existing or row["score"] > existing["score"]:
                flat[normalize(entry["text"])] = {**row, "seeds": [seed]}
            else:
                existing.setdefault("seeds", []).append(seed)

        rows.sort(key=lambda r: (-r["score"], r["rank"]))
        seed_blocks.append({
            "seed": seed,
            "suggestion_count": len(rows),
            "suggestions": rows[:per_seed_limit],
        })

    topics = sorted(flat.values(), key=lambda r: (-r["score"], r["rank"]))
    return {
        "version": 1,
        "source": "youtube autocomplete (suggestqueries.google.com, client=firefox, ds=yt)",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "locales": [f"{hl}-{gl}" for hl, gl in locales],
        "history_file": str(history_path),
        "history_titles": len(history_norm),
        "seeds": seed_blocks,
        "topics": topics,
    }


CHANNELS = {
    "bytewatch": "UC1mu2hpYay3zg8BrhcfPnOQ",
    "specscope": "UCAlm2UMRK0u4BFwCApV6MBA",
    "scribblepals": "UCU5Zws0aPi-WxxVCQKLVYHw",
    "focuslab": "UCl95NhcYMFCBpUFK0c1pdrA",
    "cashcompass": "UC92ypg2KR1jh7OuVWyKIRpQ",
    "garagesense": "UCF25Ed2ke-I5MjZxmAArPiA",
    "whyworks": "UCbv6yKBTDLA10tZucUWXXMA",
    "craftbite": "UCwNnH4H7Z7Hd3S_pSzmNHvw",
    "nojoom": "UCVblnk8Gg2eWhB5-6KN-RZw",
}
RSS_URL = "https://www.youtube.com/feeds/videos.xml?channel_id={cid}"


def rss_titles(channel_id: str, timeout: float = 10.0) -> list[dict]:
    """آخر ~15 فيديو من RSS القناة: سريع ومش بيتحجب زي yt-dlp."""
    try:
        req = urllib.request.Request(
            RSS_URL.format(cid=channel_id), headers={"User-Agent": "Mozilla/5.0"})
        xml = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
    except Exception:
        return []
    rows: list[dict] = []
    for block in re.findall(r"<entry>(.*?)</entry>", xml, re.S):
        title = re.search(r"<title>(.*?)</title>", block, re.S)
        vid = re.search(r"<yt:videoId>(.*?)</yt:videoId>", block, re.S)
        if title:
            rows.append({
                "title": re.sub(r"\s+", " ", title.group(1)).strip(),
                "video_id": vid.group(1) if vid else None,
                "kind": "rss",
            })
    return rows


def refresh_history(out_path: Path = DEFAULT_HISTORY) -> int:
    """يعيد بناء سجل المنشورات من RSS قنواتنا التسعة."""
    titles: list[dict] = []
    seen: set[str] = set()
    for name, channel_id in CHANNELS.items():
        count = 0
        for row in rss_titles(channel_id):
            key = row.get("video_id") or row["title"]
            if key in seen:
                continue
            seen.add(key)
            titles.append({**row, "channel": name})
            count += 1
        print(f"{name}: {count}", file=sys.stderr)
    payload = {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "YouTube RSS feeds (our channels)",
        "titles": titles,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"history refreshed: {len(titles)} titles -> {out_path}", file=sys.stderr)
    return len(titles)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="YouTube autocomplete keyword demand")
    parser.add_argument("--seed", action="append", default=[], help="كلمة بذرة (تتكرر)")
    parser.add_argument("--seeds-file", help="ملف فيه كلمة بذرة في كل سطر")
    parser.add_argument("--history", default=str(DEFAULT_HISTORY), help="ملف عناوين اللي نشرناه")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="مسار ملف JSON")
    parser.add_argument("--limit", type=int, default=30, help="أقصى اقتراح لكل كلمة بذرة")
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--stdout", action="store_true", help="اطبع JSON على الشاشة بدل ما تكتب ملف")
    parser.add_argument("--no-expand", action="store_true", help="من غير توسيع بالحروف (أسرع)")
    parser.add_argument("--refresh-history", action="store_true", help="حدّث سجل المنشورات من RSS القنوات قبل التشغيل")
    args = parser.parse_args(argv)

    seeds = list(args.seed)
    if args.refresh_history:
        refresh_history(Path(args.history))
    if args.seeds_file:
        seeds += [line.strip() for line in Path(args.seeds_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    seeds = list(dict.fromkeys(s for s in seeds if s.strip()))
    if not seeds:
        parser.error("لازم --seed أو --seeds-file")

    result = build(seeds, history_path=Path(args.history), per_seed_limit=args.limit,
                   timeout=args.timeout, expand=not args.no_expand)

    if args.stdout:
        json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
        return 0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    fresh = [t for t in result["topics"] if not t["done"]]
    print(f"seeds={len(result['seeds'])} topics={len(result['topics'])} fresh={len(fresh)} -> {out_path}")
    for row in fresh[:10]:
        print(f"  {row['score']:>5}  {row['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
