"""AI voice with Kokoro-82M (Apache 2.0) — runs on our own machine, so it can't be
blocked or rate-limited. English (US) and Hindi voices."""
from __future__ import annotations

import hashlib
import json
import shutil
from functools import lru_cache
from pathlib import Path

import numpy as np
import soundfile as sf

from . import ffmpeg

SR = 24000
LANG_CODES = {"en": "a", "en-us": "a", "en-gb": "b", "hi": "h"}
# 5 Dec: saga part 1 stopped for pictures after 13 minutes of voice and 21 of caption timing, and its retry would read
# all 87 lines again (a new output folder per try). A line read once with the same voice, speed and pause comes from
# this cache (cleanup.CACHES ages it out); the same audio then also finds its word timings (transcribe.HEARD).
CACHE = Path(__file__).resolve().parents[2] / "data" / "cache" / "voice"


def _key(text: str, voice_id: str, language: str, speed: float, pause_s: float, trim: bool) -> str:
    raw = json.dumps([text, voice_id, language, round(float(speed), 4), round(float(pause_s), 4), bool(trim)],
                     ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


@lru_cache(maxsize=3)
def _pipeline(lang_code: str):
    from kokoro import KPipeline
    return KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M")


def release_models() -> None:
    """Voice, caption and depth models leave memory when their step is done; the next use loads them again."""
    import gc
    import sys
    for name, loader in (("voice", "_pipeline"), ("transcribe", "_model"), ("parallax", "_pipe")):
        mod = sys.modules.get(f"{__package__}.{name}")
        clear = getattr(getattr(mod, loader, None), "cache_clear", None)
        if clear:
            clear()
    gc.collect()


def _trim(audio: np.ndarray, keep_s: float = 0.04, threshold: float = 0.015) -> np.ndarray:
    """Cut silence at the start/end (keeps the pace tight, MrBeast-style)."""
    loud = np.where(np.abs(audio) > threshold)[0]
    if not len(loud):
        return audio
    keep = int(SR * keep_s)
    return audio[max(loud[0] - keep, 0):min(loud[-1] + keep, len(audio))]


def variant(voice_id: str) -> tuple[str, float]:
    """'hm_psi@1.15' -> ('hm_psi', 1.15): a deeper (>1) or lighter (<1) version of a voice (human_story.VARIANTS).
    A plain id or an unreadable / out-of-range factor -> factor 1.0."""
    base, _, f = str(voice_id).partition("@")
    try:
        factor = float(f) if f else 1.0
    except ValueError:
        factor = 1.0
    return base, (factor if 0.75 <= factor <= 1.35 else 1.0)


def synthesize(text: str, out_wav: Path, voice_id: str, language: str = "en", speed: float = 1.05,
               pause_s: float = 0.0, trim: bool = False) -> float:
    """Write speech to out_wav. Returns duration in seconds. Numbers, money, units and names are first rewritten
    into the words a narrator says (say.normalise; captions keep the written form). A variant id ('<voice>@<f>') is
    spoken f times faster, then resampled to f times the length: the same pace, pitch and voice size divided by f
    (Kokoro's own pacing, so no time-stretch artifacts)."""
    from .say import normalise
    text = normalise(text, language)
    hit = CACHE / f"{_key(text, voice_id, language, speed, pause_s, trim)}.wav"
    if hit.exists():
        try:
            shutil.copyfile(hit, out_wav)
            info = sf.info(str(out_wav))
            return info.frames / info.samplerate
        except (OSError, RuntimeError) as e:     # a damaged cache file: read the line again
            from ..core.quiet import noted
            noted("media/voice.py:cache-read", e)
    base, factor = variant(voice_id)
    pipe = _pipeline(LANG_CODES.get(language, "a"))
    chunks = []
    for result in pipe(text, voice=base, speed=speed * factor, split_pattern=r"\n+"):
        audio = result.audio if hasattr(result, "audio") else result[2]
        if audio is not None:
            chunks.append(np.asarray(audio, dtype=np.float32))
    if not chunks:
        raise RuntimeError(f"Kokoro produced no audio for voice {voice_id}")
    audio = np.concatenate(chunks)
    if factor != 1.0:
        from scipy.signal import resample_poly
        audio = resample_poly(audio, int(round(factor * 100)), 100).astype(np.float32)
    if trim:
        audio = _trim(audio)
    if pause_s:
        audio = np.concatenate([audio, np.zeros(int(SR * pause_s), dtype=np.float32)])
    sf.write(out_wav, audio, SR)
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = hit.with_suffix(".part")
        shutil.copyfile(out_wav, tmp)
        tmp.replace(hit)                         # whole files only: a crash mid-copy leaves no half line
    except OSError as e:
        from ..core.quiet import noted
        noted("media/voice.py:cache-write", e)
    return len(audio) / SR


def to_48k(src: Path, dst: Path) -> Path:
    """Loudness-normalise and resample to 48 kHz stereo for the final mix."""
    ffmpeg.run(["-i", src, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "2", dst])
    return dst
