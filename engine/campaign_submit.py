"""Automatic campaign submission within 30 minutes of posting (master plan Phase 7; owner 21 Nov: "the post link must
be submitted within 30 minutes of posting ... this is your part of job not mine, automation must handle this also").

Content Rewards (Whop) form, read 21 Nov on the joined Dasgasd3m campaign page: "Submit clip" opens a dialog with a
"Clip link" URL field and the checkbox "I've read the requirements and accept that non-compliant clips may be
auto-rejected", then "Submit clip". Conditions shown there: posted from one of OUR LINKED accounts, not already
submitted to a campaign, posted within the last 30 minutes. Every clip already passed the strict clip + campaign gates
before it was posted (that is what the checkbox affirms).

- submit(campaign_url, post_url): drives the logged-in HookHouse Chrome (port 9333; the cloud tick has the same
  session), returns {"ok", "message", "proof"}; a screenshot of the result is the proof.
- after_post(it, links): called by the publish queue right after a campaign clip is posted; submits the first link the
  brief allows, records the submission (campaign_safety.submissions) and tells the owner the outcome in plain words.
- A submitted post is frozen: nothing may edit, re-title, re-upload or delete it (see is_frozen)."""
from __future__ import annotations

import asyncio
import base64
import json
import re
import time
from pathlib import Path

from .config import ROOT

PROOFS = ROOT / "data" / "campaign_proofs"
SUBMIT_HOSTS = ("contentrewards.com",)
WINDOW_S = 30 * 60
OK_WORDS = ("submitted", "under review", "pending review", "received")
FAIL_WORDS = ("can't be used", "not from a linked account", "already submitted", "older than", "invalid", "error")
REFUSALS = FAIL_WORDS[:3]
FORM = """var form = () => { const i = [...document.querySelectorAll('input[type=url]')].find(e => e.offsetParent !== null);
  return i && i.closest('[role=dialog]'); }; """


def supported(campaign_url: str) -> bool:
    return any(h in (campaign_url or "") for h in SUBMIT_HOSTS)


def pick_link(links: dict[str, str], platforms: list[str] | None) -> str | None:
    """The first posted link on a platform the brief allows (YouTube first: Content Rewards tracks it best)."""
    from .platforms import CAMPAIGN_NAMES
    allowed = [p.lower() for p in (platforms or [])] or ["youtube"]
    for p in ("youtube", "tiktok", "instagram", "x", "facebook"):
        if (p in allowed or CAMPAIGN_NAMES.get(p) in allowed) and links.get(p):
            return links[p]
    return None


async def _submit(campaign_url: str, post_url: str, item_id: str) -> dict:
    from . import kick
    async with kick._Tab(campaign_url) as tab:
        await asyncio.sleep(12)
        if not await tab.js("document.body.innerText.includes('Submit clip')"):
            return {"ok": False, "message": "the campaign page shows no 'Submit clip' (not joined or signed out)"}
        await tab.click_text("Submit clip")
        filled = False
        for _ in range(8):
            await asyncio.sleep(2)
            filled = await tab.js("""(() => {
              const i = [...document.querySelectorAll('input[type=url]')].find(e => e.offsetParent !== null);
              if (!i) return false;
              i.focus();
              const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
              set.call(i, %s); i.dispatchEvent(new Event('input', {bubbles: true}));
              i.dispatchEvent(new Event('change', {bubbles: true}));
              return true; })()""" % json.dumps(post_url))
            if filled:
                break
        if not filled:
            return {"ok": False, "message": "the submit form has no clip link field", "proof": await _proof(tab, item_id)}
        await asyncio.sleep(4)
        await tab.js("""(() => { const c = [...document.querySelectorAll('input[type=checkbox]')]
          .find(e => e.offsetParent !== null && /requirements/i.test((e.labels && e.labels[0] && e.labels[0].innerText) || ''));
          if (c && !c.checked) c.click(); return !!c; })()""")
        await asyncio.sleep(1)
        state = form_says(await tab.js(FORM + "(form() || {innerText: ''}).innerText"))
        msg = next((w for w in REFUSALS if w in state), "")
        if msg:
            return {"ok": False, "message": f"Content Rewards refused before submitting: {msg}", "form": state[:400],
                    "proof": await _proof(tab, item_id)}
        btn = await tab.js(FORM + """(() => { const d = form(); if (!d) return null;
          const b = [...d.querySelectorAll('button')].filter(e => (e.innerText || '').trim() === 'Submit clip').pop();
          if (!b || b.disabled) return null; b.scrollIntoView({block: 'center'}); const r = b.getBoundingClientRect();
          return [r.x + r.width / 2, r.y + r.height / 2]; })()""")
        if not btn:
            return {"ok": False, "message": "Submit stayed disabled (the link was not accepted)", "form": state[:400],
                    "proof": await _proof(tab, item_id)}
        for k in ("mouseMoved", "mousePressed", "mouseReleased"):
            await tab.cmd("Input.dispatchMouseEvent", {"type": k, "x": btn[0], "y": btn[1], "button": "left",
                                                       "clickCount": 1})
        res = {}
        for _ in range(10):
            await asyncio.sleep(3)
            still_open = await tab.js(FORM + "!!form()")
            res = outcome(still_open, await tab.js("[...document.querySelectorAll('[role=dialog]')].map(d => d.innerText).join('\\n')"),
                          await tab.js("document.body.innerText"))
            if res.pop("final"):
                break
        return {**res, "proof": await _proof(tab, item_id)}


