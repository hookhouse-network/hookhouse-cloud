"""Control Center insights (plan P10 'includes', 30 Nov): the per-platform top chart (S1), what changed in each channel
and why (S6, from the scorecard's daily decisions and the hand-made experiments), the viewers' comments in one place
(S9, the Chatwoot idea, read-only) and who does what (S4/A10 autonomy levels). Plain data for app.py's templates;
every reader degrades to an empty result, never an error page."""
from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from ..config import ROOT

DB = ROOT / "data" / "analytics.db"
PLATFORM_NAME = {"youtube": "YouTube", "instagram": "Instagram", "facebook": "Facebook", "threads": "Threads",
                 "dailymotion": "Dailymotion", "telegram": "Telegram", "youtube_podcasts": "YouTube Podcasts",
                 "pinterest": "Pinterest", "snapchat": "Snapchat", "x": "X", "spotify_music": "Spotify (music)",
                 "amazon_kdp": "Amazon KDP"}


def _plan_titles() -> dict[str, str]:
    """item id -> its title (video_metrics often has none): the posted title from the publish log's upload rows,
    else the week plan's topic, else the video folder's upload.json."""
    from ..weekly import WEEKS_DIR
    out: dict[str, str] = {}
    try:
        from ..publish import LOG
        with open(LOG, encoding="utf-8") as f:
            for line in f:
                if '"title"' not in line:
                    continue
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                t = (a.get("details") or {}).get("title")
                if t and a.get("item_id"):
                    out.setdefault(str(a["item_id"]), str(t))
    except OSError:
        pass
    titled = dict(out)
    for p in sorted(WEEKS_DIR.glob("*/plan.json")) if WEEKS_DIR.exists() else []:
        try:
            for it in json.loads(p.read_text(encoding="utf-8")).get("items") or []:
                if str(it.get("id")) in titled:
                    continue
                if it.get("topic"):
                    out[str(it.get("id"))] = str(it["topic"])
                elif it.get("out_dir"):        # Brain Snack plans no topic: its video's own title
                    try:
                        up = json.loads((Path(it["out_dir"]) / "upload.json").read_text(encoding="utf-8"))
                        if up.get("title"):
                            out[str(it.get("id"))] = str(up["title"])
                    except (OSError, ValueError):
                        continue
        except (OSError, ValueError):
            continue
    return out


def _names() -> dict[str, str]:
    try:
        from ..config import channels
        return {c["id"]: c.get("name") or c["id"] for c in channels()}
    except Exception as e:  # noqa: BLE001
        from ..core.quiet import noted
        noted("console:insights_names", e)
        return {}


def _link(platform: str, video_id: str) -> str:
    return f"https://youtu.be/{video_id}" if platform == "youtube" and video_id else ""


def top_videos(db: Path | None = None, days: int = 14, per: int = 5, now: float | None = None) -> list[dict]:
    """[{platform, rows: [{channel, title, views, link}]}]: each platform's most-viewed videos of the last `days`."""
    now = now or time.time()
    try:
        c = sqlite3.connect(str(db or DB))
        got = c.execute("SELECT platform, channel, item_id, video_id, topic, MAX(views) FROM video_metrics "
                        "WHERE posted_at >= ? GROUP BY platform, item_id", (now - days * 86400,)).fetchall()
        c.close()
    except sqlite3.Error as e:
        from ..core.quiet import noted
        noted("console:top_videos", e)
        return []
    names, per_platform = _names(), {}
    titles = _plan_titles() if any(not t for *_x, t, _v in got) else {}
    for platform, ch, item, vid, topic, views in got:
        per_platform.setdefault(platform, []).append(
            {"channel": names.get(ch, ch), "title": str(topic or titles.get(str(item)) or "")[:90],
             "views": int(views or 0), "link": _link(platform, str(vid or ""))})
    out = []
    for platform, rows in per_platform.items():
        rows = sorted(rows, key=lambda r: -r["views"])[:per]
        out.append({"platform": PLATFORM_NAME.get(platform, platform), "rows": rows,
                    "total": sum(r["views"] for r in rows)})
    return sorted(out, key=lambda x: -x["total"])


