"""Brain Snack v3 maker: picks a format and a fresh rule combination (never repeating a recent one),
renders it, and writes upload.json + script.json + cover.jpg like the other makers.

Formats (research: Report 1, Brain Snack specs):
  spiral    "Attempt Spiral"    three tries to reach the picture in the middle, about 20 s
  multiply  "Multiply & Reveal" seamless loop, 15-20 s
  versus    "Snack Squad VS"    original-character battle with a running season table, 35-50 s
  ladder    "Brain Quiz Ladder" 10 timed questions, 45-65 s
  readfast  "Read it if you can" a fact revealed one word per bounce, speeding up, 20-35 s
  spot      "Only one text is real" two scams and a real message, about 25 s, only for a campaign
  gear      "The growing gear" crushes balls until it fits its ring, seamless loop, about 36 s
  swarm     "One ball vs 9,999" the crowd wakes up and becomes a picture, seamless loop, about 20 s
  strings   "Every bounce cuts 3X more" strings; the ball grows, a dark shape behind them lights up at the last cut, seamless loop, about 18 s
"""
from __future__ import annotations

import json
import random
import time
from importlib import import_module
from pathlib import Path

import cv2
import numpy as np

from ..config import ROOT
from ..media import ffmpeg
from . import audio as au
from .encode import FrameWriter, mux

HISTORY = ROOT / "data" / "snack_history.json"
FORMATS = ["spiral", "multiply", "versus", "ladder", "readfast", "colorsort", "spot", "gear", "swarm", "strings"]
READY = {"spiral", "multiply", "versus", "ladder", "readfast", "gear", "swarm", "strings"}
PC_FORMATS = {"colorsort"}          # HyperFrames formats (P3r, S3): only where HyperFrames is installed (the PC)


def ready_formats() -> set[str]:
    """Formats this machine can make now. HyperFrames formats need the CLI (the PC) and the settings switch
    `hyperframes_formats` (the off-switch); the cloud runner never picks them. Formats listed in the settings'
    `snack_retired_formats` are never picked (24 Nov S6: the 23 Nov review retired the character battles)."""
    try:
        from ..config import settings
        from ..media import hyperframes
        cfg = settings()
        on = cfg.get("hyperframes_formats", True) and hyperframes.available()
        retired = {str(f) for f in cfg.get("snack_retired_formats") or []}
    except Exception:  # noqa: BLE001 - unknown = the classic formats only
        on, retired = False, set()
    return (READY | (PC_FORMATS if on else set())) - retired
MELODY_NAMES = {
    "mountain_king": "Grieg, In the Hall of the Mountain King (1875)",
    "ode_to_joy": "Beethoven, Ode to Joy (1824)",
    "fur_elise": "Beethoven, Für Elise (1810)",
    "twinkle": "Traditional, Twinkle Twinkle Little Star",
    "turkish_march": "Mozart, Rondo alla Turca (1783)",
    "morning_mood": "Grieg, Morning Mood (1875)",
    "habanera": "Bizet, Habanera (1875)",
    "bumblebee": "Rimsky-Korsakov, Flight of the Bumblebee (1900)",
}


def load_history() -> list[dict]:
    if HISTORY.exists():
        try:
            return json.loads(HISTORY.read_text(encoding="utf-8"))
        except ValueError:
            return []
    return []


def save_history(items: list[dict]) -> None:
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(json.dumps(items[-200:], indent=1, ensure_ascii=False), encoding="utf-8")


def _combo_key(spec: dict) -> str:
    keys = ("format", "rule", "shape", "melody", "instrument", "palette", "pair", "category")
    return "|".join(str(spec.get(k, "")) for k in keys)


def made_names(channel_id: str | None = "brain_snack", weeks: int = 3) -> list[str]:
    """The video folders (<YYYYmmdd_HHMMSS>_<format>, or _<shape>_<format>) on this machine and in the week plans,
    oldest first. 18 Nov: the PC helper made spiral, spiral, versus, ladder, spiral because its
    snack_history.json is replaced by the cloud's copy on every loop (the PC never sends state back), so the
    'never twice in a row' rule saw an empty history. Folder names survive on both machines. None = every channel."""
    names = {p.name for p in (ROOT / "output").glob(f"{channel_id or '*'}/*") if p.is_dir()}
    for plan in sorted((ROOT / "data" / "weeks").glob("*/plan.json"))[-weeks:]:
        try:
            items = json.loads(plan.read_text(encoding="utf-8")).get("items", [])
        except (OSError, ValueError):
            continue
        names |= {Path(it["out_dir"]).name for it in items
                  if channel_id in (None, it.get("channel")) and it.get("out_dir")}
    return sorted(n for n in names if n[:8].isdigit() and n.rsplit("_", 1)[-1] in FORMATS)


