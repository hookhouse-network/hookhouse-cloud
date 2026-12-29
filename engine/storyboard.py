"""Storyboard: every shot SHOWS what the narrator is saying (owner, 15 Nov 2026: the videos were "text-to-image mostly"
and "missed the major objective"; make it "light, fast and accurate").

Old way: each beat searched photo/stock libraries by keyword and fell back to word cards (a story about a lake draining
into a salt mine showed a garden bridge and a card saying WHIRLPOOL). New way, per video:
1. plan()  - ONE writer call turns the script into a shot list: for each beat, what a camera would see at that moment
             (subject, action, place, era), the cast in it (fixed looks for the whole video) and the shot type:
             scene (drawn), real (a real photo of the exact named thing exists), number (one count-up card).
2. scene() - draws the shot (Cloudflare FLUX.1-schnell, then the Hugging Face FLUX.1-schnell Space; both Apache-2.0,
             free) in the channel's single look, then eyes() - a free Gemini vision check: does the picture show this
             moment, is there garbled text, anything from the wrong era? A failed picture is redrawn (max 2 more).
Light: one plan call, one picture + one check per shot, no library searches for drawn shots. Daily free quotas are
tracked (Cloudflare's 10,000 neurons end -> straight to the next source, no wasted calls)."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re
import time
from pathlib import Path

import requests
from engine.core.http import HTTP

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache" / "scenes"
QUOTA = ROOT / "data" / "state" / "image_quota.json"
ACTIONS = ("push_in", "pan_left", "pan_right", "drift_up")
TYPES = ("scene", "real", "number", "clip")
NO_TEXT = "no text, no letters, no words, no captions, no signs, no logos, no watermark"
EYES_MODEL = "gemini-3.1-flash-lite"
# 24 Nov: gemini-3.5-flash-lite's free daily quota ran out at ~05:30 IST, and from then until the 13:30 reset every
# picture went out unchecked (an unchecked picture also counts as matching at the quality gate). The Gemma models have
# their own, larger free quota and see pictures too (probe: gemma-4-26b-a4b-it gave a sensible JSON verdict).
EYES_MODELS = (EYES_MODEL, "gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemma-4-26b-a4b-it", "gemma-4-31b-it")
GROQ_EYES = "qwen/qwen3.8-27b"
_EYES_OUT: dict[str, str] = {}      # model -> the UTC day its daily quota ran out (this process): asked again tomorrow
# 23 Nov: in a burst of test calls 21 of 36 came back unchecked (Gemini: 503 "currently experiencing high demand"), and
# an unchecked picture counts as fine without anyone looking (match 0.85). A busy answer is now asked again twice.
EYES_BUSY = (429, 500, 502, 503, 504)
EYES_RETRY_S = (4, 12)
PASS = 7                                          # eyes score (0-10) a picture needs

_PLAN_TOP = """You are the storyboard artist for a {channel} video ({fmt}). The narration is split into numbered beats.
For EVERY beat decide what the viewer SEES at that exact moment, so the story is clear even with the sound off.

Video: "{title}"
Language of narration: {lang}. Era/setting hint: {era}.
{rules}
Beats:
{beats}

Return JSON only:
{{"bible": {{"era": "time and place of the story, e.g. 'Louisiana, USA, November 1980'",
            "cast": {{"ID": "fixed look of each recurring person/creature/object, 15-25 words, same in every shot"}}}},
"""
PLAN_PROMPT = _PLAN_TOP + """  "shots": [{{"i": 1, "type": "scene|real|number", "see": "...", "cast": ["ID"], "action": "push_in|pan_left|pan_right|drift_up"}}]}}

Rules for "see" (English, 18-40 words): one concrete filmable moment that matches what the beat SAYS happens - who,
doing what, where, camera angle (wide/close/aerial/low angle). Show the action itself (the drill piercing the mine, the
whirlpool swallowing the rig), not a symbol of it. Era-accurate clothes, buildings, tools. Never describe text, signs,
newspapers with readable words, logos or UI. For explanations show the mechanism (cutaway, cross-section, close-up of the
object). Vary the shots (wide, close, detail) - never the same framing twice in a row.
Rules for "type": "scene" for almost every beat. "real" ONLY when a well-known real photograph or object of exactly
this named subject surely exists (a famous ship, a landmark, a museum object). "number" for at most {max_numbers} beats
whose whole point is one striking number. One entry per beat, same order, i = beat number."""

RULES = {
    # 5 Dec: "from behind" close and medium shots of women athletes came out framed on the backside (see MODEST_SUFFIX)
    "no_faces": "Real sportspeople must never be recognisable: show them small in wide shots, in silhouette against "
                "bright light, or as hands/feet/ball/equipment close-ups (a back view only in a wide shot), never in a "
                "medium shot; generic players only.",
    # 24 Nov: the anime look test's "match on TV" for Cricket Ke Kisse came out as football: an image model turns an
    # unnamed match into football (soccer)
    "sport": "Every shot that shows play, a ground, a crowd, gear or a screen names THIS story's sport and its gear "
             "(for cricket: a cricket ground, bat, stumps and whites; for American football: a gridiron and helmets; for "
             "boxing: padded gloves, laced boots and a roped ring).",
    "myth": "Hindu epics: respectful, traditional iconography (e.g. Krishna blue-skinned with peacock feather, Karna with "
            "golden kavach armour and kundal earrings fused to his body); ancient Indian palaces, forests, chariots - "
            "never Mughal domes, minarets or modern objects; no invented rituals.",
    "kids": "",
    # P3s step 3 (30 Nov): the human-story template (one hero's scene, acted lines) needs the speaking people ON screen
    # and the same hero in every shot; the plan prompt saw only narration lines, never who speaks them.
    "human": "Human-story telling: the person at the heart of the story is the HERO. Give every speaking person a cast "
             "entry whose ID is their name exactly as written in [brackets]; the hero's entry says face, age, hair, "
             "clothes and the ONE defining detail the narration mentions (a scar, a worn cloak), in the same words for "
             "every shot. A beat marked [Name] is spoken by that person: show them speaking (close-up or medium shot) "
             "and list them in that shot's cast; the two lines of the turning-point exchange alternate the two "
             "speakers (shot, reverse shot). Close-ups for feelings, wide shots for the place, a detail shot of the "
             "defining detail once.",
}


# 6 Dec: while no AI picture source can draw, a photo-library channel's Short is filled from free photo libraries, but
# the planner still wrote drawing briefs ("a red icon pulses on the blurred screen, casting a crimson glow", "a
# mechanical hand removes four coins") and the eyes check scored the real photos against them: Money's beats got 0-3/10
# ("the lighting is blue instead of crimson") and 11 of 12 became word cards; Wild Instinct 7 of 11.
# 6 Dec 17:30: with that rule added to the drawing prompt, the planner still followed the drawing rules after it (18-40
# words, a camera angle, the action itself): "close-up photo of a pile of shiny metallic coins lying next to a white
# paper coffee cup with a cardboard sleeve on a desk". And the library was searched with the WRITER's query, a different
# picture ("empty bank vault door"), so the photo found was judged against a shot nobody searched for ("gold bars instead
# of coins and no coffee cup"): Money 15/15 word cards, Wild Instinct 10/14. Photo shots now get their own prompt: the
# planner writes the search words and the one-subject photo they find, and the search uses those words.
PHOTO_PLAN = _PLAN_TOP + """  "shots": [{{"i": 1, "query": "2-5 search words", "see": "...", "cast": ["ID"], "action": "push_in|pan_left|pan_right|drift_up"}}]}}

