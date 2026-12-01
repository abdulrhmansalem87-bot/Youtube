"""PRIVATE preview only: one voiced Short for the gold story, hand-supplied from ONE named source.

Never uploads, never changes visibility, reads only PEXELS_API_KEY. The price is a hand-copied
sourced figure for layout/sync review; a real production run must re-fetch it.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["YOUTUBE_UPLOAD_ENABLED"] = "false"

from newsflow import pipeline  # noqa: E402

OUT = ROOT / "output" / "gold-preview"
SOURCE_NAME = "اليوم السابع"
SOURCE_URL = ("https://www.youm7.com/story/2026/12/1/%D8%B3%D8%B9%D8%B1-%D8%A7%D9%84%D8%B0%D9%87%D8%A8-"
              "%D8%A7%D9%84%D9%8A%D9%88%D9%85-%D9%81%D9%8A-%D9%85%D8%B5%D8%B1-%D8%A7%D9%84%D8%AB%D9%84%D8%A7"
              "%D8%AB%D8%A7%D8%A1-1-%D8%AF%D9%8A%D8%B3%D9%85%D8%A8%D8%B1-2026-%D8%B9%D9%8A%D8%A7%D8%B1/7638301")

PLAN = {
    "headline_ar": "جرام الذهب عيار 21 نحو 5810 جنيهات",
    "narration_ar": "بحسب اليوم السابع، استقر سعر الذهب في مصر في بداية تعاملات الثلاثاء الأول من ديسمبر.",
    "why_it_matters_ar": "لم يوضح المصدر بعد أثر ذلك على المستخدمين العاديين.",
    "short_hook_ar": "بحسب اليوم السابع، جرام الذهب عيار 21 نحو 5810 جنيهات.",
    "short_body_ar": ("استقر سعر الذهب في مصر في بداية تعاملات الثلاثاء، "
                      "قرب مستويات إغلاق الاثنين. وذكر المصدر أن الذهب في مصر يتداول أعلى من السعر العادل "
                      "بنحو 190 جنيهًا للجرام. رابط المصدر في الوصف."),
    "key_number_ar": "",
    "hashtags": ["الذهب"],
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    story = {"id": "gold-youm7-preview", "title": "سعر الذهب اليوم في مصر الثلاثاء 1 ديسمبر 2026", "source": SOURCE_NAME,
             "summary": "", "plan": PLAN}
    script = pipeline.make_short_script(story)
    (OUT / "script.txt").write_text(script, encoding="utf-8")
    audio = OUT / "short.mp3"
    asyncio.run(pipeline.make_audio(script, audio))
    video = OUT / "gold-preview.mp4"
    pipeline.make_video(PLAN["headline_ar"], audio, video, short=True, stories=[story])
    pipeline.validate_video(video, audio, expected_short=True)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True, check=True)
    (OUT / "evidence.json").write_text(json.dumps({
        "source_name": SOURCE_NAME, "source_url": SOURCE_URL, "duration_s": probe.stdout.strip(),
        "claim": "21K gold about 5810 EGP, stable at start of Tuesday Dec 1 2026 trading (published 03:00)",
        "not_claimed": ["buy vs sell", "direction", "trend"],
        "note": "hand-copied sourced figure for private layout review; a real run must re-fetch",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    title = "جرام الذهب عيار 21 نحو 5810 جنيهات بحسب اليوم السابع"
    assert len(title) <= 60 and "#" not in title
    description = (f"المصدر: {SOURCE_NAME}\n{SOURCE_URL}\n\n"
                   "هذا الفيديو للمعلومات العامة فقط وليس نصيحة استثمارية أو دعوة للبيع أو الشراء. "
                   "راجع سعر الصاغة قبل أي تعامل.\n\n"
                   "لقطات الفيديو: Pexels")
    (OUT / "metadata.json").write_text(json.dumps({"title": title, "title_len": len(title), "description": description},
                                                  ensure_ascii=False, indent=2), encoding="utf-8")
    tp = OUT / "short.timing.json"
    if tp.is_file():
        (OUT / "timing.json").write_text(tp.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"[GOLD_PREVIEW_READY] {video} duration={probe.stdout.strip()}s")


if __name__ == "__main__":
    main()