def made_formats(channel_id: str = "brain_snack") -> list[str]:
    return [n.rsplit("_", 1)[-1] for n in made_names(channel_id)]


def new_shape(rng: random.Random, fmt: str, history: list[dict], channel_id: str = "brain_snack") -> str:
    """A picture (for the scam game: a round) this format has not shown yet; when all were shown, the one shown longest
    ago."""
    from .multiply import PICTURES
    from .spot import rounds
    options = list(rounds() if fmt == "spot" else PICTURES)
    seen = [n.split("_")[2].replace("-", " ") for n in made_names(None if fmt == "spot" else channel_id, weeks=9)
            if n.count("_") == 3 and n.endswith("_" + fmt)]
    seen += [h.get("shape") for h in history if h.get("format") == fmt]
    last = {s: i for i, s in enumerate(seen)}
    left = [s for s in options if s not in last]
    return rng.choice(left) if left else min(options, key=last.get)


TOPIC_FORMATS = {"readfast", "ladder"}          # the formats that are ABOUT a subject (fact / quiz)


def topic_every() -> int:
    """A planned topic gets a topic format (fact / quiz) when none of the last topic_every()-1 videos had one."""
    try:
        from ..config import settings
        return max(2, min(4, int(settings().get("snack_topic_every") or 4)))   # history keeps the last 3 formats
    except Exception:  # noqa: BLE001 - unreadable settings: the measured default
        return 4


def choose_format(history: list[dict], wanted: str | None = None, made: list[str] | None = None,
                  topic: str | None = None) -> str:
    if wanted:
        return wanted
    recent = (made if made is not None else []) or [h.get("format") for h in history[-3:]]
    recent = recent[-3:]
    ready = ready_formats()
    options = [f for f in FORMATS if f in ready and f not in recent[-2:]]     # never in the last two
    options = options or [f for f in FORMATS if f in ready and f not in recent[-1:]]
    # 18 Nov (owner: "you are giving the topics but you haven't generated the content according to that topics"):
    # the planned topic was dropped whenever a physics format came up. But the physics formats are the network's
    # best performers (spiral 1,088 + 1,065 views, versus 802; next best channel 172), so they alternate: after a
    # physics video, a planned topic gets a format that uses it (fact / quiz). A physics video leaves its topic in
    # the pool (make() doesn't record it as used).
    # 15 Dec: over 30 days the topic formats got a tenth of the physics formats' views on YouTube (median: quiz 106,
    # fact 90; multiply 1,098, colorsort 952, spiral 914) and made 14 of the 31 videos since 8 Dec. A planned topic
    # still gets its video, but at most one in TOPIC_EVERY (settings snack_topic_every), not every other one.
    if topic and TOPIC_FORMATS & set(options) and not any(f in TOPIC_FORMATS for f in recent[-(topic_every() - 1):]):
        options = [f for f in options if f in TOPIC_FORMATS]
        if len(options) > 1 and "ladder" in options:     # 22 Nov: a quiz only when a quiz category carries the idea
            from .ladder import category_for
            if not category_for(topic):
                options.remove("ladder")
    if len(options) == 1:
        return options[0]
    try:                                                 # P8 (27 Nov): Thompson sampling on the formats' own views
        from ..bandit import pick
        from ..content_tuning import format_scores
        return pick(options, format_scores())[0]
    except Exception as e:  # noqa: BLE001 - no numbers readable: the old weighted draw
        from ..core.quiet import noted
        noted("snack.choose_format", e)
        weights = [0.5 if f in recent else 1.0 for f in options]
        return random.choices(options, weights=weights)[0]


