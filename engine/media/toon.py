"""Acted cartoon scenes for story Shorts: a place, up to three characters who act the line, props, a sign, a bubble.
Drawn by scenes/toon.html on the recorder of html_scene.py, so a video needs no picture allowance."""
from __future__ import annotations

import json
import re
import subprocess
import time
from pathlib import Path

from . import ffmpeg as ff
from . import html_scene

PLACES = ("street", "city", "shop", "restaurant", "office", "home", "factory", "power_plant", "data_center", "bank", "field", "stage",
          "airport", "court")
ROLES = ("boss", "worker", "engineer", "seller", "banker", "scientist", "customer", "gamer", "person")
ACTS = ("stand", "talk", "point", "think", "shock", "cheer", "sad", "wave", "walk", "run", "type", "phone", "carry")
MOODS = ("calm", "happy", "sad", "angry", "shock")
PROPS = ("money", "coin", "box", "phone", "laptop", "server", "robot", "bulb", "bolt", "bill", "house", "truck", "cart",
         "lock", "clock", "chart_up", "chart_down", "contract", "fan", "card", "bag", "pizza", "trophy", "cereal", "chips", "bottle",
         "cookies", "menu", "steak", "chicken", "burger", "star", "pudding", "plane", "shoe", "rock", "paperclip", "can", "vacuum",
         "trolley", "ticket", "tv", "pencil", "envelope", "gavel", "vending", "chocolate", "pin", "scissors", "barcode", "jet")
EVENTS = ("", "money_rain", "sparks", "blackout", "shrink", "slim")
TIMES = ("day", "sunset", "night")
FPS = 20
LOOKS = 6

WRITER_RULE = (
    "CARTOON STORY: this video is an acted cartoon. Tell it through ordinary people (a seller, a boss, a worker, a "
    "customer) who do something in every line: someone wants something, something gets in the way, it turns, it pays "
    "off. Every line names an action or a change that can be seen. No text-only lines and no charts.")

PROMPT = """You direct a short cartoon. For EVERY line below choose the scene that acts out exactly what the line says.
A viewer with the sound off must understand the line from the scene.

Allowed values only:
place: {places}
time: day | sunset | night
actors: 0 to 3, each {{"role": one of {roles}, "act": one of {acts}, "mood": one of {moods}, "look": 0-5, "say": ""}}
props: 0 to 2 of {props}. An actor with act "carry" needs "hold": the prop the line is about.
crowd: 0, or 4 to 8 people behind the actors; crowd_act: stand | cheer | shock | sad
event: "" | money_rain | sparks | blackout | shrink (the first prop gets smaller while we watch) | slim (it
gets narrower but not shorter)
sign: a big sign of at most 4 words taken from the line, best its number; "" when the line has no strong words

Rules:
- The same character keeps the same role and look in every line.
- Something changes from each line to the next: the place, who is there, or what they do.
- At least half of the lines have 2 or 3 actors who react to each other: one wins, one loses; one asks, one refuses.
- An actor's act and mood show the feeling of the line. Use "stand" at most twice in the video.
- The first prop is the very thing the line talks about: a cereal box is cereal, a drink is bottle. Use the plain box
  only for parcels.
- A line where something gets smaller or is cut has the event shrink, with that thing as the first prop.
- A sign on about half of the lines. A number on a sign must be spoken in that line.
- "say" is a speech bubble of at most 5 words taken from the line, on at most 3 lines. Never put words in the mouth of
  a real person or company.
- Never name an actor after a real person.

Title: {title}
Lines:
{lines}

Return JSON: {{"scenes": [{{"i": 0, "place": "", "time": "day", "actors": [], "props": [], "crowd": 0, "crowd_act": "stand",
"event": "", "sign": ""}}]}}"""

_SMALL = {"the", "a", "an", "of", "to", "in", "on", "is", "it", "my", "i", "we", "you", "and", "for", "at", "this", "that"}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+", str(text).lower().replace(",", ""))


def _said(words: str, narration: str) -> bool:
    """The words on screen come from the narration: every number spoken, at least half of the other words."""
    spoken = html_scene._spoken(narration)
    if any(n not in spoken for n in html_scene._numbers(words)):
        return False
    own = [w for w in _tokens(words) if w.isalpha() and w not in _SMALL]
    heard = {w[:5] for w in _tokens(narration)}
    return not own or sum(w[:5] in heard for w in own) * 2 >= len(own)


def _priced(words: str, narration: str) -> str:
    """A price on screen keeps the currency sign it is written with in the line."""
    return re.sub(r"(?<![$€£₹\d.,])\d[\d.,]*", lambda m: next(
        (c + m[0] for c in "$€£₹" if c + m[0].rstrip(".,") in narration), m[0]), words)