"""
PHOTO_RULE = ('Every shot is a real photo from a free library (Pixabay, Wikimedia Commons, Openverse, GBIF); nothing is '
              'drawn.\nRules for "query": the 2-5 plain words you would type into such a library\'s search box to find '
              'this photo ("lighthouse rocky coast", "hand holding smartphone", "elephants crossing river"); no camera, '
              'style or mood words.\nRules for "see" (English, 8-20 words): the photo that search finds, showing what '
              'the beat SAYS: one main subject in its setting, the way such a library shows it (a lighthouse on a rocky '
              'coast, a hand holding a smartphone, a herd of elephants crossing a river). Never two things that rarely '
              'share one photo (a pile of coins beside a coffee cup). No lighting colours, glows, overlays, camera '
              'moves or symbols of an idea: nothing only a film crew or an artist could make. Real signs, screens and '
              'logos are fine. A question or a feeling shows the story\'s main subject. Vary the subjects. One entry '
              'per beat, same order, i = beat number.')
LONG_OPENER_WORDS = 9
OPENER_RULE = ('\nThe opening line is long, so shot 1 also has "see2" (same rules as "see"): the picture shown during the '
               'second half of that line: one close, telling detail of the same moment (hands, feet, gear, an object, a '
               'mark on the ground), never a face, with a clearly different subject and framing from "see".')
FIRST_RULE = ('\nShot 1 decides whether anybody keeps watching. It is always a "scene": the story\'s main subject itself (the '
              'animal, the person or the thing the first line names), alone and big in the middle of the picture, lit from the '
              'front or sharp against bright light, in the very moment the first line speaks about. Never an empty place, a '
              'symbol, a crowd, or somebody bent over in the dark.')
CLIP_RULE = ('\nOne more type, "clip": a moving shot from a free stock-video library. Prefer it over "scene" for every beat '
             'such a library surely has on film: common animals, sea, waves, storms, sky, forest, city streets, traffic, '
             'crowds, hands at work, money, screens, machines, ships, rockets, buildings, ordinary people in ordinary '
             'places. At least half of the beats are clips: when a beat is about an idea, a rule, a number or a feeling, '
             'choose the ordinary filmed thing nearest to it (pay: hands counting cash; waiting: a clock, an empty '
             'street at night; a company: people working in an office; danger at sea: storm waves). For a "clip" add '
             '"query": the 2-3 plain words you would type into the library, the subject first ("storm waves", "hands '
             'counting money"). One thing only: no overlays, gauges, icons, screens with set content or two objects '
             'that rarely meet. Never a "clip" for a named person, a specific historical moment, a rare or extinct '
             'species or an exact object the library cannot have: those stay "scene" or "real".')
PHOTO_SHOTS = "_photo_shots"          # the script's shot plan was made for real photos (kept with its checkpoint)
# the version of that photo plan: 2 = PHOTO_PLAN with its own search words. A kept script with an older photo plan
# (True: the morning's rule inside the drawing prompt) is planned again in the outage (story.make, runner).
PHOTO_PLAN_V = 2


# 5 Dec (Clutch Tales 02:19, women's basketball): despite the no-faces rule the planner wrote "a close-up of the star's
# face, showing sweat and intensity" and put the star's look (ponytail, build) into 10 of 11 shots; all 22 drawings
# showed a face and 8 beats became word cards (the 01:04 version, 5 of 14 shots with a cast: 6 faces in 25 drawings).
# On the sports channels a shot that would show a face is reframed once before anything is drawn, and the people's
# looks stay out of the picture prompts (players are generic there; a described person is drawn face first).
FACE_SHOT = re.compile(
    r"\b(?:faces?|facial|eyes|expressions?|smil\w*|tears?|crying|grimac\w*|grin\w*|brow|forehead|jaw|lips|portrait|"
    r"profile|gaze|stares?|staring|looks? (?:at|into) the camera|medium(?:[ -]\w+){0,2}[ -](?:shot|close-?up))\b|"
    r"\b(?:close-?up|medium(?: close-?up)? shot|head and shoulders)\s+(?:shot\s+)?of\s+(?:the\s+|a\s+|an\s+)?"
    r"(?:[\w-]+\s+){0,2}?(?:star|player|captain|coach|batsman|batter|bowler|keeper|athlete|quarterback|referee|umpire|"
    r"man|woman|boy|girl|fan|legend|rookie|hero)\b(?!['’]s\s+(?:hands?|feet|foot|shoes?|sneakers?|gloves?|bat|ball|"
    r"jersey|back|fingers?|wrists?|boots?|cleats?|knees?|legs?|arms?|shadow))", re.I)
# a shot whose subject is a person needs a framing that hides the face (the replay of 02:19: "The star drives hard into
# the paint", "The star stands at center court, arms raised" carried no framing at all, and the model draws a face)
PERSON_SHOT = re.compile(r"(?:^|[.;]\s*)(?:the\s+|a\s+|an\s+)?(?:[\w-]+\s+){0,2}?(?:star|player|captain|coach|batsman|"
                         r"batter|bowler|keeper|athlete|quarterback|referee|umpire|rookie|legend|hero|she|he)\b", re.I)
FACELESS_FRAMING = re.compile(
    r"\b(?:wide|aerial|overhead|rafters|bird['’]?s-eye|silhouett\w*|distant|far away|tiny|small figures?)\b|"
    r"\b(?:close-?up|detail shot|tight shot|insert shot|macro shot)\b[^.;]{0,40}?\b(?:hands?|feet|foot|fingers?|"
    r"sneakers?|shoes?|boots?|cleats?|gloves?|ball|basketball|football|baseball|puck|bat|stumps|bails|racket|racquet|"
    r"net|hoop|rim|scoreboard|clock|trophy|helmet|wrists?|knees?|shadows?)\b", re.I)


def needs_reframe(see: str) -> bool:
    """A sports shot that would show a face: a face named, or a person as the subject with no hiding framing."""
    see = str(see or "")
    return bool(FACE_SHOT.search(see) or (PERSON_SHOT.search(see) and not FACELESS_FRAMING.search(see)))


# 5 Dec: 67 % of the Cloudflare redraws in the PC log (141 in 14 days, ~14,700 neurons) were "text in picture" (local
# drawings: 18 %): the FLUX family renders writing well, and 12 % of the planned scene shots (53 of 438 in 4 days) named
# something that carries it ("a monitor displaying plunging pressure statistics", "lines of green programming code",
# "the scoreboard showing ten runs from twelve balls", "Plato writing on a scroll") although the plan rules forbid it.
# Such a drawn shot is reframed in the same writer call as the sports faces, on every channel.
TEXT_SHOT = re.compile(
    r"\b(?:newspapers?|headlines?|letters?|documents?|notebooks?|pages?|written|handwrit\w*|writing|text|code|"
    r"displaying|readouts?|statistics|scoreboards?|signs?|signage|posters?|banners?|labels?|calendars?|telegrams?|"
    r"captions?|logos?|words|digits|tickers?|charts?|graphs?|spreadsheets?|menus?|inscri\w*|carved letters|"
    r"screens? (?:showing|with|full)|monitors? (?:showing|with)|maps? (?:with|showing|labell?ed))\b", re.I)
REFRAME = """Some storyboard shots for a {channel} video would show something the video never shows. Rewrite each
"see" so that it still shows the same moment, without the problem named in [brackets] after it:
[writing] no writing, numbers or data in view: leave every page, document, sign, scoreboard and lit screen out of the
picture and do not name them. Show the people, hands, objects or place instead.
[face] no sportsperson's face, never a medium shot: a close-up of hands, feet, the ball or the gear; a silhouette
against bright light; or a wide shot where the players are small (a back view only in a wide shot).
Never describe readable numbers or writing (jersey numbers, scoreboards, signs). 18-40 words, English, same story,
place and era.
Shots:
{shots}
Return JSON only: {{"shots": [{{"i": 1, "see": "..."}}]}}"""


# 6 Dec 17:57: the PC's re-plan of Money's 'Starbucks bank' Short with the photo prompt (another model answered than in
# the trial) still planned what no library photo holds: 'a sticky note reading "0% interest"', 'a wooden sign reading
# "No FDIC Insurance"', 'a bar chart labeled "Starbucks"', 'a green upward-pointing arrow graphic', 'a question mark
# etched onto glass', 'a card with a coffee cup illustration': 12 of 15 beats became word cards (the trial's plan of the
# same script: 8). Such a photo shot is rewritten once as an ordinary photo, like a drawn shot that would show writing.
PHOTO_FLAW = re.compile(
    r"[\"“”][^\"“”]{1,40}[\"“”]|\b(?:reading|labell?ed|that says|saying|with the words?|captioned|inscribed)\b|"
    r"\b(?:charts?|graphs?|arrows?|question marks?|icons?|symbols?|infographics?|diagrams?|graphics?|emojis?|"
    r"illustrat\w*|drawings?|cartoons?|renders?|rendering|overlays?|holograms?)\b", re.I)
PHOTO_REFRAME = """These shots for a {channel} video must each be a real photo from a free library (Pixabay, Wikimedia
Commons, Openverse, GBIF), but they describe something no library photo holds: written words, labels, charts, arrows,
symbols or drawings. Rewrite each as a common real photo that still shows what its narration says: "query" = the 2-5
plain words to type into such a library's search box, "see" = the photo that search finds (8-20 words, one main subject
in its setting, no written words, no symbols).
Shots (narration -> planned photo):
{shots}
Return JSON only: {{"shots": [{{"i": 1, "query": "...", "see": "..."}}]}}"""


def _reframe_photos(brain, beats: list[dict], channel: dict, log=print) -> int:
    """One writer call rewrites the planned photo shots no library holds (PHOTO_FLAW); a rewrite that still has the
    flaw is not taken. Returns how many shots changed."""
    bad = [(k, b) for k, b in enumerate(beats) if b.get("see") and PHOTO_FLAW.search(str(b["see"]))]
    if not bad:
        return 0
    shots = "\n".join(f"{k + 1}. {b.get('narration', '')} -> {b['see']}" for k, b in bad)
    try:
        ans, _ = brain.ask_json("writer", PHOTO_REFRAME.format(channel=channel.get("name", channel.get("id", "")),
                                                               shots=shots), temperature=0.3)
    except Exception as e:  # noqa: BLE001 - the eyes check still judges every photo found for these shots
        log(f"  storyboard: rewriting photo shots failed ({type(e).__name__})")
        return 0
    new = {int(s["i"]): s for s in (ans or {}).get("shots") or []
           if isinstance(s, dict) and str(s.get("i", "")).isdigit()} if isinstance(ans, dict) else {}
    fixed = 0
    for k, b in bad:
        s = new.get(k + 1) or {}
        see = str(s.get("see") or "").strip()
        if see and not PHOTO_FLAW.search(see):
            b["see"] = see
            words = re.sub(r"\s+", " ", str(s.get("query") or "")).strip()
            if words:
                b["query"] = words[:60]
            fixed += 1
    log(f"  storyboard: {fixed}/{len(bad)} photo shot(s) rewritten (words, charts or symbols no library photo has)")
    return fixed


def _problems(beat: dict, sports: bool) -> list[str]:
    """What a planned shot would show that it must not: "face" (sports channels), "writing" (drawn shots only)."""
    see = str(beat.get("see") or "")
    out = ["face"] if sports and needs_reframe(see) else []
    if beat.get("shot", "scene") == "scene" and not beat.get("chart") and TEXT_SHOT.search(see):
        out.append("writing")
    return out


def _reframe_shots(brain, beats: list[dict], channel: dict, sports: bool, log=print) -> int:
    """One writer call reframes the planned shots that would show writing (every channel) or a sportsperson's face
    (sports channels); a rewrite that still has the problem is not taken. Returns how many shots changed."""
    bad = [(k, b, p) for k, b in enumerate(beats) if b.get("see") and (p := _problems(b, sports))]
    if not bad:
        return 0
    shots = "\n".join(f"{k + 1}. {b['see']} [{', '.join(p)}]" for k, b, p in bad)
    try:
        ans, _ = brain.ask_json("writer", REFRAME.format(channel=channel.get("name", channel.get("id", "")),
                                                         shots=shots), temperature=0.3)
    except Exception as e:  # noqa: BLE001 - the draw-time checks (eyes, face) still guard these shots
        log(f"  storyboard: reframing shots failed ({type(e).__name__})")
        return 0
    new = {int(s["i"]): str(s.get("see", "")).strip() for s in (ans or {}).get("shots") or []
           if isinstance(s, dict) and str(s.get("i", "")).isdigit()} if isinstance(ans, dict) else {}
    fixed = 0
    for k, b, _p in bad:
        see = new.get(k + 1, "")
        if see and not _problems(dict(b, see=see), sports):
            b["see"] = see
            fixed += 1
    log(f"  storyboard: {fixed}/{len(bad)} shot(s) reframed (writing or a sportsperson's face in view)")
    return fixed


# ---------------------------------------------------------------- plan
def enabled(channel: dict) -> bool:
    return bool(((channel.get("style") or {}).get("ai_style"))) and (channel.get("storyboard", True) is not False)


LOOK_WORDS = "colour color black skin scales body shape head mouth jaw teeth eyes fins tail arms legs shell length size looks"
LOOK_RULE = ('\nWhat the article says about {name}:\n"""{look}"""\nIts cast entry has the ID "{name}" and is its look in the words of this text '
             'and nothing else: skin and colour, the shape of body, head, mouth, eyes and tail, its size. Never guess a colour or a part '
             'the text does not give, and leave out what the text calls tiny.')
WHOLE_ANIMAL = ("a grown animal of exactly the species and kind the story tells of, its shape and skin clear to see: a photo of a living one where "
                "it lives or a fine old drawing of all of it, both are equally good; low scores for another species or kind, a young one, a dead one "
                "on a table, a dried or torn one, an x-ray, a fossil, a cut-off part or a book page with writing")
AFTER_REAL = "the animal of image 0, alive in a new scene, keeping exactly its species, body shape, skin, head and mouth"


def reference(article: str, look: str):
    """The real picture (visuals.Visual) an animal is drawn after: of the free ones the one that shows it best. The files'
    names tell the species apart: by the pictures alone a conger eel got 10 of 10 as a pelican eel."""
    from .media import visuals
    got = [(v, p) for v in visuals.animal_pictures(article) if (p := visuals.fetch(v))]
    names = "; ".join(f"{n + 1}: {v.meta['text'][:90]}" for n, (v, _) in enumerate(got))
    scores = compare([p for _, p in got], f"This is what the {article} looks like. {look[:400]}",
                     f"{WHOLE_ANIMAL}. The files' names, trust them for the species: {names}") or [0]
    return got[scores.index(max(scores))][0] if max(scores) >= PASS else None


def _rules(channel: dict) -> str:
    from .ip_guard import RULE                      # 20 Nov: no franchise characters / real faces, every channel
    out = [RULE]
    from .story import NO_FACES
    if channel["id"] in NO_FACES:
        out += [RULES["no_faces"], RULES["sport"]]
    if channel["id"] == "itihaas_ke_raaz":
        out.append(RULES["myth"])
    from . import human_story
    if human_story.enabled(channel):
        out.append(RULES["human"])
    from .style_cards import visual_text           # S8 A16: one consistent look per channel (not random stock)
    look = visual_text(channel["id"])
    if look:
        out.append(look)
    return "\n".join(out)


def plan(brain, script: dict, channel: dict, fmt: str = "short", log=print, chunk: int = 40,
         photos: bool = False) -> bool:
    """Adds see/cast/shot/action to every beat and script['bible']. One writer call per 40 beats. False = no plan
    (the old picture search runs unchanged). photos: every shot will be a real library photo (PHOTO_PLAN + PHOTO_RULE);
    the planner's search words replace the beat's query, so the library is searched for the photo that is checked.
    style only_subject: the story's subject is drawn in every shot (no charts, number cards or library clips between);
    its one real photo is searched by the title of the story's own article.
    The first shot of a Short is always drawn, never a number card, a chart or a library picture.
    An animal is drawn after its real picture (reference) and described in the words of its article."""
    beats = script.get("beats") or []
    if not beats or all(b.get("see") for b in beats):
        return bool(beats)
    style = channel.get("style") or {}
    only = bool(style.get("only_subject")) and not photos
    animal = str((script.get("grounded") or [""])[0]) if only else ""
    look, real = "", None
    if animal:
        from .story import wikipedia_summaries
        look = wikipedia_summaries([animal], focus=LOOK_WORDS, chars=2500)
        real = reference(animal, f"{script.get('title', '')}: {look}")
        log(f"  storyboard: {animal} is drawn after {real.credit if real else 'the words of its article (no free picture shows it well)'}")
    bible = dict(script.get("bible") or {})
    t0 = time.time()
    from .human_story import speaker as _speaker
    for start in range(0, len(beats), chunk):
        part = beats[start:start + chunk]
        lines = "\n".join(f"{start + k + 1}. " + (f"[{_speaker(b)}] " if _speaker(b) else "") + str(b.get('narration', ''))
                          for k, b in enumerate(part))
        if bible:
            lines = f"(Keep this bible: {json.dumps(bible, ensure_ascii=False)})\n" + lines
        prompt = (PHOTO_PLAN if photos else PLAN_PROMPT).format(
            channel=channel.get("name", channel["id"]), fmt=fmt, title=script.get("title", ""),
            lang=channel.get("language", "en"), era=style.get("visual_era") or "from the story", rules=_rules(channel),
            beats=lines, max_numbers=0 if only else max(1, round(len(part) * (0.12 if fmt == "short" else 0.06))))
        if look:
            prompt += LOOK_RULE.format(name=animal, look=look)
        if photos:
            prompt += PHOTO_RULE
        elif clips_on(channel):
            prompt += CLIP_RULE
        opener2 = fmt == "short" and not photos and start == 0 \
            and len(str(part[0].get("narration", "")).split()) > LONG_OPENER_WORDS
        if fmt == "short" and not photos and start == 0:
            prompt += FIRST_RULE
        if opener2:
            prompt += OPENER_RULE
        # 30 Nov: a Deep Blue long got 64 of 123 shots planned (a batch came back short) and one failed batch used to
        # abort every batch after it; unplanned beats fall back to the photo search, which for Itihaas' 'ancient' era
        # (Indian, non-stock, painting sources only) rarely fits. A short batch is asked once more (the better answer
        # wins); a batch that still fails keeps the picture search and the other batches are planned anyway.
        data, best_n = None, -1
        for attempt in range(2):
            try:
                ans, _ = brain.ask_json("writer", prompt, temperature=0.4 if attempt == 0 else 0.2)
            except Exception as e:  # noqa: BLE001 - this batch keeps the old picture search
                log(f"  storyboard: writer failed on beats {start + 1}-{start + len(part)} ({type(e).__name__})")
                continue
            if not isinstance(ans, dict):
                continue
            n = sum(1 for s in ans.get("shots") or [] if isinstance(s, dict) and str(s.get("see", "")).strip())
            if n > best_n:
                data, best_n = ans, n
            if n >= 0.6 * len(part):
                break
            if attempt == 0:
                log(f"  storyboard: beats {start + 1}-{start + len(part)} came back with {n} shot(s); asking again")
        if data is None:
            continue
        got = data.get("bible") if isinstance(data.get("bible"), dict) else {}
        # 30 Nov (P3s sagas): the kept bible's cast wins per person, but people the writer adds stay in the cast
        bible = {**got, **bible, "cast": {**(got.get("cast") or {}), **(bible.get("cast") or {})}} if bible \
            else dict(got)
        shots = {int(s.get("i", 0)): s for s in data.get("shots") or [] if isinstance(s, dict) and str(s.get("i", "")).isdigit()}
        for k, b in enumerate(part):
            s = shots.get(start + k + 1)
            if not s or not str(s.get("see", "")).strip():
                continue
            b["see"] = str(s["see"]).strip()
            if opener2 and k == 0 and str(s.get("see2") or "").strip():
                b["see2"] = str(s["see2"]).strip()
            b["cast"] = [c for c in (s.get("cast") or []) if isinstance(c, str)]
            who = _speaker(b)                     # a speaking person is in their own shot, in their fixed look
            if who and who in (bible.get("cast") or {}) and who not in b["cast"]:
                b["cast"].append(who)
            b["shot"] = s.get("type") if s.get("type") in TYPES else "scene"
            first = fmt == "short" and not photos and start + k == 0
            if only or first:
                b.pop("chart", None)
                b["shot"] = "real" if b["shot"] == "real" and not first and script.get("grounded") else "scene"
                if b["shot"] == "real":
                    b["query"] = str(script["grounded"][0])
            if b["shot"] == "clip":
                words = re.sub(r"\s+", " ", str(s.get("query") or "")).strip()
                if words and clips_on(channel):
                    b["query"], b["see"] = words[:60], f"{words[:60]}, filmed for real"
                else:
                    b["shot"] = "scene"
            if photos:                            # a library photo (a number card would be one more word card, and
                b["shot"] = "real"                # the no-writing reframe is for drawings: real signs are fine)
                words = re.sub(r"\s+", " ", str(s.get("query") or "")).strip()
                if words:                         # searched for the photo that is checked, not the writer's picture
                    b["query"] = words[:60]
            b["action"] = s.get("action") if s.get("action") in ACTIONS else ""
    script["bible"] = bible
    if photos:
        script[PHOTO_SHOTS] = PHOTO_PLAN_V
    from .story import NO_FACES
    sports = channel["id"] in NO_FACES
    _reframe_shots(brain, beats, channel, sports, log)
    if photos:
        _reframe_photos(brain, beats, channel, log)
    done = sum(1 for b in beats if b.get("see"))
    for b in beats:
        if b.get("see"):
            if real:
                b["_ref"] = [real.meta["url"], real.credit]
            b["_prompt"] = prompt_for(b, bible, style, people=not sports)
            if b.get("see2"):
                b["_prompt2"] = prompt_for(dict(b, see=b["see2"]), bible, style, people=not sports)
            b["_era"] = bible.get("era", "")
            if isinstance(b.get("chart"), dict) and b["chart"].get("type"):
                # 23 Nov: the writer's animated chart (map, depth dive, size scale, compare, timeline) was overwritten
                # here in 9 of 9 beats in a week: 4 became AI pictures, 4 word cards, 1 a stock photo; none reached the
                # screen. It stays a chart; if its checks fail, the maker draws this shot instead (the _prompt above).
                b["visual"] = "chart"
            elif b["shot"] == "scene":
                b["visual"] = "scene"
            elif b["shot"] == "number" and (b.get("big_text") or re.search(r"\d", b.get("narration", ""))):
                b["visual"] = "text"
            elif b["shot"] == "clip":
                b["visual"] = "footage"
            elif b["shot"] == "real":
                b["visual"] = "footage" if photos and clips_on(channel) else "photo"
    log(f"  storyboard: {done}/{len(beats)} shots planned in {time.time() - t0:.0f}s")
    return done >= len(beats) * 0.7


def clips_on(channel: dict) -> bool:
    from .story import NO_FACES
    style = channel.get("style") or {}
    return channel.get("id") not in NO_FACES and style.get("visual_era") != "ancient" and not style.get("only_subject")


def prompt_for(beat: dict, bible: dict, style: dict, people: bool = True) -> str:
    """people=False (sports channels): the cast's looks stay out (a described person is drawn face first)."""
    cast = bible.get("cast") or {}
    who = "; ".join(f"{c}: {cast[c]}" for c in beat.get("cast") or [] if c in cast) if people else ""
    see = str(beat.get("see", ""))
    if not people:     # a bare cast ID ("STAR_PLAYER") with no description would be drawn as lettering: plain words
        for c in sorted(cast, key=len, reverse=True):
            see = re.sub(rf"\b{re.escape(c)}\b", str(c).replace("_", " ").lower(), see)
    parts = [AFTER_REAL if beat.get("_ref") else "", see, who, bible.get("era", ""), style.get("ai_style", ""),
             "vertical composition", NO_TEXT]
    return ", ".join(p for p in parts if p)


