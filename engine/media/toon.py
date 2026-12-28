"""Acted cartoon scenes for story Shorts: a place, up to three characters who act the line, props, a sign, a bubble.
Drawn by scenes/toon.html on the recorder of html_scene.py, so a video needs no picture allowance."""
from __future__ import annotations

import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

from . import ffmpeg as ff
from . import html_scene

PLACES = ("street", "city", "shop", "restaurant", "office", "home", "factory", "power_plant", "data_center", "bank", "field", "stage",
          "airport", "court", "harbour", "prison", "school")
OUTDOORS = ("street", "city", "factory", "power_plant", "bank", "field", "harbour")
ROLES = ("boss", "worker", "engineer", "seller", "banker", "scientist", "customer", "gamer", "person")
ACTS = ("stand", "talk", "point", "think", "shock", "cheer", "sad", "wave", "walk", "run", "type", "write", "phone", "carry")
MOODS = ("calm", "happy", "sad", "angry", "shock")
PROPS = ("money", "coin", "box", "phone", "laptop", "server", "robot", "bulb", "bolt", "bill", "house", "truck", "cart",
         "lock", "clock", "chart_up", "chart_down", "contract", "fan", "card", "bag", "pizza", "trophy", "cereal", "chips", "bottle",
         "cookies", "menu", "steak", "chicken", "burger", "star", "pudding", "plane", "shoe", "rock", "paperclip", "can", "vacuum",
         "trolley", "ticket", "tv", "pencil", "envelope", "gavel", "vending", "chocolate", "pin", "scissors", "barcode", "jet",
         "ship", "ice", "puddle", "newspaper", "sketch", "crown", "wagon", "sack", "ring", "certificate")
SINCE = {"bulb": 1880, "bolt": 1880, "vending": 1885, "fan": 1890, "can": 1890, "cereal": 1895, "chips": 1900, "vacuum": 1905, "truck": 1910,
         "gamer": 1980, "plane": 1925, "airport": 1930, "trolley": 1937, "tv": 1945, "jet": 1950, "power_plant": 1955, "card": 1958,
         "robot": 1960, "server": 1965, "data_center": 1965, "barcode": 1974, "laptop": 1990, "phone": 1880}
BEFORE = {"airport": "harbour", "power_plant": "factory", "data_center": "office", "gamer": "person", "truck": "wagon", "type": "write",
          "phone": "envelope", "laptop": "sketch", "plane": "ship", "jet": "ship"}
EVENTS = ("", "money_rain", "sparks", "blackout", "shrink", "slim", "snow")
TIMES = ("day", "sunset", "night")
FPS = 20
LOOKS = 8
BUBBLES = 3

WRITER_RULE = (
    "CARTOON STORY: this video is an acted cartoon. Tell it through ordinary people (a seller, a boss, a worker, a "
    "customer) who do something in every line: someone wants something, something gets in the way, it turns, it pays "
    "off. Every line names an action or a change that can be seen. No text-only lines and no charts. Line 1 is a "
    "statement from the notes with the famous name and the figure of the story (\"A student drew the Nike Swoosh for 35 "
    "dollars\"), never a question: a name or a figure in a question cannot be confirmed. The title has the famous name.")

