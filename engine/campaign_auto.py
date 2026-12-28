"""Campaigns pick and join themselves (owner 17 Dec: "need automated system to pick the campaign and clipped by
yourself and autopost do not depend on me for anything").

Before, the daily search (engine/discover.py) found ~6 fitting campaigns a day and only listed them; a campaign was
joined only after the owner's Confirm tap, and the join required footage confirmed BEFORE joining. On Content Rewards
the brand's files sit under "Reference materials", which only show after joining, so 113 of 113 fitting campaigns
read "no footage" and nothing was joined or clipped (1 clip since 19 Nov). Of those, 56 want clips from the
creator's YouTube channel (never downloaded: YouTube's terms) and 31 give brand footage.

Each day this step picks the best brand-footage campaigns and queues their joins (engine/campaign_join.py, run by the
cloud's logged-in browser in the same tick). The rest is the existing chain: after joining, the footage job reads the
reference materials (cr_footage.pc_job -> merge -> clip sources), the clip maker cuts clips, the strict clip and
campaign gates decide, the queue posts on the campaign account and submits the link within 30 minutes
(campaign_submit). Fail closed: no real footage files after joining = nothing is clipped.

Only campaigns that pass every rule the board check already applied (fit OK, payer allowed, open to India, open join,
not members-only / regulated / election), on the campaign account (Hot Take HQ: never our story channels), paying at
least auto_min_net_cpm_usd with auto_min_budget_pct budget left and days to run. At most auto_max_active at once and
auto_new_per_day new a day."""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone

BY = "system (owner 17 Dec: automatic campaign picks)"
ACCOUNTS = ("hot_take_hq",)                 # the campaign account; story channels never post campaign clips
JOIN_HOSTS = ("contentrewards.com",)        # marketplaces with an automated join + footage + submit adapter
MAX_TRIES = 3
FRESH_DAYS = 3                              # a join this new counts as active while its footage is fetched


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _ts(v) -> float:
    if v in (None, "", "None"):
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()
    except ValueError:
        return 0.0


def brand_footage(c: dict) -> bool:
    """The brand shares its own files (shown under Reference materials once joined), not 'clip the creator's channel'."""
    src = " ".join(str(x) for x in (c.get("allowed_sources") or [])).lower()
    return "brand footage" in src and "creator" not in src


# Brief rules only a person can meet (the owner must not be needed after an automatic join): a link in the bio,
# screen-recorded analytics, a Discord / DM / form step, a follower minimum, filming yourself.
MANUAL = re.compile(r"\bbio\b|screen.?record|analytics|discord|\bdm\b|direct message|google form|typeform|"
                    r"follower|subscriber|face ?cam|on camera|your face|voice ?over|record yourself|own footage", re.I)


# Joined with nobody reading the brief, so stricter than the board check: never-topics (config/never_topics.yaml,
# strict mode) plus alcohol / tobacco brands (the drugs category's spirit), music "official sound" campaigns (the
# sound's rights and Instagram-only rules go to review), politics-adjacent panels and crypto.
AVOID = re.compile(r"whiske?y|vodka|tequila|\bbeer\b|\bwine\b|liquor|\brum\b|bourbon|brewery|cannabis|\bvape|tobacco|"
                   r"cigar|official sound|\bsong\b|\bmusic\b|\bsound\b|\balbum\b|naacp|politic|crypto|\btoken\b|"
                   r"\bcoin\b|casino|betting|fanvue|onlyfans|fansly|\bai girls?\b|candyjar|\bnsfw\b", re.I)


def avoid(c: dict) -> str:
    text = " ".join(str(c.get(k) or "") for k in ("name", "brand", "niche", "content_type", "other_rules"))
    try:
        from .policy import topic_flags
        flags = topic_flags(text)
    except Exception:  # noqa: BLE001 - an unreadable list never lets a campaign through
        return "never-topic list unreadable"
    if flags:
        return f"never-topic ({', '.join(flags)})"
    m = AVOID.search(text)
    return m.group(0) if m else ""


def manual_steps(c: dict) -> str:
    text = " ".join(str(x) for x in (c.get("other_rules") or []))
    m = MANUAL.search(text)
    return m.group(0) if m else ""


def views_needed(c: dict) -> float:
    """From how many views on one clip this campaign pays at all."""
    cpm = _num(c.get("cpm_usd"))
    return max(_num(c.get("min_views_per_clip")), _num(c.get("min_payout_usd")) / cpm * 1000 if cpm else 0.0)


def owner_tick(c: dict) -> bool:
    return str(c.get("status")) == "picked" and not c.get("joined_by")