def new_spec(fmt: str, history: list[dict], seed: int) -> dict:
    """A rule combination not used in the last 60 videos."""
    from .multiply import PALETTES
    rng = random.Random(seed)
    used = {_combo_key(h) for h in history[-60:]}
    for _ in range(200):
        spec = {"format": fmt, "seed": rng.randrange(1, 10**6),
                "melody": rng.choice(list(au.MELODIES)), "instrument": rng.choice(list(au.INSTRUMENTS) + ["pluck"]),
                "transpose": rng.choice([0, 2, 5, -3])}
        if fmt == "spiral":
            spec.update(rule=rng.choice(["speed", "size", "boost"]), attempts=3,
                        hue_shift=round(rng.random(), 3), shape=new_shape(rng, fmt, history),
                        palette=rng.randrange(len(PALETTES)))
        elif fmt == "multiply":
            spec.update(shape=new_shape(rng, fmt, history), ball=rng.choice([8, 9, 11, 13]),
                        palette=rng.randrange(len(PALETTES)))
        elif fmt == "spot":
            spec.update(shape=new_shape(rng, fmt, history))
        elif fmt == "gear":
            from .gear import TEETH
            spec.update(shape=new_shape(rng, fmt, history), ball=rng.choice([11, 12, 13]), teeth=rng.choice(TEETH),
                        palette=rng.randrange(len(PALETTES)))
        elif fmt == "swarm":
            spec.update(shape=new_shape(rng, fmt, history), palette=rng.randrange(len(PALETTES)))
        elif fmt == "strings":
            from .strings import BOUNCES
            spec.update(shape=new_shape(rng, fmt, history), times=rng.choice(list(BOUNCES)), palette=rng.randrange(len(PALETTES)))
        elif fmt == "versus":
            from .versus import pick_pair
            spec.update(pair="|".join(pick_pair(spec["seed"])))
        elif fmt == "ladder":
            from .ladder import CATEGORIES
            spec.update(category=rng.choice(list(CATEGORIES)))
        elif fmt == "colorsort":
            from .colorsort import LAYOUTS
            spec.update(shape=new_shape(rng, fmt, history), layout=rng.randrange(len(LAYOUTS)),
                        hue_shift=round(rng.random(), 3))
        if _combo_key(spec) not in used:
            return spec
    return spec


def render_spec(spec: dict, out_dir: Path, brain=None, channel: dict | None = None, log=print) -> dict:
    """Renders one video for `spec` into out_dir/video.mp4; returns format info."""
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    silent = work / "anim.mp4"
    fmt = spec["format"]
    if fmt in ("spiral", "multiply", "versus", "gear", "swarm", "strings"):
        sim = import_module(f"{__package__}.{fmt}")
        fps = 60
        with FrameWriter(silent, fps, (1080, 1920)) as w:
            info = sim.render(spec, w, fps, log=log)
        mix = sim.soundtrack(info, spec)
    elif fmt == "ladder":
        from . import ladder
        if brain is None:
            raise ValueError("The quiz format needs the AI brain to write questions")
        quiz = spec.get("quiz") or ladder.write_quiz(brain, spec["category"], spec.get("topic"))
        spec["quiz"] = quiz
        fps = 30
        with FrameWriter(silent, fps, (1080, 1920)) as w:
            info = ladder.render(spec, quiz, (channel or {}).get("voice") or {"id": "af_bella"}, work, w, fps, log=log)
        mix = ladder.soundtrack(info, spec)
        info.pop("voice", None)
    elif fmt == "readfast":
        from . import readfast
        if brain is None and not spec.get("fact"):
            raise ValueError("The read-fast format needs the AI brain to write a fact")
        fact = spec.get("fact") or readfast.write_fact(brain, spec.get("topic"))
        spec["fact"] = fact
        fps = 60
        with FrameWriter(silent, fps, (1080, 1920)) as w:
            info = readfast.render(spec, fact, w, fps, log=log)
        mix = readfast.soundtrack(info, spec)
    elif fmt == "colorsort":                         # HyperFrames (P3r step 3): writes work/anim.mp4 itself
        from . import colorsort
        fps = 30
        info = colorsort.render(spec, work, log=log)
        mix = colorsort.soundtrack(info, spec)
    elif fmt == "spot":
        from . import spot
        fps = 30
        info = spot.render(spec, work, (channel or {}).get("voice") or {"id": "af_bella"}, log=log)
        mix = spot.soundtrack(info, spec)
        info.pop("voice")
    else:
        raise ValueError(f"Format '{fmt}' is not built yet")
    final = out_dir / "video.mp4"
    mux(silent, au.to_stereo(mix), final, work)
    info["fps"] = fps
    return info


TITLES = {
    "spiral": {
        "speed": ["Which try reaches the center? 😭", "It starts faster every try… 🧠", "Wait for the last try 😳"],
        "size": ["The ball shrinks every try… which one makes it? 😭", "Smaller ball, better chance? 🧠",
                 "Wait for the tiny ball 😳"],
        "boost": ["Every break makes it faster 😳", "Which try finally breaks through? 🧠",
                  "The boost grows every try… 😭"],
    },
}