PROMPT = """You direct a short cartoon. For EVERY line below choose the scene that acts out exactly what the line says.
A viewer with the sound off must understand the line from the scene.

Allowed values only:
year: the year in which the line happens, as a number; a line keeps the year of the line before until the story moves on
place: {places} (school is a classroom)
time: day | sunset | night
actors: 0 to 3, each {{"role": one of {roles}, "act": one of {acts}, "mood": one of {moods}, "look": 0-5, "say": ""}}
role: boss wears a suit (a founder, manager, professor, lawyer or official); worker and engineer wear a hard hat and a vest (only
  someone who builds or repairs); seller wears an apron; person and customer wear everyday clothes (a student, a driver, a visitor)
look: 0 light skin, short brown hair | 1 brown skin, short curly hair | 2 light skin, long ginger hair | 3 tan skin, black
  hair in a bun | 4 dark skin, short black hair | 5 light skin, short grey hair | 6 light skin, long grey hair | 7 dark skin,
  short grey hair.
  Someone the story calls she or her has look 2, 3 or 6; he or him has 0, 1, 4, 5 or 7. Someone old or retired has grey hair.
  The actor who stands for a real person has the look closest to how that person really looked
props: 0 to 2 of {props}. An actor with act "carry" needs "hold": the prop the line is about.
crowd: 0, or 4 to 8 people behind the actors; crowd_act: stand | cheer | shock | sad
event: "" | money_rain | sparks | blackout | shrink (the first prop gets smaller while we watch) | slim (it
gets narrower but not shorter) | snow (outdoors only)
sign: a big sign of at most 4 words taken from the line, best its number; "" when the line has no strong words

Rules:
- The main character is one actor, in at least two thirds of the lines, always with the same role and look; the others
  keep theirs too.
- Everything in a scene must exist in its year: in 1806 goods travel by ship from the harbour or by wagon, news comes in
  a newspaper and people write on paper.
- Something changes from each line to the next: the place, who is there, or what they do.
- At least half of the lines have 2 or 3 actors who react to each other: one wins, one loses; one asks, one refuses.
- An actor's act and mood show the feeling of the line. Use "stand" at most twice in the video.
- At least two thirds of the lines have a prop. The first prop is the very thing the line talks about: a cereal box is cereal, a drink is bottle. Use the plain box
  only for parcels.
- A line where something gets smaller or is cut has the event shrink, with that thing as the first prop.
- A sign on about half of the lines. A number on a sign must be spoken in that line.
- "say" is what an actor calls out at this moment: a question or an exclamation of at most 4 words taken from the line, with
  its ? or ! ("Flights for life?"), on at most 3 lines; empty everywhere else. Never put words in the mouth of a real person
  or company.
- Never name an actor after a real person.

Title: {title}
Lines:
{lines}

Return JSON: {{"scenes": [{{"i": 0, "year": 0, "place": "", "time": "day", "actors": [], "props": [], "crowd": 0, "crowd_act": "stand",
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


_NUMBER = "|".join([*html_scene._UNITS, *html_scene._TENS, *html_scene._SCALES, "and", "point"])
_AMOUNT = re.compile(rf"([$€£₹])\s?(\d[\d,.]*(?:[\s-]+(?:{'|'.join(html_scene._SCALES)})\b)?)|"
                     rf"\b((?:(?:{_NUMBER}|\d[\d,.]*)[\s-]+)+)dollars?\b", re.I)


_NEXT_AMOUNT = re.compile(r"\b(?:w[io]n\w*|spen\w+|paid|pay\w*|earn\w*|made|got|los[te]\w*|cost\w*|worth|sold|bet|for|to)\s+"
                          r"(?:\w+\s+)?(\d[\d,]*\d)(?=\s*(?:[.!?;,]|and\b|$))", re.I)


def _priced(words: str, narration: str) -> str:
    """A price on screen has its currency sign, also when the line says it in words ("two hundred thousand dollars") or
    names the currency only once ("he bet 8,000 dollars and won almost 16,000")."""
    signs = {n: m[1] or "$" for m in _AMOUNT.finditer(narration)
             for x in [m[2] or m[3]] for n in (*html_scene._numbers(x), *html_scene._word_runs(x))}
    for x in _NEXT_AMOUNT.findall(narration) if signs else ():
        if "," in x or not 1500 <= int(x) <= 2100:
            signs.setdefault(html_scene._numbers(x)[0], next(iter(signs.values())))

    def price(m):
        sign = signs.get(next(iter(html_scene._numbers(m[1])), None))
        return sign + m[1] if sign else m[0]
    return re.sub(r"(?<![$€£₹\d.,])(\d[\d.,]*)(\s+dollars?\b)?", price, words, flags=re.I)


def _spelled(words: str, narration: str) -> str:
    heard = _tokens(narration)
    return re.sub(r"[A-Za-z]{5,}", lambda m: m[0] if m[0].lower() in heard else next(
        (w for w in heard if w[:5] == m[0].lower()[:5]), m[0]), words)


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
    shown = sum(bool(s["props"] or any(a["hold"] for a in s["actors"])) for s in scenes)
    if len(scenes) >= 4 and shown * 2 < len(scenes):
        out.append(f"only {shown} of {len(scenes)} lines show the thing they talk about; give at least half of them props")
    for i in range(len(scenes) - 3):
        if len({s["place"] for s in scenes[i:i + 4]}) == 1:
            out.append(f"lines {i} to {i + 3} all happen in the same place; move some of them")
            break
    return out


def _one(value, allowed: tuple, default: str) -> str:
    return value if isinstance(value, str) and value in allowed else default


def _then(name: str, year: int | None) -> str:
    return name if not year or year >= SINCE.get({"type": "laptop"}.get(name, name), 0) else BEFORE.get(name, "")


def check(scene, narration: str, seed: int = 0) -> dict | None:
    """A scene the renderer can draw, or None when it names no known place."""
    if not isinstance(scene, dict) or scene.get("place") not in PLACES:
        return None
    year = scene.get("year") if isinstance(scene.get("year"), int) and 1000 <= scene["year"] <= datetime.now().year else None
    place, actors = _then(scene["place"], year), []
    for k, a in enumerate(x for x in (scene.get("actors") or [])[:3] if isinstance(x, dict)):
        say = _spelled(str(a.get("say") or "").strip(), narration)
        look, act, hold = a.get("look"), _one(_then(_one(a.get("act"), ACTS, "talk"), year), ACTS, "talk"), _then(_one(a.get("hold"), PROPS, ""), year)
        actors.append({"role": _then(_one(a.get("role"), ROLES, "person"), year), "act": "talk" if act == "carry" and not hold else act,
                       "mood": _one(a.get("mood"), MOODS, "calm"), "flip": k > 0,
                       "look": look % LOOKS if isinstance(look, int) else k, "hold": hold,
                       "say": say if say[-1:] in ("?", "!") and len(say.split()) <= 5 and _said(say, narration) else ""})
    sign = _figures(_priced(_spelled(str(scene.get("sign") or "").strip(), narration), narration))
    for a in actors:
        a["say"] = "" if _tokens(a["say"]) == _tokens(sign) else _priced(a["say"], narration)
    crowd = scene.get("crowd")
    props = [_then(p, year) for p in (scene.get("props") or []) if isinstance(p, str) and p in PROPS]
    event = _one(scene.get("event"), EVENTS, "")
    seen = {"harbour": {"ship"}, "restaurant": {"menu"}}.get(place, set()) | {a["hold"] for a in actors if a["act"] == "carry"}
    props = [p for p in dict.fromkeys(props) if p and (p not in seen or event in ("shrink", "slim"))][:2]
    if not actors and not props:
        return None
    return {"year": year, "place": place, "time": _one(scene.get("time"), TIMES, "day"), "actors": actors, "props": props,
            "crowd": max(4, min(8, crowd)) if isinstance(crowd, int) and crowd > 0 else 0,
            "crowd_act": _one(scene.get("crowd_act"), ("stand", "cheer", "shock", "sad"), "stand"),
            "event": "" if event == "snow" and place not in OUTDOORS or event in ("shrink", "slim") and not props else event, "seed": seed,
            "sign": sign.upper() if sign and len(sign.split()) <= 5 and _said(sign, narration) else ""}


def describe(s: dict) -> str:
    who = ", ".join(f"{a['mood']} {a['role']} ({a['act']}{' ' + a['hold'] if a['act'] == 'carry' else ''})" for a in s["actors"])
    return f"cartoon: {s['place'].replace('_', ' ')} at {s['time']}" + (f" in {s['year']}" if s.get("year") else "") \
        + (f", {who}" if who else "") \
        + (f", {', '.join(s['props'])}" if s["props"] else "") + (f", crowd ({s['crowd_act']})" if s["crowd"] else "") \
        + (f", {s['event'].replace('_', ' ')}" if s["event"] else "")


def _ask(brain, script: dict, lines: list[int], known: dict[int, dict], more: str = "") -> dict[int, dict]:
    from ..brain import main_route
    beats, out = script["beats"], dict(known)
    data, _ = brain.ask_json(main_route(brain), PROMPT.format(
        places=" | ".join(PLACES), roles=" | ".join(ROLES), acts=" | ".join(ACTS), moods=" | ".join(MOODS),
        props=" | ".join(PROPS), title=script.get("title", ""),
        lines="\n".join(f"{i}: {beats[i].get('narration', '')}" for i in lines)) + more, temperature=0.6)
    for s in (data or {}).get("scenes") or [] if isinstance(data, dict) else []:
        i = s.get("i") if isinstance(s, dict) else None
        if isinstance(i, int) and i in lines:
            ok = check(dict(s, year=s.get("year") or (out.get(i - 1) or {}).get("year")), beats[i].get("narration", ""), seed=i)
            if ok:
                out[i] = ok
    return out


def plan(brain, script: dict, log=print) -> bool:
    """Puts a checked scene on every beat (beat["toon"]). False: some lines have none, the video is made the usual way."""
    beats = script.get("beats") or []
    scenes: dict[int, dict] = {}
    for _ in range(2):
        left = [i for i in range(len(beats)) if i not in scenes]
        if not left:
            break
        try:
            scenes = _ask(brain, script, left, scenes)
        except Exception as e:  # noqa: BLE001 - the usual pictures take over
            log(f"  cartoon: scene plan failed ({type(e).__name__}: {str(e)[:80]})")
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
            new = _ask(brain, script, list(range(len(beats))), {}, f"\nYour last plan was refused: {'; '.join(why)}.")
            if len(new) == len(beats) and len(dull([new[i] for i in range(len(beats))])) < len(why):
                scenes = new
        except Exception as e:  # noqa: BLE001
            log(f"  cartoon: second plan failed ({type(e).__name__}); keeping the first")
    same_people([scenes[i] for i in range(len(beats))])
    for s in [s for _, s in sorted(scenes.items()) if any(a["say"] for a in s["actors"])][BUBBLES:]:
        for a in s["actors"]:
            a["say"] = ""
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
            page.set_default_timeout(html_scene.PATIENCE_MS)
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
