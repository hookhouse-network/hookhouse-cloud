"""Platform numbers -> content changes (owner 19 Nov: "videos are not getting viral, reach is down, more than 50% of
users just swipe our content, no real watch time, not in search or promotions because of poor SEO and thumbnails, the
content looks outdated: not trending, funny, emotional, nostalgic, interesting").

Every channel's own numbers (data/analytics.db: views over time, likes, engaged views = "viewed" vs "swiped away",
average % viewed) turn into plain rules that go into the next topic choice (weekly.pick_topics) and script
(story.write_script), and onto the dashboard ("What the numbers taught us"). The owner's Studio reading (more than half
swipe away) is the baseline until a channel's own measured stayed-to-watch share is healthy.

Benchmarks (research_notes/content_tuning_2026-11-19.md): Shorts "viewed" (stayed) share 70%+ is healthy, below 60%
the feed stops testing the Short; average viewed 80-100%+ (loops) for Shorts under 40 s; like rate 3-5% (below 1.5% =
nothing made people feel something); a Short whose views stop growing after the first day was tested and swiped.
"""
from __future__ import annotations

import sqlite3
import statistics
from pathlib import Path

from .config import ROOT

DB = ROOT / "data" / "analytics.db"
STAYED_OK = 65.0           # % of viewers who did not swipe away (YouTube Studio "Viewed")
AVG_PCT_OK = 75.0          # average % of a Short watched
LIKE_RATE_OK = 2.0         # likes per 100 views
PLATEAU_GROWTH = 0.05      # under 5% more views from day 1 to day 2 = the feed stopped pushing it

FIRST_SECOND = (
    "FIRST SECOND (owner's Studio: more than half of viewers swipe away, they decide in 1-2 seconds): beat 1 is the most "
    "striking moment or claim of the whole video, 8 words or fewer, spoken from the very first frame (no scene-setting, "
    "no date first, no name first, no 'In 1963'); the picture already moves and shows the subject; the hook text is "
    "on screen from frame one: voice, on-screen text and a moving picture START TOGETHER (viral faceless Shorts open "
    "with all three at once, never just one). Open a question the viewer needs answered and answer it only at the "
    "very end.")
FEELING = (
    "FEELING: every video must make the viewer FEEL one thing strongly (funny, emotional, nostalgic, shocking, "
    "satisfying, relatable or awe). Pick it before writing and serve it in every beat; a neutral documentary tone "
    "is what gets swiped. Tie the story to the viewer's life today (phones, money, school, work, games, films, cricket, "
    "memes) so it never feels like a history lesson.")
DATED = (
    "NEVER DATED: no 'Did you know', no encyclopedia tone, no slow narrator intro, no stock 'mystery' cliches. Write the "
    "way a funny, sharp friend tells it today.")


# Hook types (creator practice 2026: keep one hook type over 4-6 Shorts, judge it by the swipe share, keep the winner)
HOOK_TYPES = {
    "outcome_first": "show/say the result or the most shocking moment first, then rewind to how it happened",
    "curiosity_gap": "state a strange fact that makes no sense yet; the explanation only comes at the end",
    "contrarian": "say the opposite of what everyone believes about this, then prove it",
    "stakes_number": "open on an exact number with stakes (money, time, lives, runs, distance)",
    "direct_question": "ask the viewer one short question they can't answer yet, then answer it at the end",
    "countdown": "promise a clear sequence (3 things / the last one is the wildest) and deliver it fast",
}
HOOKS_FILE = ROOT / "data" / "state" / "hook_types.json"   # item id -> {channel, hook} (in the cloud memory bundle)
MIN_TESTS = 4               # videos per hook type before it is judged
EXPLORE = 0.3               # share of videos that keep testing other hook types once a winner exists