def titles_for(spec: dict) -> list[str]:
    fmt = spec["format"]
    if fmt == "multiply":
        from .multiply import shape_name
        name = shape_name(spec)
        return [f"1 bounce = 2 balls inside a {name} (wait for the reveal) 🧠",
                f"Filling a {name} with multiplying balls 😳", "Watch it hit 100%… 🤯"]
    if fmt == "spot":
        from .spot import rounds
        return [rounds()[spec["shape"]]["title"], "Two scams, one real text: can you tell? 📱", "Only one text is real 👀"]
    if fmt == "gear":
        name = spec["shape"]
        return [f"This {name} gear grows with every ball it crushes ⚙️", f"Can the {name} grow big enough to fit the ring? 🧠",
                f"Wait until the {name} locks in 😳", f"One small gear, one big ring, one {name} 🤯",
                f"Crushing balls until the {name} fits 😌"]
    if fmt == "swarm":
        return ["One ball wakes up 9,999 others 😳", "Guess the picture before the balls finish it 👀",
                "What do 10,000 balls turn into? 🤔", "It starts with a single touch… 🤯", "Watch the grey crowd come alive 😌"]
    if fmt == "strings":
        k = spec["times"]
        return [f"Every bounce cuts {k}X more strings… guess the last number 😳", f"{k}X more strings every bounce: what is behind them? 👀",
                f"The ball grows and cuts {k}X more every time 🤯", "What do the strings hide? Wait for the last cut 🧵"]
    if fmt == "spiral" and spec.get("shape"):
        return [f"Which try reaches the {spec['shape']}? 😭", f"Can the ball get to the {spec['shape']}? 🧠",
                f"The last try goes for the {spec['shape']} 😳"]
    if fmt == "ladder":
        quiz = spec.get("quiz") or {}
        n = len(quiz.get("questions", [])) or 10
        return (quiz.get("title_options") or [])[:2] + [f"Only 1% get all {n} 🧠"]
    if fmt == "readfast":
        # 23 Nov: only these 3 fixed titles were offered, so after 3 videos every one was taken: '(Round 2)', held
        # as a repeat, swapped to 'What word did you lose it at?', and the judge: 'vague title ... mention butter vs
        # heavy cream'. The fact writer already returns titles about its fact (like the quiz's): they go first.
        own = [str(t).strip() for t in (spec.get("fact") or {}).get("title_options") or [] if str(t).strip()]
        return own[:3] + ["If you can read this, your brain is fast 🧠", "Read it before it speeds up 😳",
                          "What word did you lose it at? 👇"]
    if fmt == "versus":
        a, b = spec["pair"].split("|")
        return [f"{a} vs {b}: who wins? 🔴🔵", f"{a} gets stronger every hit… 😳", f"{b} vs {a}, rematch time 🏆"]
    if fmt == "colorsort" and spec.get("shape"):
        return ["What is it? Guess before the last tile 👀", "At what percent did you see it? 🧩",
                "Can you guess the picture in time? 🤔"]
    if fmt == "colorsort":
        return ["Wait for the last tile 😳", "Guess the last color to land 🌈", "The last swap is so satisfying 😌"]
    return TITLES.get(fmt, {}).get(spec.get("rule"), ["Satisfying physics 🧠"])


# 19 Nov review (Brain Snack Instagram: 1.6% likes, 0 shares; every caption asked "Which rule next?", even on facts).
# Per format: a real question viewers can answer about this exact video. Mosseri (2025): watch time, likes per reach
# and sends per reach weigh most; sends most for reaching non-followers.
# 22 Nov S6: the "Send it to a friend ..." line is gone. Instagram does not recommend posts to non-followers when they
# explicitly ask for shares, comments or tags (engagement bait), and the line earned nothing (0 shares on 2,105 views
# for the 20 Nov Short). Sends have to be earned by the video itself (scorecard shares rule).
CTA = {
    "readfast": ("What word did you lose it at? 👇",),
    "ladder": ("What did you score? Be honest 👇",),
    "versus": ("Who were you rooting for, and why? 👇",),
    "spiral": ("Which try did you think would make it? 👇",),
    "multiply": ("Did you guess when it would fill up? 👇",),
    "colorsort": ("At what percent did you know what it was? 👇",),
    "spot": ("Which one did you pick? 👇",),
    "gear": ("How many balls did you think it would crush? 👇",),
    "swarm": ("When did you know what it was? 👇",),
    "strings": ("Which number did you guess for the last bounce? 👇",),
}
MADE_WITH = {   # the description's "how it was made" line (true per format)
    "colorsort": "Animated from scratch in code, no AI. Every note is played by a swap.",
    "spot": "Two of these texts are scams. The names and web addresses in them are made up.",
    "gear": "Simulated and rendered from scratch with our own physics engine. Every note is a crushed ball.",
    "swarm": "10,000 balls, simulated and rendered from scratch with our own physics engine.",
    "strings": "Simulated and rendered from scratch with our own physics engine; in the big layers one drawn string stands for many.",
}
CTA_DEFAULT = ("Which rule should we try next? 👇",)
CAP_S_TEXT = "6-second"           # spiral.CAP_S: the per-try clock the viewer sees


def cta_for(fmt: str) -> tuple[str, ...]:
    return CTA.get(fmt, CTA_DEFAULT)