def eligible(c: dict, rules: dict, now: float) -> tuple[bool, str]:
    """(may the system join it, why not)."""
    if (str(c.get("status")) != "eligible" and not owner_tick(c)) or str(c.get("fit") or "OK") != "OK":
        return False, "not a fitting campaign"
    if not any(h in str(c.get("url") or "") for h in JOIN_HOSTS):
        return False, "no automated join on this marketplace"
    if str(c.get("account") or "") not in ACCOUNTS:
        return False, "not for the campaign account"
    if not brand_footage(c):
        return False, "no brand footage (creator's channel or own footage)"
    if manual_steps(c):
        return False, f"the brief needs a person ({manual_steps(c)})"
    if avoid(c):
        return False, f"not for an unread join ({avoid(c)})"
    if ((c.get("safety") or {}).get("verdict") or "ALLOW") != "ALLOW" or str(c.get("india_verdict") or "YES") != "YES":
        return False, "payer or country rule"
    if c.get("members_only") in (True, "True") or c.get("open_join") in (False, "False") \
            or c.get("regulated") in (True, "True") or c.get("election") in (True, "True"):
        return False, "closed, regulated or election campaign"
    if _num(c.get("net_cpm_usd") or c.get("cpm_usd")) < float(rules.get("auto_min_net_cpm_usd", 1.0)):
        return False, "pays too little"
    if views_needed(c) > float(rules.get("auto_max_views_needed", 500)):
        return False, f"pays only from {views_needed(c):,.0f} views a clip"
    if _num(c.get("budget_left_pct"), 100.0) < float(rules.get("auto_min_budget_pct", 40)):
        return False, "too little budget left"
    drain = _ts(c.get("drain_at"))
    if drain and drain < now + 3 * 86400:
        return False, "ends within 3 days"
    if int(c.get("auto_tries") or 1) >= MAX_TRIES and c.get("auto_requested_at"):
        return False, "already tried"
    if now - _ts(c.get("auto_requested_at")) < (1 if _failed(c) else 2) * 86400:
        return False, "tried lately"
    return True, ""


def _footage_left() -> dict[str, int]:
    """campaign id -> footage files in the clip list not cut yet."""
    import collections
    from .weekly import _read_sources, clip_state, clips_left
    used = set(clip_state().get("used") or [])
    return collections.Counter(s["campaign"] for s in _read_sources()
                               if s.get("campaign") and s["source"] not in used and clips_left(s["campaign"]))


def _failed(c: dict) -> bool:
    return _ts(c.get("join_failed_at")) > _ts(c.get("auto_requested_at"))


def active(conn, now: float, left: dict | None = None) -> list[dict]:
    """Campaigns being clipped: joined and running, with footage still to cut or joined in the last FRESH_DAYS (its
    footage is being fetched). 17 Dec: the 9 November joins had every file cut long ago (57 of 57 used)."""
    from . import db
    left = _footage_left() if left is None else left
    out = []
    for status in ("joined", "picked"):
        for c in db.list_campaigns(conn, status):
            if status == "picked" and not c.get("joined_by"):
                continue                     # an old owner pick nobody joined: not being clipped
            drain = _ts(c.get("drain_at")) or _ts(c.get("deadline"))
            if drain and drain < now:
                continue
            started = _ts(c.get("joined_at")) or _ts(c.get("auto_requested_at"))
            if left.get(c["id"]) or (started and now - started < FRESH_DAYS * 86400):
                out.append(c)
    for c in db.list_campaigns(conn, "eligible") + [c for c in db.list_campaigns(conn, "picked") if owner_tick(c)]:
        if c.get("auto_requested_at") and now - _ts(c["auto_requested_at"]) < 2 * 86400 and not _failed(c):
            out.append(c)
    return out


def run(log=print, conn=None, now: float | None = None, request=None) -> list[str]:
    """Queue today's joins. Returns the campaign ids queued."""
    from . import db
    from .config import settings
    rules = (settings().get("campaigns") or {})
    if not rules.get("auto_join"):
        return []
    now = now or time.time()
    conn = conn or db.connect()
    recent = [c for c in db.list_campaigns(conn) if now - _ts(c.get("auto_requested_at")) < 86400 and not _failed(c)]
    room = min(int(rules.get("auto_max_active", 3)) - len(active(conn, now)),
               int(rules.get("auto_new_per_day", 2)) - len(recent))
    if room <= 0:
        return []
    ticks = [c for c in db.list_campaigns(conn, "picked") if owner_tick(c)]
    picks = [c for c in db.list_campaigns(conn, "eligible") + ticks if eligible(c, rules, now)[0]]
    picks.sort(key=lambda c: (not c.get("auto_requested_at"), owner_tick(c), _num(c.get("net_cpm_usd") or c.get("cpm_usd")) * _num(c.get("score"), 5.0),
                              _num(c.get("budget_left_pct"))), reverse=True)
    if request is None:
        from .campaign_join import request
    done = []
    for c in picks[:room]:
        c["auto_tries"] = int(c.get("auto_tries") or bool(c.get("auto_requested_at"))) + 1
        c["auto_requested_at"] = now
        db.save_campaign(conn, c)
        request(c["id"], by=BY)
        done.append(c["id"])
        log(f"campaigns: joining {c.get('name', c['id'])[:60]} automatically "
            f"(${c.get('net_cpm_usd')}/1K net, {c.get('budget_left_pct')}% budget left, brand footage)")
    return done
