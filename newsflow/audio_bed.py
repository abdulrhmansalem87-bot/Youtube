"""Self-generated audio for Shorts (style test, default off, not wired): a quiet music bed and a soft click for
number reveals. Everything is synthesized with ffmpeg, so there is no sample, no download and no licence question.

- bed: a slow A-minor pad (three low sines, slow tremolo, low-pass) mixed UNDER the voice at BED_DB_BELOW_VOICE
  (-20 dB, inside the -18 to -22 dB range) measured against the voice's own mean level.
- click: a 45 ms soft tick, mixed at CLICK_DB_BELOW_VOICE, for 1-2 number reveals (no sirens, no cha-ching).
`measure_mean_db` reads a file's mean volume so the level can be checked, not assumed.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

BED_DB_BELOW_VOICE = -20.0
BED_RANGE_DB = (-22.0, -18.0)
CLICK_DB_BELOW_VOICE = -14.0
MAX_CLICKS = 2


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if not path:
        raise RuntimeError("ffmpeg is required for audio_bed")
    return path


def measure_mean_db(path: Path) -> float:
    """Mean volume in dB of an audio file (ffmpeg volumedetect)."""
    result = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True, check=True)
    match = re.search(r"mean_volume:\s*(-?\d+(?:\.\d+)?) dB", result.stderr)
    if not match:
        raise RuntimeError("could not read mean volume")
    return float(match.group(1))


def make_bed(seconds: float, out: Path) -> Path:
    """A pad of A2, E3 and A3 with a slow tremolo, soft fade in and out. Level is set later against the voice."""
    seconds = max(1.0, float(seconds))
    expr = "0.5*sin(2*PI*110*t)+0.35*sin(2*PI*164.81*t)+0.3*sin(2*PI*220*t)"
    fade = min(1.5, seconds / 4)
    subprocess.run([
        _ffmpeg(), "-y", "-f", "lavfi", "-i", f"aevalsrc={expr}:s=44100:d={seconds:.3f}",
        "-af", f"tremolo=f=0.25:d=0.35,lowpass=f=900,afade=t=in:d={fade:.2f},afade=t=out:st={seconds - fade:.2f}:d={fade:.2f}",
        "-codec:a", "libmp3lame", "-q:a", "4", str(out)], check=True, capture_output=True)
    return out


def make_click(out: Path) -> Path:
    """A 45 ms soft tick: a 1.2 kHz sine with a fast decay."""
    subprocess.run([
        _ffmpeg(), "-y", "-f", "lavfi", "-i", "aevalsrc=sin(2*PI*1200*t)*exp(-90*t):s=44100:d=0.045",
        "-codec:a", "libmp3lame", "-q:a", "4", str(out)], check=True, capture_output=True)
    return out


def apply_to(audio: Path, timing_path: Path | None = None) -> dict:
    """Mix the bed (and one click at the first spoken number, from the word timing file) into `audio`, in place.
    The length does not change, so caption timing stays valid. Returns the measured levels."""
    import json
    import os
    audio = Path(audio)
    clicks = []
    if timing_path:
        try:
            words = json.loads(Path(timing_path).read_text(encoding="utf-8")).get("words") or []
        except (OSError, ValueError):
            words = []
        for word in words:
            if re.search(r"[0-9٠-٩]", str(word.get("t", ""))):
                clicks = [max(0.0, float(word["s"]) - 0.05)]
                break
    work = audio.parent / (audio.stem + ".bedwork")
    tmp = audio.with_name(audio.stem + ".bed.mp3")
    try:
        info = mix(audio, tmp, clicks, workdir=work)
        os.replace(tmp, audio)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        tmp.unlink(missing_ok=True)
    return info


def mix(voice: Path, out: Path, click_times=(), workdir: Path | None = None,
        bed_db: float = BED_DB_BELOW_VOICE, click_db: float = CLICK_DB_BELOW_VOICE) -> dict:
    """Voice + bed (+ up to MAX_CLICKS clicks at the given seconds). Returns the measured levels."""
    if not (BED_RANGE_DB[0] <= bed_db <= BED_RANGE_DB[1]):
        raise ValueError(f"bed level must be between {BED_RANGE_DB[0]} and {BED_RANGE_DB[1]} dB below the voice")
    clicks = [float(t) for t in list(click_times)[:MAX_CLICKS] if float(t) >= 0]
    work = workdir or out.parent
    work.mkdir(parents=True, exist_ok=True)
    voice_mean = measure_mean_db(voice)
    seconds = float(subprocess.run(
        [shutil.which("ffprobe") or "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(voice)],
        capture_output=True, text=True, check=True).stdout.strip())
    bed = make_bed(seconds, work / "bed.mp3")
    bed_gain = (voice_mean + bed_db) - measure_mean_db(bed)
    inputs = ["-i", str(voice), "-i", str(bed)]
    graph = [f"[1:a]volume={bed_gain:.2f}dB[bed]"]
    labels = ["[0:a]", "[bed]"]
    if clicks:
        click = make_click(work / "click.mp3")
        click_gain = (voice_mean + click_db) - measure_mean_db(click)
        for i, t in enumerate(clicks):
            inputs += ["-i", str(click)]
            graph.append(f"[{i + 2}:a]volume={click_gain:.2f}dB,adelay={int(t * 1000)}|{int(t * 1000)}[c{i}]")
            labels.append(f"[c{i}]")
    graph.append("".join(labels) + f"amix=inputs={len(labels)}:duration=first:normalize=0[m]")
    subprocess.run([_ffmpeg(), "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[m]",
                    "-codec:a", "libmp3lame", "-q:a", "2", str(out)], check=True, capture_output=True)
    return {"voice_mean_db": voice_mean, "bed_target_db": voice_mean + bed_db, "clicks": clicks,
            "bed_db_below_voice": bed_db, "out": str(out)}
