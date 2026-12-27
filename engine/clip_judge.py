from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from .media import ffmpeg

PREFIX = "potential"
FROZEN_CAPTION_S = 4.5
CUE = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)")
CHECKS = {
    "opening_clear": "in at least two of frames 1-3 a person, creature, object or action can be clearly made out "
                     "(false when they are black, blank, badly blurred or only a logo)",
    "hook_readable": "the on-screen HOOK can be read in full in one of frames 1-3: not cut off at an edge, not hidden, "
                     "not covering someone's eyes",
    "hook_concrete": "the HOOK tells a stranger one specific thing (a name, fact, event or quote) that makes sense with "
                     "no context; false for a vague mood line or a plain description of the picture",
    "hook_true": "the HOOK is supported by the BRIEF, the SPEECH or the frames; false when nothing supports it, and false "
                 "when it says a named person does something but the main person in the frames is someone else (another "
                 "name or number on the shirt, another face)",
    "clean_picture": "no frame shows a phone or computer interface, screen-recording controls, a player bar or an editing "
                     "app's mark (the editor's \"Ad\" label, hook, captions and brand logo are fine)",
    "title_good": "the TITLE is true, correctly spelled and says what the video is about",
    "subject_clear": "a stranger who watches to the end knows which film, show, person, product or event this is",
    "worth_watching": "at least two frames show something striking, funny, tense, beautiful or surprising; name them "
                      "in why. False when it is mostly static, empty or repetitive",
    "captions_fit": "the burned-in captions that are visible are readable and match the SPEECH",
    "brief_followed": "nothing in the frames, HOOK, TITLE or SPEECH breaks a rule of the BRIEF, and the person or product "
                      "the BRIEF wants shown or named is named in the HOOK, TITLE or captions; when false, quote the rule",
}
ASK = """You check a finished vertical video before it is published. The image holds {n} frames, left to right, taken at {times} of a {dur:.0f}-second video.
{source}
HOOK: {hook}
TITLE: {title}
SPEECH: {speech}
BRIEF:
{brief}
END OF BRIEF

Answer every check from what you can see and read. Base each answer on evidence, not on taste: "ok" is true when the statement holds, false when it does not. "why" is one short sentence that names the frame, words or rule.
{checks}

Reply JSON only: {{"checks": {{{shape}}}}}"""


FOOTAGE = ("The pictures and voices are the campaign owner's own recording. The editor added only the on-screen hook, the "
           "captions, the \"Ad\" label and the brand logo.")
CARTOON = "It is our own animation with a narrator, drawn for this paid campaign."
OWN_CHECKS = {**CHECKS, "clean_picture": "every frame is drawn cleanly: no person, object or word is cut off at an edge, "
                                         "covered by another one or unreadable, and the \"Ad\" label can be read"}


def checks_for(meta: dict) -> dict:
    return OWN_CHECKS if meta.get("own_work") else CHECKS


def tag(meta: dict) -> str:
    return hashlib.sha1(json.dumps([ASK, checks_for(meta), meta.get("hook"), meta.get("title")]).encode("utf-8")).hexdigest()[:8]


def forbidden(brief: str) -> list[str]:
    out = []
    for ln in brief.splitlines():
        if re.search(r"\b(never|do not|don[’']t)\b|❌", ln, re.I):
            out += re.findall(r"[\"“]([^\"”]{3,40})[\"”]", ln)
            out += re.findall(r"\bcall(?:ing)? (?:it|this|the \w+) (?:an? )?([\w-]{4,30})", ln, re.I)
    return list(dict.fromkeys(_plain(x) for x in out if _plain(x)))


def unsupported_numbers(ours: str, known: str) -> list[str]:
    said = set(re.findall(r"\d+", known.replace(",", "")))
    return [n for n in dict.fromkeys(re.findall(r"\d+", ours.replace(",", ""))) if n not in said]


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.lower()))


def frozen(srt: Path) -> str:
    if not srt.exists():
        return ""
    for m in CUE.finditer(srt.read_text(encoding="utf-8", errors="ignore")):
        a, b = (int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000 for h, mi, s, ms in (m.groups()[:4], m.groups()[4:]))
        if b - a > FROZEN_CAPTION_S:
            return f"a caption stays on screen for {b - a:.0f} s (at {a:.0f} s)"
    return ""


def frame_times(dur: float) -> list[float]:
    return [0.3, 1.0, 2.0] + [round(dur * x, 1) for x in (0.2, 0.4, 0.6, 0.8)] + [round(dur - 1.0, 1)]