def channel_changes(state: dict | None = None, listed: Path | None = None, now: float | None = None) -> list[dict]:
    """[{channel, now, kept, last}]: each channel's change of the day (its running experiment or why none), the rules
    its own numbers proved, and the hand-made changes being measured (config/experiments.yaml)."""
    from .. import scorecard
    now = now or time.time()
    try:
        state = state if state is not None else scorecard._load()
    except Exception as e:  # noqa: BLE001
        from ..core.quiet import noted
        noted("console:changes_state", e)
        state = {}
    manual: dict[str, list[str]] = {}
    try:
        import yaml
        from .. import experiments
        for e in (yaml.safe_load(Path(listed or experiments.LISTED).read_text(encoding="utf-8")) or {}).get("manual") or []:
            since = datetime.strptime(str(e["since"]), "%Y-%m-%d %H:%M")
            due = datetime.fromtimestamp(since.timestamp() + experiments.EFFECT_DAYS * 86400)
            manual.setdefault(str(e["channel"]), []).append(
                f"{e.get('what') or e.get('id')} (since {since:%d %b}; measured {due:%d %b})")
    except Exception as e:  # noqa: BLE001 - the scorecard part still shows
        from ..core.quiet import noted
        noted("console:changes_manual", e)
    names, out = _names(), []
    for cid in sorted(set(state) | set(manual), key=lambda c: names.get(c, c)):
        st = state.get(cid) or {}
        act = st.get("active") or {}
        if act.get("signal"):
            day = int((now - float(act.get("start") or now)) // 86400) + 1
            text = (f"testing a fix for {act['signal']} (our weakest number), day {day} (a test runs "
                    f"{scorecard.RUN_DAYS}-{scorecard.MAX_DAYS} days)")
        else:
            days = st.get("days") or []
            text = f"no change: {days[-1]['why']}" if days else "no decision yet"
        hist = st.get("history") or []
        last = f"{hist[-1].get('signal')}: {hist[-1].get('verdict')}" if hist else ""
        out.append({"channel": names.get(cid, cid), "now": text, "kept": len(st.get("kept") or []), "last": last,
                    "manual": manual.get(cid, [])})
    return out


def recent_comments(db: Path | None = None, n: int = 40) -> list[dict]:
    """The newest viewer comments from every platform (what the evening review reads), newest first."""
    try:
        c = sqlite3.connect(str(db or DB))
        got = c.execute("SELECT platform, channel, author, text, published, kind, draft, status FROM comments "
                        "ORDER BY COALESCE(published, fetched_at) DESC LIMIT ?", (n,)).fetchall()
        c.close()
    except sqlite3.Error as e:
        from ..core.quiet import noted
        noted("console:comments", e)
        return []
    names = _names()
    return [{"platform": PLATFORM_NAME.get(p, p), "channel": names.get(ch, ch), "author": str(a or "")[:40],
             "text": str(t or "")[:400], "when": datetime.fromtimestamp(float(pub)).strftime("%d %b %H:%M") if pub else "",
             "kind": k or "", "draft": str(d or "")[:300], "status": s or ""} for p, ch, a, t, pub, k, d, s in got]


def who_does_what() -> list[dict]:
    """Autonomy levels in plain words (S4/A10): what the system does by itself, what waits for the owner."""
    rows = []
    try:
        from ..owner_settings import rows as switch_rows
        auto = next((r["now"] for r in switch_rows() if r["key"] == "auto_approve"), "on")
    except Exception as e:  # noqa: BLE001
        from ..core.quiet import noted
        noted("console:who_auto", e)
        auto = "on"
    rows.append({"task": "Approving finished videos", "who": "System" if auto == "on" else "You",
                 "how": "a video that passes every gate is approved; you can still tap ❌ Stop it" if auto == "on"
                 else "every video waits for your Approve tap (switch: /settings)"})
    try:
        from ..platforms import registry
        modes: dict[str, list[str]] = {}
        for p, spec in registry().items():
            modes.setdefault(str(spec.get("post") or "?"), []).append(PLATFORM_NAME.get(p, p.replace("_", " ")))
        if modes.get("auto"):
            rows.append({"task": "Posting", "who": "System", "how": ", ".join(modes["auto"])})
        if modes.get("winners"):
            rows.append({"task": "Posting our best videos", "who": "You",
                         "how": f"{', '.join(modes['winners'])}: the evening winners pack"})
        if modes.get("later"):
            rows.append({"task": "Parked platforms", "who": "Nobody yet",
                         "how": f"{', '.join(modes['later'])}: nothing new goes there until a one-time step"})
    except Exception as e:  # noqa: BLE001
        from ..core.quiet import noted
        noted("console:who_platforms", e)
    try:
        from ..config import settings
        auto_join = bool((settings().get("campaigns") or {}).get("auto_join"))
    except Exception as e:  # noqa: BLE001
        from ..core.quiet import noted
        noted("console:who_join", e)
        auto_join = False
    rows += [
        {"task": "Joining a campaign", "who": "System",
         "how": "it picks brand-footage campaigns, joins up to 2 a day and fetches their files; your ticks go first"}
        if auto_join else
        {"task": "Joining a campaign", "who": "You, then System",
         "how": "you tap ✅ Confirm in Telegram; the system checks the footage and joins"},
        {"task": "Submitting campaign clips", "who": "System", "how": "within 30 minutes of posting, then frozen"},
        {"task": "Fixing accounts and logins", "who": "Claude",
         "how": "in the HookHouse browser; you tap only consent, password or ID screens"},
        {"task": "A 'temporarily restricted' Meta screen", "who": "System, then You",
         "how": "one retry a day; if it repeats, it becomes your tap on the phone"},
        {"task": "Terms, payments, KYC", "who": "You", "how": "the system never taps these for you"},
    ]
    return rows