def _mmss(t) -> str:
    t = float(t or 0)
    return f"{int(t // 60)}:{int(t % 60):02d}"


def describe(spec: dict, info: dict) -> str:
    """What the viewer SEES and HEARS, built from the render's own numbers (facts only). 21 Nov: the potential judge
    reads text, and for a video without narration it got "spiral spiral speed twinkle marimba", so our best format
    (spiral, 1,000+ views) scored hook 3/10 and was held. This line goes into script.json "shown"."""
    fmt, total = spec["format"], float(info.get("total") or 0)
    melody = MELODY_NAMES.get(spec.get("melody"), "")
    tune = (f" Every collision plays the next note of {melody} (public domain)." if melody
            else " Every collision plays a note.")
    if fmt == "spiral":
        rule = {"speed": "starts faster", "size": "is smaller", "boost": "gets a bigger boost"}.get(spec.get("rule"),
                                                                                                    "changes")
        goal = f"{spec['shape']} in the center" if spec.get("shape") else "center"
        return (f"0:00 A glowing ball drops into a neon spiral with the question on screen. It tries to reach the "
                f"{goal} {info.get('attempts', 'several')} times, with a {CAP_S_TEXT} clock on screen for each try "
                f"(a try fails when the clock hits 0 or the ball stops); every try the ball {rule}, ricocheting off the "
                f"rings. "
                f"The last try breaks through to the {goal} at {_mmss(info.get('win_at'))}: a flash and a chord.{tune} "
                f"{total:.0f} s, the end loops back to the start.")
    if fmt == "multiply":
        from .multiply import hook_lines, shape_name
        name, (line1, line2) = shape_name(spec), hook_lines(spec)
        return (f"0:00 Big words on screen: \"{line1}\" and \"{line2}\" over a bright {name} that shrinks into one "
                f"ball inside its own outline. Every bounce makes a new ball, so the count keeps doubling, a meter counts "
                f"up to 100% and the {name} fills up live. At {_mmss(info.get('t_fill'))} it is full with "
                f"{info.get('balls') or 0:,} balls and they turn back into the {name}.{tune} {total:.0f} s.")
    if fmt == "versus":
        a, b = str(spec.get("pair", "Red|Blue")).split("|")
        return (f"0:00 {a} vs {b}: two spinning fighters battle in an arena, each with a health bar; every hit makes "
                f"the hitter stronger. {info.get('winner', a)} knocks out {info.get('loser', b)} at "
                f"{_mmss(info.get('ko_at'))}.{tune} {total:.0f} s.")
    # 22 Nov: the ladder and readfast lines never said what the viewer meets at 0:00 (the other formats all start
    # with it), so the judge scored their hook 4-6 without knowing a voiced dare / a big title opens them.
    if fmt == "ladder":
        quiz = spec.get("quiz") or {}
        qs = quiz.get("questions") or []
        hook = str(quiz.get("hook") or f"Only 1% get all {len(qs)}. Ready?")    # what ladder.render says and shows
        opening = (f"The first question card (\"{qs[0].get('q')}\") is already on screen while a voice dares you"
                   if qs else "A voice dares you")
        return (f"0:00 {opening}: \"{hook}\" (the words pop up one by one). Then a "
                f"{len(qs) or 'multi'}-question quiz ladder about {spec.get('category', 'mixed topics')}: each "
                f"question is read out with a countdown, the answer is revealed and the ladder climbs a step. "
                f"Ends asking you to comment your score. {total:.0f} s.")
    if fmt == "readfast":
        from .readfast import hook_of
        fact = str((spec.get("fact") or {}).get("fact") or "").strip()
        hook = hook_of(spec.get("fact") or {})
        if hook:                                    # 24 Nov: the fact's own teaser opens it (readfast.hook_of)
            return (f"0:00 \"{hook}\" fills the screen in big yellow letters, a small dare under it: read it if you "
                    f"can. Then the fact flashes one word at a time, faster and faster ({info.get('words', 'many')} "
                    f"words); a glowing ball bounces on every word." + (f" The fact: {fact}" if fact else ""))
        return (f"0:00 \"READ IT IF YOU CAN\" fills the screen in big yellow letters. Then a surprising fact flashes "
                f"one word at a time, faster and faster ({info.get('words', 'many')} words), daring you to keep "
                f"reading; a glowing ball bounces on every word." + (f" The fact: {fact}" if fact else ""))
    if fmt == "spot":
        return (f"0:00 Big words on screen and a voice: \"{screen_hook(spec)}\" while three phone messages pop up one after "
                f"the other. A countdown runs, then the voice gives the answers one by one, each with a stamp (SCAM or REAL) "
                f"and the clue marked in the message: " + " ".join(b["narration"] for b in info.get("beats") or [])
                + f" {total:.0f} s.")
    if fmt == "gear":
        line1, line2 = screen_lines(spec)
        return (f"0:00 Big words on screen: \"{line1}\" and \"{line2}\" while a small metal gear with a {spec['shape']} on it "
                f"rolls along the inside of a big toothed ring. Colorful balls pour in, the gear crushes every ball it "
                f"catches (each one plays a note and bursts) and grows a little each time; two counters show its size in "
                f"percent and the balls crushed. At {_mmss(info.get('t_fit'))} its teeth lock into the ring after "
                f"{info.get('crushed') or 0:,} balls: a flash, a chord and the words IT FITS!, then it shrinks back so the Short "
                f"loops. {total:.0f} s.")
    if fmt == "swarm":
        line1, line2 = screen_lines(spec)
        return (f"0:00 Big words on screen: \"{line1}\" and \"{line2}\" over a ring packed with grey balls. One bright ball "
                f"sweeps through them on a spiral; every ball it touches wakes up in color and wakes its neighbours, a counter "
                f"runs from 1 to 10,000 and the crowd swirls to climbing notes. At {_mmss(info.get('t_form'))} they all flow into "
                f"a picture, from the bottom up; at {_mmss(info.get('t_done'))} it is complete with a chord and the answer appears "
                f"in words. Then one touch turns every ball grey again, so the Short loops. {total:.0f} s.")
    if fmt == "strings":
        line1, line2 = screen_lines(spec)
        return (f"0:00 Big words on screen: \"{line1}\" and \"{line2}\" over a frame full of tight, colorful strings. A small "
                f"glowing ball drops and cuts 1 string; every bounce cuts {spec['times']} times as many as the one before, the ball "
                f"grows each time and a big counter shows the number. The cut strings whip back, swing down and hang on both sides "
                f"like curtains, each cut runs up the scale like a harp, and behind the strings a dark shape appears bit by bit. Before "
                f"the last bounce the counter shows a question mark; at {_mmss(info.get('t_done'))} the ball rips through "
                f"{info.get('last', 0):,} strings at once and the light behind shows the picture with a chord. Then all strings fly back to "
                f"their places, so the Short loops. {total:.0f} s.")
    if fmt == "colorsort" and spec.get("shape"):
        from .colorsort import hook_for
        return (f"0:00 Big words on screen: \"{hook_for(spec)}\" over a picture cut into {info.get('tiles')} shuffled "
                f"tiles that already swap fast ({info.get('swaps')} swaps), each swap a pluck that climbs higher. The "
                f"edges land first and the middle of the picture last, a counter runs up to 100%, the last three swaps "
                f"slow down; at {_mmss(info.get('t_done'))} the picture is complete with a chord and the answer appears "
                f"in words, then the tiles fly back so the Short loops. {total:.0f} s.")
    if fmt == "colorsort":
        from .colorsort import hook_for
        return (f"0:00 Big words on screen: \"{hook_for(spec)}\" over a shuffled grid of {info.get('tiles')} color "
                f"tiles that is already swapping fast into a rainbow ({info.get('swaps')} swaps), each swap a pluck "
                f"that climbs higher; the last three swaps slow down and show the last color to land; at {_mmss(info.get('t_done'))} the rainbow is complete with a "
                f"chord and a ripple, then the tiles fly back so the Short loops. {total:.0f} s.")
    return f"{fmt}: {total:.0f} s satisfying animation drawn in code."