def read_answer(said: str) -> dict:
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", said):
        try:
            obj, _ = dec.raw_decode(said, m.start())
        except ValueError:
            continue
        got = obj.get("checks") if isinstance(obj, dict) else None
        if isinstance(got, dict) and all(isinstance((got.get(k) or {}).get("ok"), bool) for k in CHECKS):
            return {k: {"ok": got[k]["ok"], "why": str(got[k].get("why") or "")[:200]} for k in CHECKS}
    raise ValueError(f"incomplete answer ({said.strip()[:60]!r})")


def watch(video: Path, meta: dict, brief: str, speech: str) -> dict:
    from . import storyboard
    from .clip_shown import _sheet
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ValueError("no key for the judge that watches")
    dur = ffmpeg.duration(video)
    times = frame_times(dur)
    with tempfile.TemporaryDirectory() as tmp:
        sheet = Path(tmp) / "sheet.jpg"
        if not _sheet(video, times, sheet, width=360):
            raise ValueError("no frames could be read")
        image = base64.b64encode(sheet.read_bytes()).decode()
    q = ASK.format(n=len(times), times=", ".join(f"{t:.1f}s" for t in times), dur=dur, brief=brief[:9000] or "(none)",
                   hook=str(meta.get("hook") or "(none)")[:200], title=str(meta.get("title") or "(none)")[:200],
                   speech=speech[:2500] or "(no speech)", source=CARTOON if meta.get("own_work") else FOOTAGE,
                   checks="\n".join(f"- {k}: {v}" for k, v in checks_for(meta).items()),
                   shape=", ".join(f'"{k}": {{"ok": true or false, "why": "..."}}' for k in CHECKS))
    today, errors = dt.datetime.now(dt.timezone.utc).date().isoformat(), []
    for model in storyboard.EYES_MODELS:
        if storyboard._EYES_OUT.get(model) == today:
            errors.append(f"{model}: resting")
            continue
        r = storyboard._eyes_ask(model, key, image, q)
        if getattr(r, "status_code", None) != 200:
            if r is not None and r.status_code == 429 and "PerDay" in str(r.text):
                storyboard._EYES_OUT[model] = today
            errors.append(f"{model}: {getattr(r, 'status_code', 'no answer')}")
            continue
        try:
            said = "".join(str(p.get("text") or "") for p in r.json()["candidates"][0]["content"]["parts"]
                           if not p.get("thought"))
            return {"checks": read_answer(said), "model": model}
        except (ValueError, KeyError, IndexError, AttributeError) as e:
            errors.append(f"{model}: {str(e)[:80]}")
    raise ValueError("; ".join(errors))


def problems(it: dict, meta: dict, led) -> list[str]:
    from . import db
    from .campaign_gate import clip_entry
    from .content_gate import version
    from .potential_gate import srt_text
    folder = Path(it.get("out_dir") or "")
    video = folder / (it.get("file") or "video.mp4")
    record = clip_entry(it)[0] or {}
    meta = {**record, **{k: v for k, v in meta.items() if v}}
    if not meta.get("hook"):
        return [f"{PREFIX}: not judged yet (the clip record has no hook text); it tries again"]
    stuck = frozen(video.with_suffix(".srt"))
    if stuck:
        return [f"{PREFIX}: {stuck}. Fix: start the clip where the speech starts"]

    campaign = db.get_campaign(db.connect(), str(meta["campaign"])) or {}
    brief = "\n".join(str(x) for x in (campaign.get("brief") or "", campaign.get("rules") or
                                       "; ".join(campaign.get("other_rules") or [])) if x)
    ours = f" {_plain(' '.join(str(meta.get(k) or '') for k in ('hook', 'title', 'caption', 'description')))} "
    said = [x for x in forbidden(brief) if f" {x} " in ours]
    if said:
        return [f"{PREFIX}: the brief forbids these words: {', '.join(said)}. Fix: write the hook, title and caption without them"]

    speech = srt_text(folder, video.stem)[0]
    made_up = unsupported_numbers(f"{meta.get('hook') or ''} {meta.get('title') or ''}",
                                  f"{brief} {speech} {campaign.get('name') or ''}")
    if made_up:
        return [f"{PREFIX}: the hook or title says {', '.join(made_up)}, which neither the brief nor the speech says. Fix: "
                "write it without that number"]

    def produce():
        return watch(video, meta, brief, speech)
    try:
        verdict = led.run_stage(it["id"], f"{PREFIX}:{version(it)}:watch-{tag(meta)}", produce,
                                validate=lambda a: isinstance(a, dict) and set(CHECKS) <= set(a.get("checks") or {}))
    except Exception as e:  # noqa: BLE001
        return [f"{PREFIX}: not judged yet ({type(e).__name__}: {str(e)[:120]}); it tries again"]
    bad = {k: v["why"] for k, v in verdict["checks"].items() if not v["ok"]}
    return [f"{PREFIX}: the clip judge said no to {', '.join(bad)}. Fix: {'; '.join(bad.values())}"[:700]] if bad else []