def _figures(words: str) -> str:
    words = re.sub(r"(?<![$\d.,])(\d[\d.,]*)\s+dollars?\b", r"$\1", words, flags=re.I)
    return re.sub(r"(\$)(\d{4,})(?![\d,])|(?<![\d.,$])(\d{5,})(?![\d,])",
                  lambda m: f"{m[1] or ''}{int(m[2] or m[3]):,}", words)


def same_people(scenes: list[dict]) -> None:
    looks: dict[tuple[str, int], int] = {}
    for s in scenes:
        taken: list[int] = []
        roles: list[str] = []
        for a in s["actors"]:
            key = (a["role"], roles.count(a["role"]))
            look = looks.get(key, a["look"])
            if look in taken:
                look = next(x for x in range(LOOKS) if x not in taken)
            looks.setdefault(key, look)
            a["look"] = look
            taken.append(look)
            roles.append(a["role"])


def dull(scenes: list[dict]) -> list[str]:
    """Why a scene plan would bore: people alone in most lines, or one place for four lines in a row."""
    out = []
    pairs = sum(len(s["actors"]) > 1 for s in scenes)
    if len(scenes) >= 4 and pairs * 2 < len(scenes):
        out.append(f"only {pairs} of {len(scenes)} lines have two people who react to each other; at least half must")
    for i in range(len(scenes) - 3):
        if len({s["place"] for s in scenes[i:i + 4]}) == 1:
            out.append(f"lines {i} to {i + 3} all happen in the same place; move some of them")
            break
    return out