def screen_lines(spec: dict) -> tuple[str, str]:
    return import_module(f"{__package__}.{spec['format']}").hook_lines(spec)


def screen_hook(spec: dict) -> str:
    """The words on screen at 0:00, for the potential judge's 'HOOK / FIRST LINE' (22 Nov: it was given the title,
    e.g. 'Venus vs. Birthday: Food Edition', instead of what the viewer meets first)."""
    fmt = spec["format"]
    if fmt in ("spiral", "multiply", "gear", "swarm", "strings"):
        return " ".join(screen_lines(spec))
    if fmt == "versus":
        a, b = str(spec.get("pair", "Red|Blue")).split("|")
        return f"WHO WINS? {a} or {b}? Comment now"
    if fmt == "ladder":
        quiz = spec.get("quiz") or {}
        return str(quiz.get("hook") or f"Only 1% get all {len(quiz.get('questions') or [])}. Ready?")
    if fmt == "readfast":
        from .readfast import hook_of
        return hook_of(spec.get("fact") or {}) or "READ IT IF YOU CAN"
    if fmt == "colorsort":
        from .colorsort import hook_for
        return hook_for(spec)
    if fmt == "spot":
        from .spot import HOOK
        return HOOK
    return ""


TITLE_PROMPT = """Write 6 YouTube Shorts titles for this animation on the channel "Brain Snack" (teens and adults,
United States). What the viewer sees and hears: {shown}
Rules: at most 8 words plus one emoji at the end; say what really happens (no lies, no "you won't believe"); name only
things the viewer sees above, with only the numbers given above (never a maze, level, game, obstacle course or count
that isn't there); make the viewer curious about the ending; a guessing title asks about something the video itself
reveals at the end (which try makes it, which color lands last, when it fills up), never something it doesn't show;
every title is one correct, natural sentence or question, the way a person would say it out loud;
plain everyday words in American spelling (color, center; never "mesmerizing", "ultimate", "epic", "impossible"); build every title differently.
These earlier titles are taken, so write nothing close to them: {past}
Return JSON only: {{"titles": ["...", "..."]}}"""


