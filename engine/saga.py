"""Story sagas for long videos (plan P3s steps 4-5, 30 Nov 2026). Owner 23 Nov: the human-story template (the Khalid
Animation channel: "long parts carry it, Shorts do not"): one hero followed through a true chapter of history, told in
parts with chapters and a cliffhanger, the same characters in every part, and teaser Shorts that lead to the episode.

config/sagas.yaml switches a channel on ({channel: {parts: 3}}). The CLOUD plans and assigns (the PC's data/state is
replaced by the cloud's copy on every pull): top_up() runs in every cloud tick and turns the channel's next planned long
slot into the next saga part, and the spoke Shorts after it into that part's teaser scenes. Each plan item carries
everything its maker needs in item["saga"] (part, story so far, cliffhanger, cast looks), so the PC needs no state.
A new saga is drafted by the writer when none is running or the last one is finished: one true hero, 2-4 recurring
people with a fixed look each (face, age, clothes, one defining detail: the storyboard puts the same words into every
shot of every part), each part's events, its true cliffhanger and two standalone scenes for teaser Shorts. A part whose
video was dropped or rejected is planned again on the next long slot, so part 2 never airs without part 1."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta

import yaml

from .config import ROOT

FILE = ROOT / "config" / "sagas.yaml"
STATE = ROOT / "data" / "state" / "sagas.json"
# A part's video counts as alive in these states; missed / rejected / skipped ones, and failed or planned ones more than
# 3 days past their slot (weekly._stale: the maker gives up), are dead and the part is planned again.
ALIVE = ("planned", "making", "made", "approved", "scheduled", "posted", "redo", "failed", "needs_source")
WINDOW_D = 8                                   # how far ahead the top-up looks for the next long slot
TITLE_MAX = 100                                # YouTube's title limit
LABEL = {"hi": "भाग"}                          # "Part" in the channel's language (English otherwise)

PLAN_PROMPT = """You plan a {parts}-part story saga for the YouTube channel "{name}" ({niche}). Every part is one long
video of 9-12 minutes, told in {language} by a storyteller narrator with short acted scenes.

Rules:
- A TRUE story from solid sources: Wikipedia has an article on the hero and on the events. No film, novel, TV series or
  game plot, no franchise character.
- ONE hero the whole saga follows (a person who lived; for a legend, one figure the sources tell of), and 2-4 other
  recurring people. Respectful to every religion and community: conflicts are told as the history of rulers, armies
  and choices, never as one community against another.
- The parts follow the story in order. Every part except the last ends on a TRUE turning point whose outcome the next
  part tells (the cliffhanger is never invented, only stopped on). The last part resolves the story.
- Each part has two "teasers": standalone true scenes from that part, each strong enough for a 45-second Short that a
  stranger understands without the saga.
- People's names in Latin letters, exactly as the writer must use them as speaker names. Titles in the language of the
  videos.