def form_says(text: str | None) -> str:
    """The form's own words without its fixed checklist, which always says "Not already submitted to a campaign" and
    "2 older posts can't be submitted" (24 Dec: read as a refusal, so a good clip was never sent)."""
    return "\n".join(x for x in (text or "").lower().splitlines()
                     if not re.search(r"^\s*not already submitted|older posts? can't be submitted", x))


def outcome(still_open: bool, dialog: str | None, page: str | None) -> dict:
    """What the site shows after Submit. Only its own confirmation counts as submitted."""
    bad = next((w for w in FAIL_WORDS if w in form_says(dialog)), "")
    if bad:
        return {"ok": False, "final": True, "message": f"no confirmation after Submit ({bad})"}
    if still_open:
        return {"ok": False, "final": False, "message": "no confirmation after Submit (the form stayed open)"}
    if any(w in form_says(page) for w in OK_WORDS):
        return {"ok": True, "final": True, "message": "submitted"}
    return {"ok": False, "final": False, "message": "no confirmation after Submit (the form closed without one)"}


async def _proof(tab, item_id: str) -> str:
    try:
        shot = await tab.cmd("Page.captureScreenshot", {"format": "png"})
        PROOFS.mkdir(parents=True, exist_ok=True)
        path = PROOFS / f"{item_id or 'clip'}_{int(time.time())}.png"
        path.write_bytes(base64.b64decode(shot.get("data") or b""))
        return str(path)
    except Exception as e:  # noqa: BLE001 - the submission result matters more than its picture
        print(f"campaign submit: screenshot failed ({type(e).__name__})")
        return ""


def submit(campaign_url: str, post_url: str, item_id: str = "", runner=None) -> dict:
    if not supported(campaign_url):
        return {"ok": False, "message": "no submit adapter for this marketplace yet"}
    from .core.where import in_runner
    from .kick import _run_hard
    run = runner or (lambda: _submit(campaign_url, post_url, item_id))
    try:
        if runner is None and in_runner():
            from .cloud.browser_session import start_cloud_chrome
            from .cloud.store import Store
            if not start_cloud_chrome(Store()):
                return {"ok": False, "message": "the cloud browser did not start"}
        return _run_hard(run, 120)
    except Exception as e:  # noqa: BLE001 - reported to the owner by after_post
        return {"ok": False, "message": f"{type(e).__name__}: {str(e)[:160]}"}


def after_post(it: dict, links: dict[str, str], campaign: dict, posted_at: float | None = None, submitter=None,
               notify=None, log=print) -> dict:
    """Right after a campaign clip is posted: submit it, record it, tell the owner."""
    posted_at = posted_at or time.time()
    url = pick_link(links, campaign.get("platforms"))
    if not url:
        res = {"ok": False, "message": "posted on no platform this campaign allows"}
    elif time.time() - posted_at > WINDOW_S:
        res = {"ok": False, "message": "more than 30 minutes since posting: the campaign no longer accepts it"}
    else:
        res = (submitter or submit)(campaign.get("url") or "", url, it.get("id", ""))
    res["post_url"] = url
    try:
        from . import campaign_safety as cs, db
        conn = cs.connect(db.connect())
        conn.execute("INSERT INTO submissions(campaign_id, account, post_url, posted_at, submitted_at, status, notes) "
                     "VALUES (?,?,?,?,?,?,?)", (campaign.get("id"), it.get("channel"), url, posted_at,
                                               time.time() if res.get("ok") else None,
                                               "submitted" if res.get("ok") else "not_submitted",
                                               json.dumps({"auto": True, **{k: res.get(k) for k in ("message", "proof")}})))
        conn.commit()
    except Exception as e:  # noqa: BLE001 - the owner message below still goes out
        log(f"campaign submit: not recorded ({type(e).__name__}: {e})")
    text = (f"💰 Submitted to {campaign.get('name') or 'the campaign'} automatically: {url}" if res.get("ok") else
            f"⚠️ Campaign clip NOT submitted ({res.get('message')}). Link: {url or '-'}")
    try:
        (notify or _notify)(text)
    except Exception as e:  # noqa: BLE001
        log(f"campaign submit notify: {e}")
    log(text)
    return res


def due_times(now: float | None = None) -> str:
    """When approved campaign clips go out in the next two days ("epoch,epoch"): the Worker starts a run at each, so the
    clip is submitted inside the 30 minutes (24 Dec: a 19:00 clip waited for the 22:30 run)."""
    from . import autopilot
    from .publish import item_meta
    now = now or time.time()
    due = {int(autopilot._when(it).timestamp()) for _, it in autopilot.items(3, 1)
           if it.get("status") == "approved" and item_meta(it).get("campaign")}
    return ",".join(str(t) for t in sorted(due) if now - 1500 < t < now + 2 * 86400)


def _notify(text: str) -> None:
    from .telegram_bot import send
    send(text)


def is_frozen(it: dict) -> bool:
    """A campaign post that was submitted must never be edited, re-titled, re-uploaded or deleted (Content Rewards
    rejects edited or deleted posts)."""
    return bool(it.get("campaign_submitted_at"))
