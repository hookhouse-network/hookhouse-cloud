"""Only one text is real: two scams and one real message, a countdown, then the answers. Our own video for campaigns
that pay for scam awareness, never part of the daily rotation. The rounds are in config/scam_texts.yaml; their web
addresses hold an underscore, so nobody can register them."""
from __future__ import annotations

import base64
import random
from pathlib import Path

import numpy as np
import yaml

from ..config import ROOT
from ..media import html_scene
from ..media.stickers import emoji_png
from . import audio as au

BANK = ROOT / "config" / "scam_texts.yaml"
THEME = {"title_font": "Poppins Black", "num_font": "Poppins ExtraBold", "label_font": "Poppins ExtraBold"}
HOOK = "Only one of these texts is real. Which one?"
CARDS_AT = (0.0, 1.5, 3.0)
COUNT = (4.6, 10.0)
HOLD_S = 1.4
NUMBERS = ("one", "two", "three")


def rounds() -> dict[str, dict]:
    return {r["id"]: r for r in yaml.safe_load(BANK.read_text(encoding="utf-8"))["rounds"]}


def order(spec: dict) -> list[str]:
    kinds = ["plain", "link", "real"]
    random.Random(spec["seed"]).shuffle(kinds)
    return kinds


def spoken(spec: dict) -> list[str]:
    texts, kinds = rounds()[spec["shape"]], order(spec)
    n = {k: NUMBERS[kinds.index(k)] for k in kinds}
    return [HOOK, f"Number {n['plain']} is a scam. {texts['plain']['say']}",
            f"Number {n['link']} is a scam too. {texts['link']['say']}", f"Number {n['real']} is real. {texts['real']['say']}"]


def render(spec: dict, work: Path, voice: dict, log=print) -> dict:
    from .ladder import _voice_line
    texts, kinds, lines = rounds()[spec["shape"]], order(spec), spoken(spec)
    voiced = [_voice_line(s, work / f"spot_{i}.wav", voice) for i, s in enumerate(lines)]
    at = [0.15, COUNT[1] + 0.2]
    hold = at[1] + voiced[1][1] + 0.3
    at.append(hold + HOLD_S)
    at.append(at[2] + voiced[2][1] + 0.35)
    total = at[3] + voiced[3][1] + 0.9
    icon = lambda e: "data:image/png;base64," + base64.b64encode(Path(emoji_png(e)).read_bytes()).decode()  # noqa: E731
    says = [{"card": kinds.index(k), "at": t, "title": f"NO. {kinds.index(k) + 1} IS {'REAL' if k == 'real' else 'A SCAM'}",
             "sub": texts[k]["clue"]} for k, t in zip(("plain", "link", "real"), at[1:])]
    data = {"ad": bool(spec.get("campaign")), "title": "ONLY ONE TEXT IS REAL", "sub": "Pick it before the time is up",
            "count": COUNT, "says": [says[0], {"at": hold, "title": "2 LEFT. STILL SURE?", "sub": "One is real, one is a trap"}, *says[1:]],
            "cards": [{**texts[k], "icon": icon(texts[k]["icon"]), "real": k == "real", "at": t} for k, t in zip(kinds, CARDS_AT)]}
    log(f"Only one text is real: round '{spec['shape']}', {total:.1f} s")
    html_scene.render("spot", data, THEME, (1080, 1920), total, work / "anim.mp4")
    speech = np.zeros(int(total * au.SR), np.float32)
    for t, (sound, _) in zip(at, voiced):
        au.place(speech, sound, t)
    return {"total": total, "voice": speech, "reveals": at[1:], "hold": hold, "ai_voice": True, "cover_at": COUNT[0],
            "beats": [{"narration": s} for s in lines]}


def soundtrack(info: dict, spec: dict) -> np.ndarray:
    total, mix = info["total"], info["voice"].copy()
    bed = au.drum_loop(total, 104, vol=0.05) + au.pad(total, root=48, kind="minor", vol=0.035)
    mix += bed[: len(mix)]
    for t in CARDS_AT[1:]:
        au.place(mix, au.clack(0.7), t + 0.05, 0.5)
    for k in range(10):
        au.place(mix, au.tick(), COUNT[1] - 5.0 + k * 0.5, 0.25 + 0.03 * k)
    for k in range(4):
        au.place(mix, au.tick(), info["hold"] + 0.15 + k * 0.33, 0.5)
    for t in info["reveals"][:2]:
        au.place(mix, au.thud(), t + 0.2, 0.7)
    au.place(mix, au.ding(1046), info["reveals"][2] + 0.2, 0.5)
    return mix