- Never repeat or closely resemble these past topics of the channel: {avoid}
{rules}
Return JSON only:
{{"title": "the saga's name: the hero's name first, 2-6 words", "search_phrase": "2-5 words people type to find it",
  "hero": "the hero's name as in cast", "era": "time and place, e.g. 'Jhansi, northern India, 1857-1858'",
  "cast": {{"<name>": "fixed look, 15-25 words: face, age, hair, clothes and ONE defining detail"}},
  "parts": [{{"n": 1, "title": "this part's title", "covers": "what happens in this part, 2-3 true sentences",
             "cliffhanger": "the true moment this part stops on ('' for the last part)",
             "teasers": ["one standalone true scene", "another one"]}}]}}"""


def parts_for(cid: str) -> int:
    """How many parts this channel's sagas have (0 = the channel tells no sagas)."""
    try:
        data = yaml.safe_load(FILE.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return 0
    try:
        return max(0, int(((data.get("channels") or {}).get(cid) or {}).get("parts") or 0))
    except (TypeError, ValueError):
        return 0


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(state: dict) -> None:
    from .core.atomic import write_json
    write_json(STATE, state)


def _statuses() -> dict[str, str]:
    """item id -> status over every week plan ('stale' for a failed / planned slot the maker has given up on)."""
    from .weekly import WEEKS_DIR, _stale
    out: dict[str, str] = {}
    for p in sorted(WEEKS_DIR.glob("*/plan.json")) if WEEKS_DIR.exists() else []:
        try:
            for it in json.loads(p.read_text(encoding="utf-8")).get("items") or []:
                st = str(it.get("status") or "")
                out[str(it.get("id"))] = "stale" if st in ("failed", "planned", "needs_source") and _stale(it) else st
        except (OSError, ValueError):
            continue
    return out


def problems(data, parts: int) -> list[str]:
    """Why a drafted saga cannot be used ([] = usable)."""
    if not isinstance(data, dict):
        return ["no saga came back"]
    out = []
    ps = [p for p in data.get("parts") or [] if isinstance(p, dict)]
    cast = data.get("cast") if isinstance(data.get("cast"), dict) else {}
    if not str(data.get("title") or "").strip():
        out.append("no title")
    if len(ps) != parts:
        out.append(f"{len(ps)} parts instead of {parts}")
    for k, p in enumerate(ps):
        if not str(p.get("title") or "").strip() or not str(p.get("covers") or "").strip():
            out.append(f"part {k + 1} has no title or events")
        if k < len(ps) - 1 and not str(p.get("cliffhanger") or "").strip():
            out.append(f"part {k + 1} has no cliffhanger")
    hero = str(data.get("hero") or "").strip()
    if not hero or hero not in cast:
        out.append("the hero has no fixed look in the cast")
    if any(len(str(v).split()) < 8 for v in cast.values()):
        out.append("a cast look is too thin to keep the same face")
    return out


def plan_new(brain, ch: dict, avoid: list[str] | None = None, log=print) -> dict | None:
    """The writer drafts a saga bible for this channel (one call, a second one when the first is unusable)."""
    from .policy import never_rules_text, topic_flags
    from .weekly import franchise_names, past_topics, topic_repeats
    parts = parts_for(ch["id"]) or 3
    avoid = list(avoid or []) + past_topics(ch["id"], limit=40)
    rules = "\n".join(x for x in (never_rules_text(), str(ch.get("writer_rules") or "")) if x)
    lang = {"hi": "Hindi (Devanagari script)", "en": "English"}.get(ch.get("language", "en"), ch.get("language", "en"))
    tried: list[str] = []
    for _attempt in range(2):
        prompt = PLAN_PROMPT.format(parts=parts, name=ch.get("name", ch["id"]), niche=ch.get("niche", ""),
                                    language=lang, avoid="; ".join(a[:70] for a in avoid[:30]) or "none",
                                    rules=rules)
        if tried:
            prompt += f"\nThe last draft could not be used ({'; '.join(tried)}). Plan a different saga."
        try:
            data, _ = brain.ask_json("writer", prompt, temperature=0.6)
        except Exception as e:  # noqa: BLE001 - no saga this time: the long slot keeps its planned topic
            log(f"saga: the writer failed ({type(e).__name__}: {str(e)[:120]})")
            return None
        probs = problems(data, parts)
        if not probs:
            text = " ".join([str(data["title"])] + [str(p.get("covers")) for p in data["parts"]])
            names = franchise_names({"topic": str(data["title"]), "angle": text})
            flags = topic_flags(text, mode="topic")             # the content gate's own mode for topics
            if names:
                probs.append(f"names a protected franchise ({', '.join(names)})")
            elif flags:
                probs.append(f"touches a never-topic ({', '.join(flags)})")
            elif topic_repeats(str(data["title"]), avoid):
                probs.append("repeats a past topic")
        if not probs:
            saga = {"id": f"{ch['id']}-{time.strftime('%Y%m%d')}-{re.sub(r'[^a-z0-9]+', '-', str(data['title']).lower())[:30].strip('-')}",
                    "title": str(data["title"]).strip(), "search_phrase": str(data.get("search_phrase") or "").strip(),
                    "hero": str(data["hero"]).strip(), "era": str(data.get("era") or "").strip(),
                    "cast": {str(k).strip(): str(v).strip() for k, v in data["cast"].items()},
                    "parts": [{"n": k + 1, "title": str(p["title"]).strip(), "covers": str(p["covers"]).strip(),
                               "cliffhanger": str(p.get("cliffhanger") or "").strip() if k < parts - 1 else "",
                               "teasers": [str(t).strip() for t in p.get("teasers") or [] if str(t).strip()][:2],
                               "item": None} for k, p in enumerate(data["parts"])],
                    "planned_at": time.time()}
            log(f"saga: new {parts}-part saga for {ch['name']}: '{saga['title']}' (hero {saga['hero']})")
            return saga
        tried = probs
        log(f"saga: draft for {ch['name']} not usable ({'; '.join(probs)})")
    return None


def info(saga: dict, part: dict, teaser: str | None = None) -> dict:
    """What a plan item carries for its maker (self-contained: the PC keeps no saga state)."""
    n = int(part["n"])
    return {"id": saga["id"], "title": saga["title"], "hero": saga["hero"], "era": saga.get("era", ""),
            "search_phrase": saga.get("search_phrase", ""), "cast": dict(saga.get("cast") or {}),
            "n": n, "of": len(saga["parts"]), "part_title": part["title"], "covers": part["covers"],
            "cliffhanger": part.get("cliffhanger", ""),
            "so_far": [p["covers"] for p in saga["parts"] if int(p["n"]) < n],
            "prev_items": {str(p["n"]): p.get("item") for p in saga["parts"] if int(p["n"]) < n and p.get("item")},
            "teaser": teaser}


MADE = ("made", "approved", "scheduled", "posted")


def _next_part(saga: dict, status: dict[str, str]) -> tuple[dict | None, bool]:
    """(the part to plan now, wait). A part follows only a MADE previous part; while the previous one is planned,
    being made, failed-but-retrying or being remade, the saga waits (the long slot keeps its own topic); a part whose
    video is dead (missed, rejected, given up) is planned again. (None, False) = the saga is finished."""
    for p in saga["parts"]:
        st = status.get(str(p.get("item"))) if p.get("item") else None
        if st in MADE:
            continue
        if st in ALIVE:
            return None, True
        return p, False
    return None, False


def top_up(brain, now: datetime | None = None, log=print) -> int:
    """Every cloud tick: each saga channel's next planned long slot (within WINDOW_D days) becomes its next saga part,
    and the spoke Shorts planned for it become the part's teaser scenes. Returns how many parts were assigned."""
    from . import autopilot
    from .config import channels
    now = now or autopilot._now()
    state, status, assigned = _load(), _statuses(), 0
    window = list(autopilot.items(0, WINDOW_D))
    for ch in channels():
        if not parts_for(ch["id"]) or ch.get("active") is False or ch.get("type") != "story":
            continue
        mine = sorted([(s, it) for s, it in window if it.get("channel") == ch["id"]], key=lambda x: autopilot._when(x[1]))
        longs = [(s, it) for s, it in mine if it.get("kind") == "long" and it.get("status") == "planned"
                 and not it.get("saga") and autopilot._when(it) > now + timedelta(hours=6)]
        if not longs:
            continue
        saga = state.get(ch["id"])
        part, wait = _next_part(saga, status) if saga else (None, False)
        if wait:                                  # the previous part is not made yet: never air part N+1 before it
            continue
        if part is None:                          # none running or the last one finished: draft the next saga
            if brain is None:
                continue
            saga = plan_new(brain, ch, log=log)
            if saga is None:
                continue
            state[ch["id"]] = saga
            part = saga["parts"][0]
        start, it = longs[0]
        old_topic = it.get("topic")
        label = LABEL.get(ch.get("language", "en"), "Part")
        topic = f"{saga['title']}: {label} {part['n']}, {part['title']}"
        autopilot.update_item(start, it["id"], topic=topic[:200], angle=part["covers"][:300], role="hub", hub=None,
                              why=f"saga part {part['n']} of {len(saga['parts'])}", feeling="emotional",
                              now_hook=None, demand=None, saga=info(saga, part), planned_topic=old_topic)
        part["item"] = it["id"]
        status[it["id"]] = "planned"
        assigned += 1
        log(f"saga: {ch['name']} {it['id']} = '{saga['title']}' part {part['n']}/{len(saga['parts'])}")
        when = autopilot._when(it)
        spokes = [(s, o) for s, o in mine if o.get("role") == "spoke" and o.get("hub") == old_topic
                  and o.get("status") == "planned"]
        if len(spokes) < len(part.get("teasers") or []):          # no cluster spokes: the next free Shorts after it
            spokes += [(s, o) for s, o in mine if o.get("kind") == "short" and o.get("status") == "planned"
                       and autopilot._when(o) > when and not o.get("role") and not o.get("owner_pick")
                       and not o.get("product") and (s, o) not in spokes]
        for (s, o), scene in zip(spokes, part.get("teasers") or []):
            autopilot.update_item(s, o["id"], topic=scene[:200], angle=f"a scene from {topic}"[:300], role="spoke",
                                  hub=topic[:200], why=f"teaser of saga part {part['n']}", now_hook=None, demand=None,
                                  saga=info(saga, part, teaser=scene), planned_topic=o.get("topic"))
            log(f"saga: teaser Short {o['id']}: {scene[:70]}")
    if assigned:
        _save(state)
    return assigned


def writer_text(si: dict | None) -> str:
    """The saga lines added to the writer's brief (story.make topic text)."""
    if not si:
        return ""
    names = ", ".join(si.get("cast") or {})
    if si.get("teaser"):
        return (f"\nSAGA SCENE: this Short tells ONE scene from part {si['n']} of the saga \"{si['title']}\" (hero: "
                f"{si['hero']}): {si['teaser']}. A viewer who never saw the saga must understand it on its own. The "
                f"people keep these exact names, also as speaker names: {names}.")
    out = [f"\nSAGA: this long video is part {si['n']} of {si['of']} of the saga \"{si['title']}\", following "
           f"{si['hero']}. Tell ONLY this part of the story: {si['covers']}"]
    if si.get("so_far"):
        out.append("The story so far (open with a recap of 2-3 narrator lines, then this part's cold open): "
                   + " ".join(si["so_far"]))
    if si.get("cliffhanger") and int(si["n"]) < int(si["of"]):
        out.append(f"End on this true cliffhanger and never resolve it: {si['cliffhanger']}. The last line says the "
                   f"story continues in part {int(si['n']) + 1} (no question to the viewer).")
    else:
        out.append("This is the final part: resolve the story and end on what it meant.")
    out.append(f"The people keep these exact names, also as speaker names: {names}.")
    out.append("The title names THIS part's own event first (never only the saga's name, so the parts' titles differ); "
               f"'part {si['n']}' is added to it automatically.")
    return "\n".join(out)


def seed(script: dict, si: dict | None, language: str = "en") -> dict:
    """The saga's era and cast looks go into the storyboard bible (the same words in every shot of every part), the
    saga reference onto the script, and a long part gets 'Part N' in its title. Idempotent (a resumed script too)."""
    if not si:
        return script
    out = dict(script)
    bible = dict(out.get("bible") or {})
    out["bible"] = {**bible, "era": si.get("era") or bible.get("era", ""),
                    "cast": {**(bible.get("cast") or {}), **(si.get("cast") or {})}}
    out["saga"] = {k: si.get(k) for k in ("id", "title", "hero", "n", "of", "teaser", "prev_items")}
    if not si.get("teaser"):
        n, title = int(si["n"]), str(out.get("title") or "")
        if title and not re.search(rf"(भाग|part)\s*{n}\b", title, re.I):
            new = f"{title} | {LABEL.get(language, 'Part')} {n}"
            if len(new) <= TITLE_MAX:
                out["title"] = new
    return out


def description_lines(script: dict, language: str = "en") -> list[str]:
    """Links to the saga's earlier parts (their YouTube ids from the week plans) for a long part's description."""
    sg = script.get("saga") or {}
    if not sg or sg.get("teaser"):
        return []
    label = LABEL.get(language, "Part")
    yt: dict[str, str] = {}
    from .weekly import WEEKS_DIR
    want = {str(v) for v in (sg.get("prev_items") or {}).values() if v}
    for p in sorted(WEEKS_DIR.glob("*/plan.json")) if want and WEEKS_DIR.exists() else []:
        try:
            for it in json.loads(p.read_text(encoding="utf-8")).get("items") or []:
                if str(it.get("id")) in want and it.get("youtube_id"):
                    yt[str(it["id"])] = str(it["youtube_id"])
        except (OSError, ValueError):
            continue
    lines = [f"{sg.get('title')}: {label} {sg.get('n')} / {sg.get('of')}"]
    for n, iid in sorted((sg.get("prev_items") or {}).items(), key=lambda x: int(x[0])):
        if str(iid) in yt:
            lines.append(f"▶ {label} {n}: https://youtu.be/{yt[str(iid)]}")
    return lines
