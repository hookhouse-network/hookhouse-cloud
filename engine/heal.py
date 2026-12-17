"""Self-healing (owner, 18 Nov 2026: "the system must heal and improve itself; if a fix needs code changes, put it
in high priority and tell me in Telegram, so I can tell Claude 'Heal and Improve the system'").

Every part of the system reports trouble here with `report(area, error)`. Each problem gets a stable signature
(numbers, ids and URLs removed), so the same failure on 14 channels or 6 runs is ONE entry with a counter.

What happens to a problem:
1. Known, self-fixing causes (a free daily limit, a network blip, a 5xx from a platform) are only counted: the
   makers already wait and retry.
2. Causes only the owner can fix (a login expired, a permission missing, a consent screen) become a to-do with the
   exact step, sent once.
3. Anything else that repeats (CODE_AFTER times, or on CODE_CHANNELS channels) is a code problem: it goes into
   the heal queue with high priority, and Telegram says "tell Claude: Heal and Improve the system".
   `python cli.py heal` prints the queue as a brief for Claude (it pulls a read-only copy of the cloud memory).
Improvements found by the daily review (weak hooks, a slot that never works, a format that loses viewers) are
queued too, with priority "improve", so the same Claude prompt picks them up.

Stored in data/state/heal_queue.json (inside the encrypted cloud memory bundle).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .config import ROOT

QUEUE = ROOT / "data" / "state" / "heal_queue.json"
CODE_AFTER = 3                 # the same unexplained failure this many times -> needs a code fix
CODE_CHANNELS = 2              # ... or on this many channels at once
REMIND_H = 24                  # an open code problem is re-announced at most once a day
KEEP_DAYS = 30                 # fixed entries are forgotten after this

# cause -> (kind, plain-language next step). kind: self = retries by itself, owner = owner must act.
KNOWN = [
    # 16 Dec: Meta took @brainsnackdose down; every post and stats call then said this and was filed as a code fault
    # or a "network blip" (first, so the blip rule's digit patterns can't match the account id)
    (r"Object with ID '\d+' does not exist, cannot be load", "owner",    # (the preflight cuts it after "load")
     "Meta can no longer reach this Instagram account: it was disabled or deactivated, or it is no longer linked to "
     "the channel's Facebook Page. Open the Instagram app signed in as this channel. If Meta disabled it, tap "
     "'Disagree with decision' and follow the steps; if it opens normally, link it to the Page again in Meta "
     "Business Suite and reconnect it from Telegram > Setup."),
    (r"phone verification|intermediate features", "owner",
     "YouTube allows custom thumbnails only on phone-verified channels. Signed in as this channel, open "
     "youtube.com/verify and enter a phone number and the SMS code. One phone number verifies 2 channels a year, so "
     "start with the channels that make long videos."),
    (r"upload limit|uploadLimitExceeded", "self",           # 5 Dec: filed as a code fault (103x, high)
     "YouTube's upload limit for this channel (about 10 uploads in 24 hours). The posting queue keeps the channel "
     "under it and waits when YouTube says no; the videos go up as the window frees."),
    (r"daily (free )?limit|quota|429|rate.?limit|too many requests|RESOURCE_EXHAUSTED|NoPictures|neurons",
     "self", "A free daily limit. The system waits for the reset and continues."),
    (r"timed? ?out|ConnectionError|ConnectTimeout|ReadTimeout|RemoteDisconnected|temporarily|50[234]|"
     r"Service Unavailable|Bad Gateway",
     "self", "A network or platform blip. Retried automatically."),
    # 11 Dec: Brain Snack's Threads posts failed 103 times as a "code" fault on Meta's account checkpoint
    (r"cannot access the app till you log in|follow the instructions given|checkpoint_required", "owner",
     "Meta paused this account's app access until someone signs in: open threads.com (or the Threads app) signed in "
     "as this channel and follow the steps it shows (usually a security check). Posting resumes by itself after; "
     "until then the system tries once a day."),
    (r"invalid_grant|token (has )?expired|expired token|Session has expired|OAuthException.*(190|463|467)|"
     r"unauthori[sz]ed|401", "owner",
     "The login for this account expired. Open Telegram > Setup and reconnect it (one tap on the consent screen)."),
    (r"MISSING_PERMISSIONS|insufficient.?(permission|scope)|requires? .*permission|\(#10\)|\(#200\)",
     "owner", "This account is missing a permission. Reconnect it from Telegram > Setup and allow every box."),
    (r"consent|terms of service|accept the terms|Join Campaign", "owner",
     "A terms / consent screen waits for your tap."),
]
# 25 Nov: a gate hold is a content decision, not a code bug. It was filed as "Unexplained failure: needs a look at the
# code" and filled the queue's HIGH list (32 of 34 items). The remake already gets the gate's fixes; a reason that keeps
# coming back on a channel is a template problem -> an improve item.
RULE_SKIP = re.compile(r"not allowed on \w+ \(channel, kids or campaign rules\)|made-for-kids videos never go to", re.I)
GATE = re.compile(r"🛑 blocked|BLOCKED by the content gate", re.I)
GATE_STEP = ("The gate held this video and the remake gets its fixes. If the same reason keeps coming back on this "
             "channel, change the channel's template (writer rules, pictures, pacing) so it passes first time.")
STALE_DAYS = 3                 # an open item not seen for this long has stopped happening: closed as stale

_SIG_SUBS = [(re.compile(r"https?://\S+"), "<url>"),
             (re.compile(r"\b(?=[A-Za-z_\-]*\d)(?=[\d_\-]*[A-Za-z])[A-Za-z0-9_\-]{8,}\b"), "<id>"),   # video/item ids
             (re.compile(r"\d+"), "#"), (re.compile(r"\s+"), " ")]


def signature(area: str, error: str) -> str:
    s = str(error)[:300]
    for rx, rep in _SIG_SUBS:
        s = rx.sub(rep, s)
    return f"{area}: {s.strip()[:160]}"


def classify(error: str) -> tuple[str, str]:
    if GATE.search(str(error)):
        return "content", GATE_STEP
    for rx, kind, step in KNOWN:
        if re.search(rx, str(error), re.I):
            return kind, step
    return "code", "Unexplained failure: needs a look at the code."


def _refile(it: dict) -> bool:
    """An entry filed as a code fault whose cause a later rule explains (a gate hold, a platform limit, a login) takes
    that rule's kind and step. 6 Dec: YouTube's channel upload limit, filed as HIGH 40 minutes before its rule was
    added, stayed HIGH (and was re-announced daily) because only a new failure would have corrected it."""
    if it.get("kind") != "code":
        return False
    kind, step = classify(str(it.get("error") or ""))
    if kind == "code":
        return False
    it.update(kind=kind, step=step)
    it["priority"] = "improve" if kind == "content" and it.get("n", 0) >= CODE_AFTER else "normal"
    return True


def _load() -> dict:
    try:
        return json.loads(QUEUE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": {}}


def _save(q: dict) -> None:
    from .core.atomic import write_json                  # 20 Nov: crash-safe
    write_json(QUEUE, q)


def report(area: str, error, channel: str = "", platform: str = "", now: float | None = None) -> dict:
    """Count one failure. Returns the queue entry (its 'kind' says who fixes it)."""
    from .cloud.runner import redact
    now = now or time.time()
    err = redact(str(error))
    if RULE_SKIP.search(err) and not re.search(r"quality|potential|policy|franchise|campaign:", err, re.I):
        return {"kind": "rule", "skipped": True}          # a routing rule worked (kids never go to Instagram)
    kind, step = classify(err)
    sig = signature(area, err)
    q = _load()
    it = q["items"].setdefault(sig, {"area": area, "kind": kind, "step": step, "first": now, "n": 0,
                                     "channels": [], "platforms": [], "status": "open", "priority": "normal"})
    it.update(last=now, error=err[:400])
    it["n"] += 1
    if it.get("status") == "fixed":                      # it came back: open again
        it["status"], it["priority"] = "open", "normal"
    for key, val in (("channels", channel), ("platforms", platform)):
        if val and val not in it[key]:
            it[key].append(val)
    if kind == "code" and (it["n"] >= CODE_AFTER or len(it["channels"]) >= CODE_CHANNELS):
        it["priority"] = "high"
    elif kind in ("self", "owner") and it.get("kind") == "code":   # a cause learned later: an entry filed as a code
        it.update(kind=kind, step=step, priority="normal")   # fault is corrected (5 Dec: YouTube's upload limit)
    elif kind == "content":
        it["kind"], it["step"] = "content", step         # entries filed as "code" before 25 Nov are corrected
        if it["n"] >= CODE_AFTER:
            it["priority"] = "improve"
    _save(q)
    return it


def improve(key: str, area: str, finding: str, suggestion: str, evidence: str = "", channel: str = "",
            platform: str = "", now: float | None = None) -> dict:
    """An improvement the daily review found (not a crash). Same queue, priority 'improve'."""
    now = now or time.time()
    q = _load()
    sig = f"improve:{key}"
    it = q["items"].setdefault(sig, {"area": area, "kind": "improve", "first": now, "n": 0, "channels": [],
                                     "platforms": [], "status": "open", "priority": "improve"})
    it.update(last=now, error=finding[:400], step=suggestion[:400], evidence=evidence[:600])
    it["n"] += 1
    if it.get("status") == "fixed":
        it["status"] = "open"
    for k, val in (("channels", channel), ("platforms", platform)):
        if val and val not in it[k]:
            it[k].append(val)
    _save(q)
    return it


def resolve(prefix: str, now: float | None = None) -> int:
    """Mark entries whose signature starts with `prefix` fixed (a step worked again, Claude shipped a fix)."""
    q, n = _load(), 0
    for sig, it in q["items"].items():
        if sig.startswith(prefix) and it.get("status") != "fixed":
            it["status"], it["fixed_at"] = "fixed", now or time.time()
            n += 1
    if n:
        _save(q)
    return n


RESOLVE_FILE = ROOT / "config" / "heal_resolve.yaml"


def resolve_listed(path=None, log=print) -> int:
    """29 Nov: items Claude fixed whose own step can't re-test them (e.g. a check that is now skipped) are listed in
    config/heal_resolve.yaml (code repo, reviewed in git); every cloud run closes them (idempotent)."""
    import yaml
    try:
        listed = (yaml.safe_load((path or RESOLVE_FILE).read_text(encoding="utf-8")) or {}).get("resolve") or []
    except (OSError, ValueError, yaml.YAMLError):
        return 0
    n = 0
    for row in listed:
        prefix = str((row or {}).get("signature") or "") if isinstance(row, dict) else str(row or "")
        if prefix:
            n += resolve(prefix)
    if n:
        log(f"heal: {n} item(s) closed from config/heal_resolve.yaml")
    return n


def sweep(now: float | None = None) -> int:
    """Close items that stopped happening (not seen for STALE_DAYS) and re-file entries filed as code faults whose
    cause a rule now explains (old gate holds -> content, platform limits -> self, logins -> owner)."""
    now, q, n = now or time.time(), _load(), 0
    for it in q["items"].values():
        if it.get("status") != "open":
            continue
        if _refile(it):
            n += 1
        if float(it.get("last") or 0) < now - STALE_DAYS * 86400:
            it["status"], it["fixed_at"], it["stale"] = "fixed", now, True
            n += 1
    if n:
        _save(q)
    return n


def open_items(priority: str | None = None) -> list[tuple[str, dict]]:
    sweep()
    q = _load()
    out = [(s, it) for s, it in q["items"].items() if it.get("status") == "open"
           and (priority is None or it.get("priority") == priority)]
    order = {"high": 0, "improve": 1, "normal": 2}
    return sorted(out, key=lambda x: (order.get(x[1].get("priority"), 3), -x[1].get("n", 0)))


def notify_due(send=None, now: float | None = None) -> list[str]:
    """Telegram: new / still-open high-priority code problems (once a day each), owner to-dos once.
    Improvements are listed in the daily review instead (no extra pings)."""
    if send is None:
        from .telegram_bot import notify as send
    now = now or time.time()
    sweep(now)                                           # 6 Dec: re-filed / stale entries are never announced
    q = _load()
    high, owner = [], []
    for sig, it in q["items"].items():
        if it.get("status") != "open":
            continue
        if it.get("priority") == "high" and now - float(it.get("told", 0)) >= REMIND_H * 3600:
            high.append(it)
            it["told"] = now
        elif it.get("kind") == "owner" and it["n"] >= 2 and not it.get("told"):
            owner.append(it)
            it["told"] = now
    for sig in [s for s, it in q["items"].items() if it.get("status") == "fixed"
                and now - float(it.get("fixed_at", now)) > KEEP_DAYS * 86400]:
        q["items"].pop(sig)
    _save(q)
    sent = []
    if high:
        lines = "\n".join(f"• {it['area']}: {it['error'][:140]} ({it['n']}x"
                          + (f", {len(it['channels'])} channels" if it["channels"] else "") + ")" for it in high[:6])
        send("🚨 HIGH PRIORITY: the system needs a code fix it can't make by itself.\n" + lines +
             "\n\nTell Claude on the PC:  Heal and Improve the system")
        sent.append("high")
    for it in owner[:4]:
        where = ", ".join(it["channels"] or it["platforms"]) or it["area"]
        send(f"🔧 Needs you ({where}): {it['step']}")
        sent.append("owner")
    return sent


def brief(items: list[tuple[str, dict]] | None = None) -> str:
    """The queue as a work brief for Claude ('Heal and Improve the system')."""
    items = open_items() if items is None else items
    if not items:
        return "Heal queue is empty: nothing open."
    out = ["# Heal and Improve: open items (highest first)", ""]
    for sig, it in items:
        when = time.strftime("%d %b %H:%M", time.localtime(it.get("last", 0)))
        out += [f"## [{it.get('priority')}] {it['area']}  ({it['n']}x, last {when})",
                f"- kind: {it.get('kind')}  channels: {', '.join(it.get('channels') or []) or '-'}  "
                f"platforms: {', '.join(it.get('platforms') or []) or '-'}",
                f"- error/finding: {it.get('error', '')}", f"- next step: {it.get('step', '')}"]
        if it.get("evidence"):
            out.append(f"- evidence: {it['evidence']}")
        out += [f"- signature: `{sig}`", ""]
    return "\n".join(out)


def from_publish_log(since: float, log_path: Path | None = None) -> int:
    """Feed today's failed uploads into the queue (the post report already told the owner about each one)."""
    from .publish import LOG
    p = log_path or LOG
    if not p.exists():
        return 0
    n, failed, worked = 0, {}, {}
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            a = json.loads(line)
        except ValueError:
            continue
        at, plat = float(a.get("at") or 0), a.get("platform")
        if at < since or (a.get("details") or {}).get("dry_run"):
            continue
        if a.get("done"):
            worked[plat] = max(worked.get(plat, 0.0), at)
            continue
        err = (a.get("result") or {}).get("error")
        if err:
            report(f"upload:{plat}", err, channel=a.get("channel", ""), platform=plat or "")
            failed[plat] = max(failed.get(plat, 0.0), at)
            n += 1
    for plat, at in worked.items():                     # 19 Nov: a later real post on that platform = the path works
        if at > failed.get(plat, 0.0):
            resolve(f"upload:{plat}: ")
    return n