def _one(value, allowed: tuple, default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def check(scene, narration: str, seed: int = 0) -> dict | None:
    """A scene the renderer can draw, or None when it names no known place."""
    if not isinstance(scene, dict) or scene.get("place") not in PLACES:
        return None
    actors = []
    for k, a in enumerate(x for x in (scene.get("actors") or [])[:3] if isinstance(x, dict)):
        say = str(a.get("say") or "").strip()
        look, act, hold = a.get("look"), _one(a.get("act"), ACTS, "talk"), _one(a.get("hold"), PROPS, "")
        actors.append({"role": _one(a.get("role"), ROLES, "person"), "act": "talk" if act == "carry" and not hold else act,
                       "mood": _one(a.get("mood"), MOODS, "calm"), "flip": k > 0,
                       "look": look % LOOKS if isinstance(look, int) else k, "hold": hold,
                       "say": say if say and len(say.split()) <= 5 and _said(say, narration) else ""})
    sign = _figures(_priced(str(scene.get("sign") or "").strip(), narration))
    for a in actors:
        a["say"] = "" if _tokens(a["say"]) == _tokens(sign) else _priced(a["say"], narration)
    crowd = scene.get("crowd")
    props = [p for p in (scene.get("props") or []) if isinstance(p, str) and p in PROPS][:2]
    if not actors and not props:
        return None
    return {"place": scene["place"], "time": _one(scene.get("time"), TIMES, "day"), "actors": actors, "props": props,
            "crowd": max(4, min(8, crowd)) if isinstance(crowd, int) and crowd > 0 else 0,
            "crowd_act": _one(scene.get("crowd_act"), ("stand", "cheer", "shock", "sad"), "stand"),
            "event": _one(scene.get("event"), EVENTS, ""), "seed": seed,
            "sign": sign.upper() if sign and len(sign.split()) <= 5 and _said(sign, narration) else ""}


def describe(s: dict) -> str:
    who = ", ".join(f"{a['mood']} {a['role']} ({a['act']})" for a in s["actors"])
    return f"cartoon: {s['place'].replace('_', ' ')} at {s['time']}" + (f", {who}" if who else "") \
        + (f", {', '.join(s['props'])}" if s["props"] else "") + (f", crowd ({s['crowd_act']})" if s["crowd"] else "") \
        + (f", {s['event'].replace('_', ' ')}" if s["event"] else "")


def plan(brain, script: dict, log=print) -> bool:
    """Puts a checked scene on every beat (beat["toon"]). False: some lines have none, the video is made the usual way."""
    beats = script.get("beats") or []
    scenes: dict[int, dict] = {}
    for _ in range(2):
        left = [i for i in range(len(beats)) if i not in scenes]
        if not left:
            break
        lines = "\n".join(f"{i}: {beats[i].get('narration', '')}" for i in left)
        try:
            data, _ = brain.ask_json("writer", PROMPT.format(
                places=" | ".join(PLACES), roles=" | ".join(ROLES), acts=" | ".join(ACTS), moods=" | ".join(MOODS),
                props=" | ".join(PROPS), title=script.get("title", ""), lines=lines), temperature=0.6)
        except Exception as e:  # noqa: BLE001 - the usual pictures take over
            log(f"  cartoon: scene plan failed ({type(e).__name__}: {str(e)[:80]})")
            continue
        for s in (data or {}).get("scenes") or [] if isinstance(data, dict) else []:
            i = s.get("i") if isinstance(s, dict) else None
            if isinstance(i, int) and i in left:
                ok = check(s, beats[i].get("narration", ""), seed=i)
                if ok:
                    scenes[i] = ok
    gaps = [i for i in range(len(beats)) if i not in scenes]
    if gaps and len(gaps) * 4 <= len(beats):
        for i in gaps:
            near = scenes.get(i - 1) or scenes.get(i + 1)
            ok = near and check(dict(near, event=""), beats[i].get("narration", ""), seed=i)
            if ok:
                scenes[i] = ok
        log(f"  cartoon: {len(gaps)} line(s) without a scene of their own carry on the one next to them")
    if not beats or len(scenes) < len(beats):
        log(f"  cartoon: only {len(scenes)}/{len(beats)} lines have a scene; made with pictures instead")
        return False
    why = dull([scenes[i] for i in range(len(beats))])
    if why:
        log(f"  cartoon: planned again: {'; '.join(why)}")
        try:
            data, _ = brain.ask_json("writer", PROMPT.format(
                places=" | ".join(PLACES), roles=" | ".join(ROLES), acts=" | ".join(ACTS), moods=" | ".join(MOODS),
                props=" | ".join(PROPS), title=script.get("title", ""),
                lines="\n".join(f"{i}: {b.get('narration', '')}" for i, b in enumerate(beats)))
                + f"\nYour last plan was refused: {'; '.join(why)}.", temperature=0.6)
            new = {s["i"]: check(s, beats[s["i"]].get("narration", ""), seed=s["i"]) for s in data["scenes"]
                   if isinstance(s.get("i"), int) and 0 <= s["i"] < len(beats)}
            new = {i: s for i, s in new.items() if s}
            if len(new) == len(beats) and len(dull([new[i] for i in range(len(beats))])) < len(why):
                scenes = new
        except Exception as e:  # noqa: BLE001
            log(f"  cartoon: second plan failed ({type(e).__name__}); keeping the first")
    same_people([scenes[i] for i in range(len(beats))])
    for i, b in enumerate(beats):
        b["toon"], b["see"] = scenes[i], describe(scenes[i])
        b["visual"], b["chart"] = "toon", None
    log(f"  cartoon: {len(beats)} scenes planned")
    return True


def record(channel: dict, scenes: list[tuple[dict, float]], size: tuple[int, int], work: Path, log=print) -> list[Path]:
    """One silent clip per (scene, seconds), all in one browser (opening and closing it can take a minute)."""
    from playwright.sync_api import sync_playwright
    theme, t0 = html_scene.theme_for(channel), time.time()
    w, h = size
    source = (html_scene.SCENES / "toon.html").read_text(encoding="utf-8").replace("/*FONTS*/", html_scene._font_css(theme))
    out = []
    with sync_playwright() as pw:
        browser = html_scene._launch(pw)
        try:
            page = browser.new_page(viewport={"width": w, "height": h})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)[:160]))
            for i, (scene, seconds) in enumerate(scenes):
                mp4 = (Path(work) / f"toon_{i:02d}.mp4").resolve()
                html = mp4.with_suffix(".html")
                html.write_text(source.replace("/*DATA*/{}", json.dumps(
                    dict(scene, width=w, height=h, seconds=seconds, theme=theme), ensure_ascii=False)), encoding="utf-8")
                page.goto(html.as_uri())
                page.evaluate("window.ready")
                proc = subprocess.Popen(
                    [ff.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", str(FPS),
                     "-c:v", "mjpeg", "-i", "-", "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
                     "-crf", "16", "-r", "30", str(mp4)], stdin=subprocess.PIPE)
                try:
                    for k in range(max(1, round(seconds * FPS))):
                        page.evaluate(f"window.draw({k / FPS:.5f})")
                        proc.stdin.write(page.screenshot(type="jpeg", quality=92))
                    page.evaluate(f"window.draw({seconds * 0.6:.3f})")
                    page.screenshot(path=str(mp4.with_suffix(".jpg")), type="jpeg", quality=92)
                finally:
                    proc.stdin.close()
                    code = proc.wait(timeout=300)
                    html.unlink(missing_ok=True)
                if errors or code != 0 or not mp4.exists():
                    raise RuntimeError(f"cartoon scene {i + 1} failed: {errors[:1] or code}")
                out.append(mp4)
        finally:
            browser.close()
    log(f"  cartoon: {len(out)} scenes recorded in {time.time() - t0:.0f} s")
    return out