def ai_titles(brain, spec: dict, shown: str, channel_id: str, log=print) -> list[str]:
    """22 Nov: the physics formats had 3 fixed titles each, so their titles soon 'nearly repeat an earlier one' in the
    potential gate (only the shape name differs: 'inside a heart' vs 'inside a blob' is a 0.9 match). The writer
    drafts titles from what this video really shows; the fixed titles stay as the fallback. Fact/quiz formats already
    get titles written for their own subject."""
    if brain is None or spec["format"] in TOPIC_FORMATS | {"spot"}:
        return []
    from .. import uniq
    from ..ip_guard import hits
    past = sorted(uniq.used_titles(channel_id))[:80]
    try:
        data, _ = brain.ask_json("writer", TITLE_PROMPT.format(shown=shown, past="; ".join(past) or "none"),
                                 temperature=0.9)
    except Exception as e:  # noqa: BLE001 - the fixed titles still work
        log(f"Brain Snack titles: the writer is unavailable ({type(e).__name__}); fixed titles used")
        return []
    try:
        from ..humanize import tells
    except Exception:  # noqa: BLE001
        tells = None
    out = []
    for t in (data or {}).get("titles") or []:
        t = " ".join(str(t).split())
        if 8 <= len(t) <= 80 and t not in out and not hits(t) and not (tells and tells(t)) and true_to(t, shown):
            out.append(t)
    return out[:6]


INVENTED = ("maze", "level", "obstacle", "impossible", "game", "challenge")


def true_to(title: str, shown: str) -> bool:
    """17 Dec: written titles promised things the video never had ('Try to guess the 50th tile swap', '1 Ball vs. 67
    Neon Obstacles: The Impossible Maze'), and viewers asked what they were meant to do ("Do you mean watch you sort
    them", "was that supposed to be hard to follow?"). A title's numbers must be ones the video shows, and it names no
    maze / level / game the video doesn't have."""
    import re
    low_t, low_s = title.lower(), shown.lower()
    if set(re.findall(r"\d+", title)) - set(re.findall(r"\d+", shown)):
        return False
    return not any(re.search(rf"\b{w}", low_t) and w not in low_s for w in INVENTED)


def order_titles(channel_id: str, options: list[str]) -> list[str]:
    """Never a title used before; among the new ones the writer's order is kept for those clearly unlike every earlier
    title (closest match under 0.8, the gate holds at 0.85), then the rest by how different they are."""
    from .. import uniq
    used = uniq.used_titles(channel_id)
    fresh = [t for t in options if uniq._norm(t) not in used]
    if not fresh:
        return uniq.pick(channel_id, options, used=used)
    scores = uniq.repeat_scores(channel_id, fresh)
    clear = [t for t in fresh if scores[t] < 0.8]
    return clear + sorted((t for t in fresh if t not in clear), key=lambda t: scores[t]) + \
        [t for t in options if t not in fresh]