# ---------------------------------------------------------------- draw
# 20 Nov: the PC's data/state is replaced by the cloud's copy on every pull, so a block the PC hit was forgotten within
# minutes and every PC video ran ~20 minutes into the picture step and failed again, all night (the Cloudflare account
# is shared with the cloud's night book pages). The PC keeps its own marks here; both files count.
QUOTA_PC = ROOT / "data" / "pc" / "image_quota.json"


def _read(path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _quota() -> dict:
    q = _read(QUOTA)
    for k, v in _read(QUOTA_PC).items():
        q[k] = max(float(v), float(q.get(k, 0)))
    return q


# 22 Nov: Cloudflare's free allocation did NOT come back at 00:00 UTC as its pricing page says: at 00:15 and 00:23 UTC
# FLUX still answered 4006 'used up your daily free allocation' (nothing else on the account had run since 20:32 UTC).
# Community reports and a cloudflare-docs issue (#34137) describe the same: 4006 for hours after the reset, the first
# success ~24 h after the last use (a rolling window, it seems). Blocking until the next 00:00 UTC then locked the
# pictures out for a whole day after one failed call. A blocked Cloudflare source is now re-tested at most once an
# hour by ONE tiny call to the first picture model (a 4006 answer costs nothing); a pass opens it again.
# 5 Dec, Cloudflare's usage records: confirmed a rolling 24 hours (0 neurons spent on 5 Dec UTC, refused until the
# 4 Dec spending expired; refused calls are recorded with 0 neurons). Old use expires minute by minute, so the test
# runs every 15 minutes (free while refused; ~26 neurons once it draws), up to 45 minutes sooner than hourly.
PROBE_S = 900
CF_SOURCES = ("cloudflare", "cf_flux", "cf_klein", "cf_sdxl", "cf_dreamshaper")


def _write(path, q: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(q), encoding="utf-8")


def _block(source: str) -> None:
    """Free daily allowance used up: skip this source until 00:00 UTC (the documented reset); a Cloudflare source is
    re-tested hourly before that (_probe)."""
    from .core.where import in_runner
    path = QUOTA if in_runner() else QUOTA_PC
    q = _read(path)
    tomorrow = dt.datetime.now(dt.timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)
    q[source] = tomorrow.timestamp()
    q[f"at:{source}"] = time.time()                    # a later passing probe (ok:) outranks this block
    if source in CF_SOURCES:
        q[f"probe:{source}"] = time.time() + PROBE_S
    _write(path, q)


def _open(source: str) -> bool:
    q = _quota()
    if time.time() >= float(q.get(source, 0)):
        return True
    if float(q.get(f"ok:{source}", 0)) > float(q.get(f"at:{source}", 0)):
        return True                                    # a test call after the last block got a picture
    if source in CF_SOURCES and time.time() >= float(q.get(f"probe:{source}", 0)):
        return _probe()
    return False


def _probe() -> bool:
    """Does Cloudflare draw again? One small call to the first picture model (klein: a 256x256 picture, billed as a
    whole megapixel, 104.2 neurons, when it draws; FLUX-schnell: 1 step, 57.6 neurons; a refusal costs nothing); the
    result counts for every Cloudflare model (the free allocation is one per account). The next test is due PROBE_S
    later either way."""
    from .core.where import in_runner
    path = QUOTA if in_runner() else QUOTA_PC
    now, ok = time.time(), False
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    if acct and token:
        try:
            short, model = cf_models()[0]
            r = _cf_post(short, model, "a red apple on a wooden table", 1, PROBE_SIZE, steps=1, timeout=60)
            ok = bool(((r.json() or {}).get("result") or {}).get("image"))
        except (requests.RequestException, ValueError, AttributeError) as e:
            print(f"picture quota test call: {type(e).__name__}")
    q = _read(path)
    for s in CF_SOURCES:
        q[f"probe:{s}"] = now + PROBE_S
        if ok:
            q[f"ok:{s}"] = now
    _write(path, q)
    print("AI pictures: Cloudflare draws again (test call passed)" if ok else
          f"AI pictures: Cloudflare still says the free allowance is used up; next test in {PROBE_S // 60} minutes",
          flush=True)
    return ok


class NoPictures(RuntimeError):
    """Both free picture sources are used up for today: make this video after the reset, never as word cards."""


def images_blocked(local: bool = True) -> bool:
    """True when no picture source can draw now: the free cloud ones are used up (or have no key) and the PC can't
    draw locally (22 Nov: engine/media/local_sd.py, PC only, idle + plugged in, capped). local=False: for animals, which
    only the cloud's klein can draw after their real picture."""
    cf = bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID") and os.environ.get("CLOUDFLARE_API_TOKEN")) and _open("cloudflare")
    hf = bool(os.environ.get("HF_TOKEN")) and _open("hf")
    po = bool(os.environ.get("POLLINATIONS_KEY")) and _open("pollinations")
    if not local:
        return not cf
    if cf or hf or po:
        return False
    from .media import local_sd
    return not local_sd.available()


def _local(prompt: str, seed: int, size: tuple[int, int]) -> bytes | None:
    from .media import local_sd
    return local_sd.draw(prompt, seed, size)


LOCAL_TRIES = 2          # draws per scene when they come from the PC (each ~2 CPU minutes; cloud pictures: 3)


def enlarge_small(path: Path) -> None:
    """A cached picture under 650 px on its short side can only be a PC picture drawn before 22 Nov 10:00 (512 px;
    every cloud model draws 768+): enlarge it in place, or the renderer frames it as a small dark card."""
    from PIL import Image
    try:
        with Image.open(path) as im:
            small = min(im.size) < 650
    except OSError as e:
        print(f"cached picture unreadable ({path.name}): {type(e).__name__}")
        return
    if small:
        import io
        from .media import local_sd
        big = Image.open(io.BytesIO(local_sd._enlarge(path.read_bytes()))).convert("RGB")
        big.save(path, quality=93)


def reset_at() -> float:
    """When the first blocked source opens again (epoch seconds): its reset, or its next test call (Cloudflare).
    Only blocks still running count: an old, expired mark (a retired model's) used to pull this into the past."""
    q, now = _quota(), time.time()
    return min([min(float(v), float(q.get(f"probe:{k}", v))) if k in CF_SOURCES else float(v)
                for k, v in q.items() if ":" not in k and float(v) > now] or [now])


# Cloudflare picture models. FLUX-schnell (Apache 2.0) is the look we tuned for. 22 Nov: the two Stable Diffusion
# backups (SDXL-Lightning, DreamShaper-8-LCM) were unbilled (0 neurons) and drew whenever FLUX's 10,000 free daily
# neurons were gone, but Cloudflare RETIRED both on 20 Nov (HTTP 410, code 5028 'Model has been deprecated'), the day
# our posting stopped; every call since failed quietly. The names cf_sdxl/cf_dreamshaper stay in CF_SOURCES for old
# quota files.
# 23 Nov, measured in Cloudflare's own usage records (GraphQL aiInferenceAdaptiveGroups, 20-23 Nov): a FLUX-schnell
# picture costs 172.8 neurons, not ~58. Its step price is charged per 512x512 tile: a 1024x1024 picture is 4 tiles x
# (4.8 + 4 steps x 9.6). So the 10,000 free daily neurons draw only ~57 pictures (4-5 Shorts), and a Short crops that
# square to ~576x1024. FLUX.2 [klein] 4B (Apache 2.0; in Cloudflare's catalog since 15 Jan 2026) is drawn in the
# Short's own 9:16 shape. settings.yaml cf_picture_models sets the order.
# 6 Dec, Cloudflare's per-request records (aiInferenceAdaptive costMetricName1 'processed_output_mpx'): klein is billed
# per output megapixel ROUNDED UP, 104.2 neurons each (the price list's "26.05 per 512x512 tile" x 4). 576x1024
# (0.59 MP), 752x1328 (0.998 MP) and the 256x256 test call were all billed 104.2: a smaller picture saves nothing and
# a bigger one up to 1 MP is free. 720x1280 is the largest exact 9:16 with sides in multiples of 16 under 1 MP:
# 1.56x the pixels, enlarged 1.5x to 1080x1920 instead of 1.875x, same ~96 pictures a day.
CF_CATALOG = {"klein": "@cf/black-forest-labs/flux-2-klein-4b", "flux": "@cf/black-forest-labs/flux-1-schnell"}
CF_MODELS = [("flux", CF_CATALOG["flux"])]        # the default order when settings.yaml names none
KLEIN_SIZE = {"vertical": (720, 1280), "landscape": (1280, 720)}   # 0.92 MP: billed as 1 MP like anything smaller
KLEIN_MAX_PX = 1_000_000                          # one billed megapixel (kept under the decimal million to be safe)
PROBE_SIZE = (256, 256)                           # klein's test call: billed as a whole megapixel too when it draws
# (104.2 neurons, once per opening; a refused call costs 0)
DAILY_GONE = re.compile(r"4006|daily free allocation|neurons", re.I)
RETIRED = re.compile(r"5028|deprecated", re.I)
_CF_SAID: set = set()                             # odd Cloudflare answers already logged (once per model and code)


def cf_models() -> list[tuple[str, str]]:
    """The Cloudflare picture models to try, best first: settings.yaml cf_picture_models (names from CF_CATALOG);
    unknown names are skipped, and an empty or broken setting keeps CF_MODELS."""
    from .config import settings
    try:
        order = [str(m).strip() for m in (settings().get("cf_picture_models") or [])]
    except Exception:  # noqa: BLE001 - a broken setting never stops the pictures
        order = []
    return [(m, CF_CATALOG[m]) for m in dict.fromkeys(order) if m in CF_CATALOG] or list(CF_MODELS)


def _cf_post(short: str, model: str, prompt: str, seed: int, size: tuple[int, int], steps: int = 4,
             timeout: int = 120, ref: str = ""):
    """One Cloudflare picture request in the model's own format. FLUX.2 [klein] takes multipart form data even for a
    prompt alone (Cloudflare changelog, 15 Jan 2026), with a size and a seed; FLUX-schnell takes JSON with only
    prompt + steps (its schema has no seed and no size)."""
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    head = {"Authorization": f"Bearer {token}"}
    if short == "klein":
        form = {"prompt": (None, prompt[:2048]), "width": (None, str(size[0])), "height": (None, str(size[1])),
                "seed": (None, str(seed % 2_000_000_000))}
        if ref:
            form["input_image_0"] = ("reference.jpg", Path(ref).read_bytes(), "image/jpeg")
        return requests.post(url, headers=head, files=form, timeout=timeout)
    return requests.post(url, headers=head, json={"prompt": prompt[:2048], "steps": steps}, timeout=timeout)


def _full_size(data: bytes, short: str) -> bytes:
    """A klein picture is 720 px on its short side; it is enlarged once to the frame's 1080 px (Lanczos + a light
    sharpen, like the PC's own pictures; under 650 px the renderer would show a small framed card, story._v3_frame).
    A FLUX-schnell square is kept as it is."""
    if short != "klein":
        return data
    from .media import local_sd
    return local_sd._enlarge(data)


def _retired(model: str, status: int, errs: str) -> None:
    """A Cloudflare model answered 'deprecated' (410/5028): say it loudly and queue a code fix. 20 Nov the two backup
    models were retired and nothing noticed for two days."""
    msg = (f"Cloudflare retired the picture model {model} (HTTP {status}: {errs[:160]}); pick another in CF_CATALOG "
           "(settings.yaml cf_picture_models)")
    print(f"AI pictures: {msg}")
    try:
        from . import heal
        heal.report("pictures", msg)
    except Exception as e:  # noqa: BLE001 - the heal queue never stops a picture
        print(f"heal queue: {type(e).__name__}: {e}")


def _cloudflare(prompt: str, seed: int, size: tuple[int, int] = (1080, 1920), ref: str = "") -> bytes | None:
    acct, token = os.environ.get("CLOUDFLARE_ACCOUNT_ID"), os.environ.get("CLOUDFLARE_API_TOKEN")
    if not (acct and token) or not _open("cloudflare"):
        return None
    models = [m for m in cf_models() if not ref or m[0] == "klein"]
    gone = 0
    for short, model in models:
        if not _open(f"cf_{short}"):
            gone += 1
            continue
        # FLUX-schnell: prompt + 4 steps (schnell's design), always a 1024x1024 square. klein: the frame's own shape.
        want = KLEIN_SIZE["vertical" if size[1] > size[0] else "landscape"] if short == "klein" else (1024, 1024)
        for attempt in range(3):
            try:
                r = _cf_post(short, model, prompt, seed, want, ref=ref)
            except requests.RequestException:
                break
            if "image" in (r.headers.get("content-type") or ""):
                return _full_size(r.content, short)    # a model that answers with the picture itself
            try:
                j = r.json()
            except ValueError:
                break
            errs = str(j.get("errors"))
            if DAILY_GONE.search(errs):                # the real daily limit: this model is done until 00:00 UTC
                _block(f"cf_{short}")
                gone += 1
                break
            if r.status_code == 410 or RETIRED.search(errs):
                _retired(model, r.status_code, errs)   # skipped for the day; the heal queue asks for a code fix
                _block(f"cf_{short}")
                gone += 1
                break
            if r.status_code == 429:                   # 17 Nov: a per-minute limit used to block pictures for the
                time.sleep(15 * (attempt + 1))         # whole day; now it only waits a little
                continue
            img = (j.get("result") or {}).get("image")
            if img:
                return _full_size(base64.b64decode(img), short)
            said = (short, r.status_code)              # any other answer: the next model draws; said once, never silent
            if said not in _CF_SAID:
                _CF_SAID.add(said)
                print(f"AI pictures: Cloudflare {short} gave no picture (HTTP {r.status_code}: {errs[:160]}); "
                      "trying the next model", flush=True)
            break
    if models and gone == len(models):
        _block("cloudflare")
    return None


POLLINATIONS_MODEL = "zimage"          # Tongyi Z-Image Turbo (Apache 2.0: commercial use allowed); flat-rate, cheap


def _pollinations(prompt: str, seed: int, size: tuple[int, int]) -> bytes | None:
    """Third free picture source (17 Nov: Cloudflare's 10,000 daily neurons cover only ~10 Shorts for 14 channels).
    A free Pollinations account key (POLLINATIONS_KEY, no card). 402 = the free pollen is used up for today."""
    key = os.environ.get("POLLINATIONS_KEY")
    if not key or not _open("pollinations"):
        return None
    from urllib.parse import quote
    w, h = (1080, 1920) if size[1] > size[0] else (1920, 1080)     # Z-Image: up to 2.36 MP, so full HD directly
    for attempt in range(2):
        try:
            r = HTTP.get(f"https://gen.pollinations.ai/image/{quote(prompt[:1500])}", timeout=180,
                             params={"model": POLLINATIONS_MODEL, "width": w, "height": h, "seed": seed, "nologo": "true"},
                             headers={"Authorization": f"Bearer {key}"})
        except requests.RequestException:
            return None
        if r.status_code in (401, 402, 403):
            _block("pollinations")
            return None
        if r.status_code == 429:
            time.sleep(10 * (attempt + 1))
            continue
        if r.ok and r.headers.get("content-type", "").startswith("image/"):
            return r.content
        return None
    return None


def _hf(prompt: str, seed: int, size: tuple[int, int]) -> bytes | None:
    token = os.environ.get("HF_TOKEN")
    if not token or not _open("hf"):
        return None
    try:
        from gradio_client import Client
        w, h = (768, 1344) if size[1] > size[0] else (1344, 768)
        out = Client("black-forest-labs/FLUX.1-schnell", hf_token=token, verbose=False).predict(
            prompt=prompt[:1500], seed=seed, randomize_seed=False, width=w, height=h, num_inference_steps=4,
            api_name="/infer")
        path = out[0] if isinstance(out, (list, tuple)) else out
        return Path(path).read_bytes()
    except Exception as e:  # noqa: BLE001 - quota/outage: skip HF for the day only on a quota message
        if re.search(r"quota|exceeded|ZeroGPU", str(e), re.I):
            _block("hf")
        return None


def draw(prompt: str, seed: int, size: tuple[int, int], variant: int = 0, ref: str = "") -> tuple[Path, str] | None:
    """ref: the real picture to draw after; then only klein draws (no other source can look at a picture)."""
    from .ip_guard import scrub                     # 20 Nov: never draw a copyrighted character (strike risk)
    prompt, _ = scrub(prompt)
    if variant:                                    # Cloudflare takes no seed: a redraw changes the composition words
        prompt = f"{prompt}, {('different camera angle', 'closer framing', 'wider framing')[variant % 3]}"
    key = hashlib.md5(f"{prompt}|{seed}|{size}{Path(ref).stem}".encode()).hexdigest()
    dest = CACHE / f"{key}.jpg"
    if dest.exists():
        enlarge_small(dest)
        return dest, "cache"
    for name, fn in (("cloudflare", lambda: _cloudflare(prompt, seed, size, ref)),
                     ("pollinations", lambda: _pollinations(prompt, seed, size)), ("hf", lambda: _hf(prompt, seed, size)),
                     ("local_sd", lambda: _local(prompt, seed, size)))[:1 if ref else None]:  # last: the PC's own, slow and capped
        data = fn()
        if data:
            from PIL import Image
            import io
            dest.parent.mkdir(parents=True, exist_ok=True)
            Image.open(io.BytesIO(data)).convert("RGB").save(dest, quality=93)
            return dest, name
    return None


# ---------------------------------------------------------------- eyes
def _day_out(r) -> bool:
    said = str(getattr(r, "text", ""))
    return "PerDay" in said or "per day" in said


def _eyes_ask(model: str, key: str, image: str, q: str):
    """One model's answer (a busy answer or a dropped connection is asked again twice, a silent minute is not); None =
    no answer at all. Only the Gemini models take the JSON answer mode; Gemma answers in text (a ```json block)."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    head = {"x-goog-api-key": key}
    cfg = {"temperature": 0, **({"responseMimeType": "application/json"} if model.startswith("gemini") else {})}
    body = {"contents": [{"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": image}}, {"text": q}]}],
            "generationConfig": cfg}
    if model == GROQ_EYES:
        url = "https://api.groq.com/openai/v1/chat/completions"
        head = {"Authorization": f"Bearer {os.environ.get('GROQ_API_KEY')}"}
        body = {"model": model, "temperature": 0, "reasoning_effort": "none", "max_completion_tokens": 400,
                "messages": [{"role": "user", "content": [{"type": "text", "text": q}, {
                    "type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}}]}]}
    r = None
    for wait in (0,) + EYES_RETRY_S:
        if wait:
            time.sleep(wait)
        try:
            r = requests.post(url, headers=head, timeout=60, json=body)
        except requests.Timeout:
            return None
        except requests.RequestException:
            r = None
            continue
        code = getattr(r, "status_code", 200)
        if code not in EYES_BUSY or _day_out(r):            # a used-up daily quota: waiting won't help
            break
    return r


# 5 Dec: the Gemma checkers send their thinking as a first "thought" part, often quoting the asked JSON format; the
# two parts were read as one text and the first-{ to last-} slice failed ("Extra data"): 368 pictures in the PC log
# went out unchecked, most while Gemini's daily quota was used up and only Gemma was checking.
ASKED = {"shows": "8 words", "score": 0, "text": False, "suggestive": False, "wrong": "none"}   # the asked format
# (a real verdict may keep the "8 words" placeholder with its own score: 14:45 '{"shows": "8 words", "score": 8, ...')


def _echo(obj: dict) -> bool:
    """The asked format sent back unfilled (with or without the suggestive field)."""
    return not obj.get("suggestive") and ({k: v for k, v in obj.items() if k != "suggestive"}
                                          == {k: v for k, v in ASKED.items() if k != "suggestive"})


def _verdict(said: str) -> dict:
    """The verdict in a checker's answer: the last JSON object with a score (a ```json fence, a [{...}] list and
    text around it are fine; an exact echo of the asked format is skipped). ValueError when there is none."""
    dec, found, pos = json.JSONDecoder(), None, 0
    for m in re.finditer(r"[\[{]", said):
        if m.start() < pos:
            continue
        try:
            obj, pos = dec.raw_decode(said, m.start())
        except ValueError:
            continue
        if isinstance(obj, list):
            obj = next((x for x in obj if isinstance(x, dict)), None)
        if isinstance(obj, dict) and "score" in obj and not _echo(obj):
            found = obj
    if found is None:
        raise ValueError(f"no verdict in the answer ({said.strip()[:40]!r})")
    return found


SUGGESTIVE_Q = ('whether anyone is shown in a sexualized or suggestive way (framing centred on buttocks, chest or '
                'underwear; a revealing pose or outfit)')
# 6 Dec: a real library photo was asked the drawing question, so "the lighting is blue instead of crimson" or "medium
# shot instead of close-up" sank it (Money: 12 beats at 0-3/10), and any real sign, logo or app screen counted as the
# AI tell "writing in the picture". A real photo is B-roll: the right subject and setting at this moment is what counts,
# and only garbled writing or a watermark is a fault. Drawings keep the drawing question.
REAL_Q = ('This is a real photo from a free library, not a drawing. Rate how well it shows what the narration says at '
          'this moment for a viewer (0-10): the right subject, setting and action count; exact framing, lighting and '
          'colours do not. For "text" report only garbled or fake-looking writing, a watermark or a stock-site stamp '
          '(real signs, logos and screens are fine). Report anything clearly wrong (wrong animal or species, wrong '
          'era, wrong place, wrong object), and ' + SUGGESTIVE_Q + '. JSON only: ')


def _eyes_answer(im, q: str) -> str:
    import io
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    image, key = base64.b64encode(buf.getvalue()).decode(), os.environ["GEMINI_API_KEY"]
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    r = None
    groq = [GROQ_EYES] if os.environ.get("GROQ_API_KEY") else []
    for model in (*EYES_MODELS[:-2], *groq, *EYES_MODELS[-2:]):
        if _EYES_OUT.get(model) == today:
            continue
        r = _eyes_ask(model, key, image, q)
        code = getattr(r, "status_code", None)
        if code == 200:
            break
        if code == 429 and _day_out(r):
            _EYES_OUT[model] = today
            continue
        if code is not None and code not in EYES_BUSY:     # refused (bad request): another model would refuse too
            break
    if r is None or getattr(r, "status_code", 200) != 200:
        raise RuntimeError(f"eyes check unavailable ({getattr(r, 'status_code', 'no answer')})")
    said = r.json()
    if "choices" in said:
        return str(said["choices"][0]["message"]["content"] or "")
    parts = said["candidates"][0]["content"]["parts"]
    return "".join(str(p.get("text") or "") for p in parts if not p.get("thought"))   # Gemma thinks first


def compare(paths: list, narration: str, see: str, era: str = "") -> list[int] | None:
    """One look at up to 8 numbered library pictures side by side: a 0-10 score each. None = no answer. The chosen one
    still gets the full eyes check."""
    if not os.environ.get("GEMINI_API_KEY") or not paths:
        return None
    from PIL import Image, ImageDraw, ImageFont
    side, cols = 340, min(4, len(paths))
    sheet = Image.new("RGB", (cols * side, -(-len(paths) // cols) * side))
    draw = ImageDraw.Draw(sheet)
    try:
        for n, p in enumerate(paths):
            im = Image.open(p).convert("RGB")
            im.thumbnail((side - 6, side - 6))
            x, y = n % cols * side, n // cols * side
            sheet.paste(im, (x, y))
            draw.rectangle((x, y, x + 46, y + 40), fill="black")
            draw.text((x + 8, y + 2), str(n + 1), fill="white", font=ImageFont.load_default(32))
        q = (f'Narration at this moment: "{narration}"\nIntended shot: "{see}"\nStory era/place: {era or "unknown"}\n'
             f'The image shows {len(paths)} numbered real photos from free libraries. Rate how well each one shows what '
             'the narration says at this moment for a viewer (0-10): the right subject, setting and action count. Give a '
             'low score to a wrong animal, era, place or object. JSON only: {"scores": {"1": 0, "2": 0}}')
        said = _eyes_answer(sheet, q)
        got = json.loads(said[said.index("{"): said.rindex("}") + 1])["scores"]
        return [int(float(got.get(str(n + 1)) or 0)) for n in range(len(paths))]
    except Exception as e:  # noqa: BLE001
        print(f"  picture comparison skipped: {str(e)[:80] or type(e).__name__}", flush=True)
        return None


SAME_ANIMAL = ('LEFT: a real picture of the animal, only to compare with. RIGHT: the picture to judge; every question below is about '
               'the RIGHT one. "same_animal": is the animal on the right the species on the left, with its body shape, skin, head and '
               'mouth (of a black and white drawing on the left only the shapes count, of a close-up on the right only what it shows)?\n')


def eyes(path: Path, narration: str, see: str, era: str = "", real: bool = False, ref: str = "") -> dict:
    """Free Gemini vision check. {"score": 0-10, "text": bool, "wrong": str, "ok": bool}. No key/limit -> ok with
    score -1 (unchecked) so a video is never blocked by the checker itself. real: a library photo (REAL_Q).
    ref: the real picture the animal was drawn after, shown beside the drawing ("other": it became another animal)."""
    if not os.environ.get("GEMINI_API_KEY"):
        return {"score": -1, "text": False, "wrong": "", "ok": True}
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((512, 512))
    q = (f'Narration at this moment: "{narration}"\nIntended shot: "{see}"\nStory era/place: {era or "unknown"}\n'
         + (REAL_Q if real else
            'Rate how well the picture shows this moment for a viewer (0-10). Report any visible letters/text/garbled '
            'writing, anything clearly wrong (wrong era, wrong place, extra limbs, wrong object), and '
            + SUGGESTIVE_Q + '. JSON only: ')
         + '{"shows": "8 words", "score": 0, "text": false, "suggestive": false, "wrong": "none"'
         + (', "same_animal": true}' if ref else '}'))
    if ref:
        left = Image.open(ref).convert("RGB")
        left.thumbnail((512, 512))
        both = Image.new("RGB", (left.width + 20 + im.width, max(left.height, im.height)), (128, 128, 128))
        both.paste(left, (0, 0))
        both.paste(im, (left.width + 20, 0))
        im, q = both, SAME_ANIMAL + q
    try:
        j = _verdict(_eyes_answer(im, q))
        score = int(float(j.get("score") or 0))
    except Exception as e:  # noqa: BLE001 - checker down / odd answer: don't block (said, never silent)
        print(f"  eyes check skipped: {str(e)[:80] or type(e).__name__}; "
              + ("a real photo is never used unchecked" if real else "the picture is kept unchecked"), flush=True)
        return {"score": -1, "text": False, "wrong": "", "ok": True, "skipped": True}   # (a real photo is not: story)
    wrong = str(j.get("wrong") or "").strip()
    wrong = "" if wrong.lower() in ("none", "no", "n/a", "") else wrong
    text = bool(j.get("text"))
    lewd = j.get("suggestive") is True or str(j.get("suggestive")).strip().lower() in ("true", "yes")
    other = bool(ref) and str(j.get("same_animal")).strip().lower() in ("false", "no")
    return {"score": score, "text": text, "wrong": ("another animal than the real one" if other else "") or wrong or (
                "suggestive framing" if lewd else ""),
            "shows": j.get("shows", ""), "suggestive": lewd, "other": other,
            "ok": score >= PASS and not text and not lewd and not other and (not wrong or score >= 8)}   # light: nitpicks pass


# ---------------------------------------------------------------- one shot
# 5 Dec (Clutch Tales, women's basketball; the 47 drawings of two Shorts looked at by eye): with "seen from behind" the
# PC's SD1.5 model drew young women framed on their backside again and again, and the eyes check never asked about it;
# one such drawing (no face) passed every check.
# The check now reports suggestive framing; such a drawing is never kept (not even as the best of a bad lot) and the
# redraw asks for a wide shot in loose clothes (positive words only: the PC's model runs without a negative prompt).
MODEST_SUFFIX = ", wide shot, loose modest clothing"


# 6 Dec: the kept drawing was the highest score alone, so a redraw ordered for garbled writing (or a wrong detail)
# that came back clean but one point lower lost to the flawed first draw, which went into the video: 26 beats in the
# PC log redrew a first draw scored 9 and none scored higher, so each kept the first, flagged picture (plus up to 7
# first draws of 7-8), and the redraw (~19 % of Cloudflare's pictures) was paid for nothing. A checked draw that passes
# now beats any flagged one, then a draw without writing (an AI tell), then the score; unchecked ranks with flagged.
def _keep_rank(v: dict) -> tuple:
    score = v.get("score", -1)
    return (bool(v.get("ok")) and score >= 0, not v.get("text"), score)


def _shows_face(path) -> bool:
    from .story import _big_face                   # YuNet, the detector the sports rule already uses
    return _big_face(path)


# 5 Dec: on a sports channel a drawn face was found only after the eyes check and its redraws had picked the shot;
# then one more faceless draw followed, and when that showed a face too the beat became a word card (Clutch Tales
# 5 Dec 02:37: three PC draws, 464 s, a word card; 60 such redraws in 31 sports Shorts, 18 still a face).
def scene(beat: dict, era: str, size: tuple[int, int], log=print, i: int = 0, tries: int = 3,
          seed: int | None = None, faceless: str = "") -> dict | None:
    """Draw + check one beat's shot. Returns a story visual dict, or None when no free source is left today.
    faceless (sports: no real person's likeness): a draw that shows a big face is dropped before the eyes check and
    the next draw adds these framing words; None when every draw showed one (real pictures are tried next)."""
    prompt = beat.get("_prompt")
    if not prompt:
        return None
    after = _after(beat)
    best, base = None, seed if seed is not None else (int(hashlib.md5(prompt.encode()).hexdigest()[:6], 16) % 100000)
    scores, faces, lewds, kept = [], 0, 0, 0
    for t in range(tries):
        got = draw(prompt, base + t * 977, size, variant=t, **after)
        if not got:
            if after:
                from .media import local_sd
                local_sd.DROPPED.append("an animal is drawn only after its real picture")
            break
        path, src = got
        if faceless and _shows_face(path):
            faces += 1
            last = t + 1 >= tries or (src == "local_sd" and t + 1 >= LOCAL_TRIES)
            if last:
                break
            log(f"  beat {i + 1}: redraw (a real-looking face; sports rule: no likeness)")
            prompt = prompt if prompt.endswith(faceless) else prompt + faceless
            continue
        verdict = eyes(path, beat.get("narration", ""), beat.get("see", ""), era, **after)
        scores.append(verdict["score"])
        lewd = bool(verdict.get("suggestive"))
        if not lewd and not verdict.get("other") and (best is None or _keep_rank(verdict) > _keep_rank(best[1])):   # suggestive: never kept
            best = (path, verdict, src)
            kept = len(scores)
        if verdict["ok"]:
            break
        if lewd:
            lewds += 1
            prompt = prompt if prompt.endswith(MODEST_SUFFIX) else prompt + MODEST_SUFFIX
        if src == "local_sd" and t + 1 >= LOCAL_TRIES:   # 22 Nov: ~2 CPU minutes a local picture: keep the best
            break
        why = "text in picture" if verdict["text"] else (verdict["wrong"] or f"score {verdict['score']}")
        log(f"  beat {i + 1}: redraw ({why})")
    if len(scores) > 1:     # 24 Nov: does a redraw pay off? (on the PC most first drafts are redrawn, ~2 min each)
        log(f"  beat {i + 1}: eyes scores {' -> '.join(str(s) for s in scores)} "
            f"({best[2] if best else '?'}{f', kept #{kept}' if best else ''})")
    if not best:
        if faces:
            log(f"  beat {i + 1}: every drawing showed a face (sports rule: no likeness); real pictures next")
        if lewds:
            log(f"  beat {i + 1}: the drawings were suggestive (never used); real pictures next")
        return None
    path, verdict, src = best
    return {"kind": "image", "path": path, "frame": "full", "credit": _drawn(beat),
            "source": f"ai_scene_{src}", "match": max(0.0, verdict["score"]) / 10 if verdict["score"] >= 0 else 0.85,
            "eyes": verdict}


# ---------------------------------------------------------------- P3b asset bank (pictures of the last version)
# 22 Nov: a remake (gate redo) writes a new script, so every shot prompt changed and every picture was drawn again:
# Itihaas 22 Nov 12:30 was drawn three times the same morning, and the redos the potential gate then held took
# Cloudflare's free allowance and the PC's 60 local pictures. The last version's pictures of the same video are now
# offered first. Word overlap only ranks them (the same moment is written differently each time: "Kautsa bowing before
# his guru" vs "Rishi Kouts bowing before Raja Raghu" overlap 0.16); the eyes check decides, against the NEW narration.
REUSE_MIN = 0.15             # word overlap an old picture's shot needs before the eyes check looks at it
REUSE_BLIND = 0.5            # overlap that is enough on its own when the eyes check is off (no key / down)
_SHOT_STOP = {"a", "an", "the", "of", "in", "on", "at", "with", "and", "or", "to", "from", "by", "for", "is", "are",
              "his", "her", "their", "its", "close", "up", "close-up", "shot", "wide", "view", "scene", "showing",
              "shows", "while", "as", "into", "over", "under", "behind", "front", "background", "foreground",
              "dramatic", "cinematic", "angle", "low", "high", "medium", "aerial", "camera", "frame", "framing",
              "toward", "towards", "through", "extreme", "macro", "real", "photo"}


def _shot_words(see: str) -> set[str]:
    return {re.sub(r"(?<=[a-z]{3})s$", "", w.lower()) for w in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", see or "")} \
        - _SHOT_STOP


def shot_overlap(a: str, b: str) -> float:
    """0-1: shared content words of two shot descriptions (Jaccard; camera words and plurals ignored)."""
    wa, wb = _shot_words(a), _shot_words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def same_shot(a, b) -> bool:
    """The very same shot description (a retry of the same script), spacing and case aside."""
    na, nb = (" ".join(str(x or "").lower().split()) for x in (a, b))
    return bool(na) and na == nb


SAME_SHOT_MATCH = 0.7          # a stored eyes score (match) this good is trusted again for the very same shot


def _stored_match(s: dict) -> float:
    try:
        return float(s.get("match") or 0)
    except (TypeError, ValueError):
        return 0.0


def _after(beat: dict) -> dict:
    from .media import visuals
    return {"ref": str(visuals.small_copy(beat["_ref"][0]))} if beat.get("_ref") else {}


def _drawn(beat: dict) -> str:
    return "AI-generated image" + (f", drawn after {beat['_ref'][1]}" if beat.get("_ref") else "")


def reuse(beat: dict, bank: list[dict], era: str = "", log=print, i: int = 0) -> dict | None:
    """The best picture of the video's last version for this beat, if the eyes check says it shows THIS moment (one
    check per beat). A reused picture leaves the bank (never twice in one video). The caller keeps the opening shot
    new (the hook is what a remake must change) unless the bank holds the very same shot. The very same shot with a
    good stored eyes score needs no new check (22 Nov: a retry of the same script after the picture limit)."""
    see = str(beat.get("see") or "")
    if not see or not bank:
        return None
    cands = []
    for s in bank:
        p = Path(str(s.get("path") or ""))
        if s.get("kind", "image") != "image" or not str(s.get("source") or "").startswith("ai_scene") or not p.is_file():
            continue
        cands.append((shot_overlap(see, str(s.get("see") or "")), s, p))
    if not cands:
        return None
    sim, s, p = max(cands, key=lambda c: (same_shot(see, c[1].get("see")), c[0]))
    if sim < REUSE_MIN:
        return None
    if same_shot(see, s.get("see")) and _stored_match(s) >= SAME_SHOT_MATCH:
        bank.remove(s)
        log(f"  beat {i + 1}: the same shot's picture from the stopped try reused (stored match {_stored_match(s):.2f})")
        return {"kind": "image", "path": p, "frame": "full", "credit": _drawn(beat), "source": "ai_scene_reuse",
                "match": _stored_match(s), "eyes": {"score": round(_stored_match(s) * 10), "ok": True, "stored": True}}
    verdict = eyes(p, beat.get("narration", ""), see, era, **_after(beat))
    if not (verdict["ok"] and (verdict["score"] >= 0 or sim >= REUSE_BLIND)):
        log(f"  beat {i + 1}: last version's closest picture doesn't fit (overlap {sim:.2f}, eyes {verdict['score']});"
            " drawing a new one")
        return None
    bank.remove(s)
    log(f"  beat {i + 1}: picture from the last version reused (overlap {sim:.2f}, eyes {verdict['score']})")
    return {"kind": "image", "path": p, "frame": "full", "credit": _drawn(beat), "source": "ai_scene_reuse",
            "match": max(0.0, verdict["score"]) / 10 if verdict["score"] >= 0 else 0.85, "eyes": verdict}


UNCHECKED = {"score": -1, "text": False, "wrong": "", "ok": True}


def photo_verdict(vis: dict, beat: dict, era: str, real: bool = False) -> dict:
    """The eyes verdict for a photo/clip/AI picture found for a storyboard beat (score -1 = not checked: no picture,
    no intended shot, or the checker is off). real: a library photo or footage frame (asked REAL_Q)."""
    path = vis.get("path")
    if not path or not beat.get("see"):
        return dict(UNCHECKED)
    p = Path(str(path))
    if p.suffix.lower() in (".mp4", ".mov", ".webm"):
        import subprocess
        frame = p.with_suffix(".eyes.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "0.5", "-i", str(p), "-frames:v", "1", str(frame)],
                       check=False)
        if not frame.exists():
            return dict(UNCHECKED)
        p = frame
    return eyes(p, beat.get("narration", ""), beat.get("see", ""), era, real=real)


def check_photo(vis: dict, beat: dict, era: str) -> bool:
    """A library photo/clip found for a storyboard beat must also pass the eyes check (keyword matches showed a garden
    bridge for 'saltwater')."""
    v = photo_verdict(vis, beat, era)
    return v["ok"] or v["score"] < 0