def record_hook(item_id: str, cid: str, hook: str | None) -> None:
    import json
    if hook not in HOOK_TYPES:
        return
    try:
        d = json.loads(HOOKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d[item_id] = {"channel": cid, "hook": hook}
    HOOKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    HOOKS_FILE.write_text(json.dumps(d, indent=0), encoding="utf-8")


def hook_scores(cid: str, db: Path | None = None) -> dict[str, list[float]]:
    """hook type -> scores of this channel's videos (stayed % when measured, else views relative to the median)."""
    import json
    try:
        hooks = {k: v["hook"] for k, v in json.loads(HOOKS_FILE.read_text(encoding="utf-8")).items()
                 if v.get("channel") == cid}
    except (OSError, ValueError):
        hooks = {}
    return label_scores(cid, hooks, db)


def label_scores(cid: str, labels: dict[str, str], db: Path | None = None) -> dict[str, list[float]]:
    """label -> scores of this channel's YouTube videos carrying it (stayed % when measured, else views relative to
    the median). Shared by the hook loop and the Brain Snack format bandit."""
    latest: dict[str, dict] = {}
    for r in _rows(cid, db):
        if r["item_id"] in labels and r["platform"] == "youtube":
            latest[r["item_id"]] = r
    if not latest:
        return {}
    views = sorted(float(r["views"] or 0) for r in latest.values())
    med = views[len(views) // 2] or 1.0
    out: dict[str, list[float]] = {}
    for iid, r in latest.items():
        score = float(r["stayed_pct"]) if r.get("stayed_pct") is not None else 50.0 * float(r["views"] or 0) / med
        out.setdefault(labels[iid], []).append(score)
    return out


def made_as(cid: str) -> dict[str, str]:
    """item id -> Brain Snack format: the last word of the finished video's folder, which the plan keeps. 28 Dec: a file
    written on the PC was replaced by the cloud's copy on every loop and held one label, so the rotation was pure chance."""
    from . import autopilot
    return {it["id"]: str(it["out_dir"]).rsplit("_", 1)[-1] for _, it in autopilot.items(60, 0)
            if it.get("channel") == cid and it.get("out_dir")}


def watched(r: dict) -> float | None:
    """Viewers who did not swipe away. YouTube says so 2-3 days late (None until then); Instagram only counts plays."""
    seen = r.get("engaged_views") if r["platform"] == "youtube" else r.get("views")
    return None if seen is None else float(seen)


FORMAT_MIN_H = 48            # a Brain Snack video's views count for its format once it is 2 days old
FORMAT_PLATFORMS = ("youtube", "instagram")


def format_scores(cid: str = "brain_snack", db: Path | None = None) -> dict[str, list[float]]:
    """Brain Snack format -> one score per video: the viewers who stayed relative to the platform's median (YouTube and
    Instagram, videos at least FORMAT_MIN_H old), averaged over the platforms it was measured on.
    5 Dec: the bandit used YouTube 'stayed %' alone, which rated the quiz ladder (42 %) like the physics loops
    (45-54 %) while ladder videos got about a sixth of their views on both platforms (median 169 / 244 vs ~1,000 /
    1,500-2,400). 28 Dec: plain views hide who swiped at once: colorsort 863 views, 196 of them watched; multiply 1,075
    and 490."""
    labels = made_as(cid)
    latest: dict[tuple[str, str], dict] = {}
    for r in _rows(cid, db):
        if r["item_id"] not in labels or r["platform"] not in FORMAT_PLATFORMS \
                or float(r["hours_after"] or 0) < FORMAT_MIN_H or watched(r) is None:
            continue
        key = (r["item_id"], r["platform"])
        if key not in latest or float(r["hours_after"] or 0) >= float(latest[key]["hours_after"] or 0):
            latest[key] = r
    views: dict[str, list[float]] = {}
    for (_iid, plat), r in latest.items():
        views.setdefault(plat, []).append(watched(r))
    med = {p: (statistics.median(v) or 1.0) for p, v in views.items()}
    rel: dict[str, list[float]] = {}
    for (iid, plat), r in latest.items():
        rel.setdefault(iid, []).append(watched(r) / med[plat])
    out: dict[str, list[float]] = {}
    for iid, xs in rel.items():
        out.setdefault(labels[iid], []).append(round(100.0 * sum(xs) / len(xs), 1))
    return out


def next_hook(cid: str, db: Path | None = None, rng=None) -> tuple[str, str]:
    """(hook type, why) for this channel's next script: untested types first, then mostly the measured winner."""
    # P8 (27 Nov): Thompson sampling (engine/bandit.py) instead of 'MIN_TESTS each, then explore 30 %'
    from .bandit import pick
    return pick(list(HOOK_TYPES), hook_scores(cid, db), rng=rng)


def _rows(cid: str, db: Path | None = None) -> list[dict]:
    db = db or DB
    if not db.exists():
        return []
    try:
        with sqlite3.connect(db) as c:
            c.row_factory = sqlite3.Row
            rows = c.execute("SELECT item_id, platform, format, hours_after, views, likes, comments, engaged_views, "
                             "stayed_pct, avg_pct_viewed FROM video_metrics WHERE channel = ? ORDER BY item_id, "
                             "platform, hours_after", (cid,)).fetchall()
    except sqlite3.Error:
        return []
    return [dict(r) for r in rows]


def signals(cid: str, db: Path | None = None) -> dict:
    """The channel's measured health: videos, median views, like rate, stayed %, average % viewed, plateaued videos."""
    per: dict[tuple, list[dict]] = {}
    for r in _rows(cid, db):
        per.setdefault((r["item_id"], r["platform"]), []).append(r)
    latest = [snaps[-1] for snaps in per.values()]
    views = [float(r["views"] or 0) for r in latest]
    likes = sum(float(r["likes"] or 0) for r in latest)
    stayed = [float(r["stayed_pct"]) for r in latest if r.get("stayed_pct") is not None]
    if not stayed:
        stayed = [100.0 * float(r["engaged_views"]) / float(r["views"]) for r in latest
                  if r.get("engaged_views") is not None and r.get("views")]
    avg_pct = [float(r["avg_pct_viewed"]) for r in latest if r.get("avg_pct_viewed")]
    plateaued = 0
    for snaps in per.values():
        d1 = next((s for s in snaps if 20 <= (s["hours_after"] or 0) <= 30), None)
        d2 = next((s for s in snaps if (s["hours_after"] or 0) >= 44), None)
        if d1 and d2 and (d1["views"] or 0) >= 100 and \
                (float(d2["views"] or 0) - float(d1["views"] or 0)) <= PLATEAU_GROWTH * float(d1["views"] or 1):
            plateaued += 1
    total = sum(views)
    # 5 Dec: likes per ENGAGED view where YouTube gives it (it counts a view at every start or replay since 2025;
    # the 3-5 per 100 'healthy' range was measured on the old count, which engaged views keep)
    seen = sum(float(r["engaged_views"]) if r.get("engaged_views") else float(r["views"] or 0) for r in latest)
    return {"videos": len(latest), "views": total, "median_views": statistics.median(views) if views else 0,
            "like_rate": (100.0 * likes / seen) if seen else None,
            "stayed": statistics.median(stayed) if stayed else None,
            "avg_pct": statistics.median(avg_pct) if avg_pct else None,
            "plateaued": plateaued, "zero": sum(1 for v in views if v <= 2)}


def _findings(s: dict) -> list[tuple[str, str]]:
    """(what the numbers say, what changes) pairs."""
    out = []
    if s["stayed"] is None or s["stayed"] < STAYED_OK:
        said = (f"{100 - s['stayed']:.0f}% of viewers swipe away" if s["stayed"] is not None
                else "more than half of viewers swipe away (owner's Studio reading)")
        out.append((said, FIRST_SECOND))
    if s["plateaued"]:
        out.append((f"{s['plateaued']} video(s) stopped growing after the first day: YouTube tested them and viewers "
                    "left", "The topic itself must stop the scroll: something people are talking about this week, "
                    "or a feeling (funny, nostalgic, shocking) they get from the title alone."))
    if s["avg_pct"] is not None and s["avg_pct"] < AVG_PCT_OK:
        out.append((f"viewers watch only {s['avg_pct']:.0f}% on average",
                    "Cut every beat that doesn't raise the stakes; keep the reveal for the last 2 seconds; end so it "
                    "loops into the first line; aim at the short end of the length range."))
    if s["like_rate"] is not None and s["views"] >= 200 and s["like_rate"] < LIKE_RATE_OK:
        out.append((f"only {s['like_rate']:.1f} likes per 100 views (healthy: 3-5)",
                    "The payoff must hit emotionally: a twist people want to argue about, a laugh, or a lump in the "
                    "throat. Leave viewers something to answer in the comments (a choice the person made, a number "
                    "nobody expected) without telling them to comment."))
    if s["videos"] and s["zero"] == s["videos"]:
        out.append(("videos got no views at all: YouTube isn't showing them",
                    "Check the channel status; meanwhile trend-first topics with a searchable title (the words people "
                    "type this week) so search and suggested can find them."))
    return out


POLICY = (
    "YOUTUBE POLICY (inauthentic content, July 2026): no generic or template-like video, nothing unsatisfying, and the "
    "narrator never acts as an expert giving advice (health, money, legal, politics): tell the true story and its "
    "facts, let the viewer decide.")


def writer_rules(cid: str, db: Path | None = None, hook: str | None = None) -> str:
    """Extra rules for this channel's next script: feeling, not-dated, policy, the hook type to use, and what its
    numbers say."""
    s = signals(cid, db)
    lines = [FEELING, DATED, POLICY]
    if hook in HOOK_TYPES:
        lines.append(f"HOOK TYPE for this video: {hook} = {HOOK_TYPES[hook]}. Set \"hook_type\": \"{hook}\".")
    lines += [f"OUR NUMBERS: {said}. SO: {do}" for said, do in _findings(s)]
    try:                                   # S6: this channel's running experiment + the rules its numbers proved
        from .scorecard import writer_rule
        extra = writer_rule(cid)
        if extra:
            lines.append(extra)
    except Exception as e:  # noqa: BLE001 - the script is still written with the other rules (said, never silent)
        print(f"content_tuning: scorecard rules unavailable for {cid} ({type(e).__name__}: {e})")
    return "\n".join(lines)


def topic_hints(cid: str, db: Path | None = None) -> list[str]:
    s = signals(cid, db)
    hints = ["Our numbers: " + said for said, _ in _findings(s)]
    if s["videos"]:
        hints.append(f"So far {s['videos']} videos, median {s['median_views']:.0f} views: pick topics with a much "
                     "stronger pull than before (current, emotional, funny or nostalgic).")
    return hints


def channel_notes(cid: str, db: Path | None = None) -> list[str]:
    """For the dashboard: what the numbers said and what was changed in the next videos."""
    s = signals(cid, db)
    notes = [f"{said[0].upper()}{said[1:]} → {do.split(':', 1)[-1].strip()[:220]}" for said, do in _findings(s)]
    sc = {h: statistics.median(v) for h, v in hook_scores(cid, db).items() if v}
    if sc:
        best = max(sc, key=sc.get)
        notes.append(f"Hook types tested: {', '.join(f'{h} {len(hook_scores(cid, db)[h])}x' for h in sc)}; "
                     f"strongest so far: {best}.")
    notes.append("Every topic now has to be current (trends of the day, YouTube's trending chart) and deliver one "
                 "feeling: funny, emotional, nostalgic, shocking, satisfying, relatable or awe.")
    return notes