def write_meta(channel: dict, spec: dict, info: dict, out_dir: Path, extra_titles: list[str] | None = None) -> dict:
    fmt = spec["format"]
    from .. import uniq
    if extra_titles:                                          # 22 Nov: written for this video, fixed ones as backup
        titles = order_titles(channel["id"], list(extra_titles) + titles_for(spec))
    else:
        titles = uniq.pick(channel["id"], titles_for(spec))   # 17 Nov: never the same title twice on a channel
    melody = MELODY_NAMES.get(spec.get("melody"), "")
    made = MADE_WITH.get(fmt) or ("Simulated and rendered from scratch with our own physics engine. "
                                  "Every note is played by a collision"
                                  + (f" (melody: {melody}, public domain)." if melody else "."))
    from .multiply import PICTURES
    made += " Picture: Noto Emoji." if spec.get("shape") in PICTURES else ""
    tags = " ".join(["#scamalert", "#phishing"] if fmt == "spot" else channel.get("hashtags", []))
    desc = (f"{titles[0]}\n"                     # searchable first line (title words), then how it was made
            + made
            + "\n\n" + "\n".join(cta_for(fmt))
            + (f"\n\n{channel['catchphrase']}" if channel.get("catchphrase") else "")
            + "\n\n" + tags)
    meta = {"channel": channel["id"], "format": "short", "snack_format": fmt, "title": titles[0],
            "title_options": titles, "hook_text": screen_hook(spec) or titles[0], "description": desc,
            "instagram_caption": f"{titles[0]}\n\n" + "\n".join(cta_for(fmt)) + "\n\n" + tags,
            "duration_s": round(ffmpeg.duration(out_dir / "video.mp4"), 2), "made_for_kids": False,
            "ai_label": bool(info.get("ai_voice")), "ai_used": bool(info.get("ai_voice")),   # explicit for the gate
            "yt_synthetic": False, "spec": spec, "disclosure": bool(spec.get("campaign")), "beats": info.get("beats") or [],
            "fact_check": (spec.get("fact") or {}).get("_fact_check")}
    (out_dir / "upload.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return meta


def save_cover(video: Path, at_s: float, dest: Path) -> None:
    cap = cv2.VideoCapture(str(video))
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, at_s) * 1000)
    ok, frame = cap.read()
    cap.release()
    if ok:
        cv2.imwrite(str(dest), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])


def make(brain, channel: dict, topic: str | None = None, fmt: str | None = None, memory=None, log=print,
         seed: int | None = None, planned: dict | None = None, on_plan=None,
         campaign: str | None = None) -> tuple[Path, dict]:
    """27 Nov (P3 checkpoints): planned = the kept spec of a stopped try (same format and look; a quiz or fact the AI
    already wrote is reused, not asked again); on_plan(spec) is called before the render and again if the render
    stops after the AI wrote its words, so the next try resumes from them."""
    history = load_history()
    if planned and planned.get("format") and planned.get("campaign") == campaign:
        spec = json.loads(json.dumps(planned))           # a copy: the kept spec stays as it was
        fmt, used = spec["format"], bool(spec.get("topic"))
        topic = spec.get("topic") or topic
        log(f"   Resuming the last try's Brain Snack '{fmt}' (kept words are not asked again)")
    else:
        seed = seed if seed is not None else int(time.time()) % 1_000_000
        fmt = choose_format(history, "spot" if campaign else fmt, made=made_formats(channel["id"]), topic=topic)
        spec = new_spec(fmt, history, seed)
        if campaign:
            spec["campaign"] = campaign
        used = bool(topic) and fmt in TOPIC_FORMATS      # physics formats don't use (or use up) the planned topic
        if used and fmt == "ladder":                     # 22 Nov: the quiz is about the idea's own category
            from .ladder import category_for
            cat = category_for(topic)
            if cat:
                spec["category"] = cat
            else:
                used = False                             # no quiz category carries it: the idea waits for a fact video
        if used:
            spec["topic"] = topic
        if on_plan:
            on_plan(spec)
    name = "_".join(filter(None, [time.strftime("%Y%m%d_%H%M%S"), str(spec.get("shape") or "").replace(" ", "-"), fmt]))
    out_dir = ROOT / "output" / channel["id"] / name
    out_dir.mkdir(parents=True, exist_ok=True)
    log(f"Brain Snack v3: format '{fmt}', spec {spec}")
    try:
        info = render_spec(spec, out_dir, brain=brain, channel=channel, log=log)
    except Exception:
        if on_plan and (spec.get("quiz") or spec.get("fact")):
            on_plan(spec)                                # the AI's words are kept for the next try
        raise
    shown = describe(spec, info)
    (out_dir / "script.json").write_text(json.dumps({"title": fmt, "topic": topic if used else None,
                                                     "shown": shown, "spec": spec},
                                                    indent=2, ensure_ascii=False), encoding="utf-8")
    meta = write_meta(channel, spec, info, out_dir, extra_titles=ai_titles(brain, spec, shown, channel["id"], log))
    meta["used_topic"] = used
    save_cover(out_dir / "video.mp4", info.get("cover_at", max(0.0, info["total"] - 1.2)), out_dir / "cover.jpg")
    if not campaign:
        try:
            from ..reels import snack_reel
            snack_reel(out_dir, meta, channel)          # Instagram version (never byte-identical)
        except Exception as e:  # noqa: BLE001
            log(f"Reel variant failed: {e}")
    history.append({**{k: spec.get(k) for k in ("format", "rule", "shape", "melody", "instrument", "palette",
                                                 "pair", "category")}, "at": time.time(), "dir": out_dir.name})
    save_history(history)
    return out_dir, meta
