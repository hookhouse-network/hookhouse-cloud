"""Footage for the campaigns the owner picked (owner 17 Nov 2026: "campaign selection does not work and you are not
creating any clips for that").

Why no clips were made: on Content Rewards a campaign's source files ("Reference materials") are only shown AFTER
joining, and ClippingAlpha lists none for most campaigns. Joining is the owner's own tap on the board; everything after
it runs by itself:

  PC helper (signed-in Chrome, port 9333) -> open each picked campaign page READ-ONLY -> once it shows the files
  (= joined), collect the footage links -> hand them to the cloud as an asset `camp-<id>.json`
  cloud tick -> `merge()`: campaign becomes "joined", links go to data/clip_sources.txt with the campaign id
  (clip slots start by themselves), owner gets one Telegram line.

Never clicks anything on the board, never types, never downloads from video-platform pages.
"""
from __future__ import annotations
from engine.core.quiet import noted

import asyncio
import json
import re
import time
import urllib.request

from .config import ROOT

CDP = "http://127.0.0.1:9333"
import os as _os
from engine.core.http import HTTP
# PC: data/pc (data/campaigns is overwritten by each pull). Cloud (18 Nov, logged-in jobs moved there): data/state,
# which the memory bundle keeps, so each campaign is still checked at most every CHECK_EVERY_S.
from .core.where import in_runner as _in_runner
SEEN = ROOT / "data" / ("state" if _in_runner() else "pc") / "footage_checked.json"
WATCH = ROOT / "data" / "pc" / "join_watch.json"         # campaigns opened on the PC for the owner to Join
CHECK_EVERY_S = 30 * 60
TOP_UP_EVERY_S = 24 * 3600
TOP_UP_READ = 6000 << 20
LOCKED = re.compile(r"visible once you join|join to unlock", re.I)
FOOTAGE = re.compile(r"(drive\.google\.com/(file/d/|open\?id=|uc\?|drive/(u/\d+/)?folders/)|dropbox\.com/|"
                     r"frame\.io/|//f\.io/|wetransfer\.com/|box\.com/s/|\.(mp4|mov|mkv|webm|m4v)(\?|$))", re.I)
NAV = re.compile(r"contentrewards\.com/(c/|$|[\w-]+/?$)|discord|twitter\.com|//(www\.)?x\.com/|instagram\.com|tiktok\.com|"
                 r"youtube\.com|youtu\.be|twitch\.tv|kick\.com|apple\.com|google\.com/(?!.*folders)(?!file)", re.I)

READ = r"""(() => {
  const t = document.body.innerText;
  const league = /\b(MLB|NBA|NFL|NHL|WWE|UFC|FIFA|UEFA|ICC|IPL|Premier League|La Liga|Olympics?)\b/i;
  const links = [...document.querySelectorAll('a[href]')].filter(a => !league.test(a.innerText || '')).map(a => a.href);
  const urls = (t.match(/https?:\/\/[^\s)"'<>]+/g) || []);
  const i = t.indexOf('Reference materials');
  const end = t.indexOf('Top clippers', i);
  return JSON.stringify({text: t.slice(0, 20000), links: links.concat(urls),
                         materials: i >= 0 ? t.slice(i, Math.min(i + 9000, end > i ? end : i + 9000)) : ''});
})()"""


# ---------------- reading a page (read-only CDP, own tab) ----------------
def _cdp_json(path: str, method: str = "GET"):
    req = urllib.request.Request(CDP + path, method=method)
    return json.loads(urllib.request.urlopen(req, timeout=15).read() or b"null")


async def _eval(ws_url: str, expr: str):
    import websockets
    async with websockets.connect(ws_url, max_size=2 ** 24) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                  "params": {"expression": expr, "returnByValue": True}}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 60))     # a hung tab never freezes the PC
            if msg.get("id") == 1:
                return (msg.get("result") or {}).get("result", {}).get("value")


def chrome_up() -> bool:
    try:
        _cdp_json("/json/version")
        return True
    except Exception as _swallowed:  # noqa: BLE001
        noted("cr_footage.py:70", _swallowed)
        return False


LOADED = re.compile(r"Reference materials|\bBudget\b", re.I)
ENDED = re.compile(r"out of budget|campaign (has )?ended|no longer accepting|\bPaused\b", re.I)
DOC = re.compile(r"https://docs\.google\.com/document/d/([\w-]+)")
EPISODE = re.compile(r"https?://(www\.)?(youtube\.com/(watch|live|shorts)|youtu\.be/)\S+", re.I)


def read_page(url: str, wait_s: float = 30) -> dict:
    """Open the URL in a new tab of the automation Chrome, wait until the campaign has really loaded (17 Nov: a
    half-loaded page was taken for 'joined'), read text + links, close the tab."""
    tab = _cdp_json("/json/new?" + url, method="PUT")
    try:
        page, t0 = {}, time.time()
        while time.time() - t0 < wait_s:
            time.sleep(3)
            page = json.loads(asyncio.run(_eval(tab["webSocketDebuggerUrl"], READ)) or "{}")
            if LOADED.search(page.get("text") or ""):
                time.sleep(2)                          # the rest of the page settles
                page = json.loads(asyncio.run(_eval(tab["webSocketDebuggerUrl"], READ)) or "{}")
                page["loaded"] = True
                break
        return page
    finally:
        try:
            _cdp_json(f"/json/close/{tab['id']}")
        except Exception as _swallowed:  # noqa: BLE001
            noted("cr_footage.py:98", _swallowed)
            pass


def doc_hrefs(html: str) -> list[str]:
    """Hyperlinks inside a Google Doc's HTML export (Google wraps them as google.com/url?q=<link>)."""
    from urllib.parse import parse_qs, unquote, urlparse
    out = []
    for href in re.findall(r'href="([^"]+)"', html):
        href = href.replace("&amp;", "&")
        if "google.com/url" in href:
            q = parse_qs(urlparse(href).query).get("q")
            href = unquote(q[0]) if q else href
        if href.startswith("http") and href not in out:
            out.append(href)
    return out


def doc_links(links: list[str]) -> tuple[list[str], str]:
    """Briefs are often a shared Google Doc holding the footage link: read its plain-text export (public docs only)
    plus the links behind its words. 17 Dec: Bill Pay's brief says "Approved assets folder: HERE", with the Dropbox
    folder only behind the word HERE, which the text export drops."""
    import requests
    found, text = [], ""
    for doc_id in list(dict.fromkeys(m.group(1) for u in links for m in [DOC.search(u)] if m))[:3]:
        try:
            r = HTTP.get(f"https://docs.google.com/document/d/{doc_id}/export?format=txt", timeout=30)
        except requests.RequestException:
            continue
        if r.ok and "text/plain" in r.headers.get("content-type", ""):
            text += r.text[:12000] + "\n"
            found += re.findall(r"https?://[^\s)\]>\"']+", r.text)
        try:
            h = HTTP.get(f"https://docs.google.com/document/d/{doc_id}/export?format=html", timeout=30)
            if h.ok and "text/html" in h.headers.get("content-type", ""):
                found += [u for u in doc_hrefs(h.text) if u not in found]
        except requests.RequestException:
            pass
    return found, text


def footage_links(page: dict) -> list[str]:
    out = []
    for u in page.get("links") or []:
        u = u.rstrip(".,;")
        if FOOTAGE.search(u) and not NAV.search(u) and u not in out:
            out.append(u)
    return out


def check(c: dict, reader=read_page, docs=doc_links) -> dict:
    """{'joined', 'ended', 'files', 'episodes', 'materials'} for one campaign page."""
    page = reader(c.get("url") or "")
    text = page.get("text") or ""
    if not text or "Sign in" in text[:400] and "HookHouse" not in text:
        return {"joined": False, "error": "not signed in to Content Rewards in the PC browser"}
    if not page.get("loaded"):
        return {"joined": False, "error": "page did not finish loading"}
    ended = bool(ENDED.search(text))
    joined = not LOCKED.search(text) and "Join Campaign" not in text
    out = {"joined": joined, "ended": ended, "files": [], "episodes": [],
           "materials": (page.get("materials") or "")[:1500]}
    if joined:
        extra, brief = docs(page.get("links") or [])
        allp = dict(page, links=(page.get("links") or []) + extra)
        from .campaign_rules import parse
        out["rules"] = parse((page.get("materials") or "") + "\n" + brief, allp["links"])
        out["files"] = footage_links(allp)
        out["episodes"] = list(dict.fromkeys(m.group(0).rstrip(".,;") for u in allp["links"] for m in [EPISODE.search(u)] if m))[:5]
        out["brief"] = "\n".join(x for x in (page.get("materials") or "", brief) if x.strip())[:12000]
    return out


# ---------------- PC side ----------------
def footage_low(campaign_id: str) -> bool:
    from . import weekly
    mine = [s["source"] for s in weekly._read_sources() if s["campaign"] == campaign_id]
    return bool(mine) and len(set(mine) - set(weekly.clip_state()["used"])) <= 1


def watched() -> list[dict]:
    try:
        return json.loads(WATCH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _seen() -> dict:
    try:
        return json.loads(SEEN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pc_job(store, log=print, reader=read_page) -> int:
    """For every picked (not yet joined) Content Rewards campaign: once the owner has joined, send its footage links.
    Pages of ended campaigns, and of those whose clips are never cut (weekly.clips_left), are not opened."""
    from . import db, weekly
    from .cloud import media
    if not chrome_up():
        return 0
    seen, n = _seen(), 0
    picked = {c["id"]: c for c in db.list_campaigns(db.connect(), "picked")}
    joined = {c["id"] for c in db.list_campaigns(db.connect(), "joined")}
    for c in db.list_campaigns(db.connect(), "joined_no_footage"):
        # 17 Dec: the join step looks only at the campaign page; a system join in the last 3 days gets the full read
        # (its Google Doc brief, Dropbox folders) before it is given up
        if c.get("joined_by") and time.time() - float(c.get("joined_at") or 0) < 3 * 86400:
            picked.setdefault(c["id"], c)
    for c in watched():
        if c["id"] not in joined:
            picked.setdefault(c["id"], c)
    more = {c["id"]: c for c in db.list_campaigns(db.connect(), "joined")
            if c.get("joined_by") and footage_low(c["id"])}
    for c in (more | picked).values():
        wait = TOP_UP_EVERY_S if c["id"] in more else CHECK_EVERY_S
        if "contentrewards.com" not in str(c.get("url")) or time.time() - seen.get(c["id"], 0) < wait:
            continue
        c = {**c, **(db.get_campaign(db.connect(), c["id"]) or {})}
        if c.get("status") == "ended" or not (c.get("own_work") or weekly.clips_left(c["id"])):
            continue
        seen[c["id"]] = time.time()
        try:
            r = check(c, reader)
        except Exception as e:  # noqa: BLE001 - one page must not stop the rest
            log(f"campaign {c['id']}: {type(e).__name__}: {e}")
            continue
        if r.get("joined"):
            r["files"] = _frameio_to_assets(store, c["id"], r.get("files") or [], log)
        if r.get("joined") or r.get("ended"):
            store.put(media.TAG, f"camp-{c['id']}.json", json.dumps({"id": c["id"], **r}).encode())
            log(f"campaign {c.get('name', '')[:40]}: {'ended' if r.get('ended') else 'joined'}, "
                f"{len(r['files'])} footage link(s), {len(r['episodes'])} episode page(s)")
            n += 1
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(seen), encoding="utf-8")
    return n


FRAMEIO = re.compile(r"(//f\.io/|frame\.io/)", re.I)


def asset_name(campaign_id: str, file_name: str) -> str:
    """Cloud-storage name of a footage file. 17 Dec: no spaces or odd characters (GitHub renames them, and the clip
    list is split on spaces); Dropbox camera files are named like 'Siri next free night - Robert - IMG_4322.MOV'."""
    return f"src-{campaign_id[:30]}-" + re.sub(r"[^\w.\-]", "_", file_name)


def _frameio_to_assets(store, campaign_id: str, links: list[str], log=print, per_share: int = 3) -> list[str]:
    """Frame.io shares need a browser, Dropbox folders come as one big ZIP: the PC (or the cloud run) saves a few
    videos and puts them in cloud storage ("asset:<name>" sources the cloud clip maker can read). Other links pass
    through unchanged."""
    from . import frameio, zipstream
    from .cloud import media
    out = []
    prefix = asset_name(campaign_id, "")
    have = {x[len(prefix):] for x in store.assets(media.TAG) if x.startswith(prefix)}
    for u in links:
        folder = ROOT / "data" / "pc" / "footage" / campaign_id
        try:
            if FRAMEIO.search(u):
                files = frameio.download(u, folder, limit=per_share, log=log)
            elif zipstream.DROPBOX_FOLDER.search(u):        # 17 Dec: Bill Pay's footage, a 2.48 GB folder
                files = zipstream.dropbox_folder(u, folder, limit=per_share, skip=have,
                                                 max_read=TOP_UP_READ if have else 1500 << 20)
                log(f"  dropbox folder: {len(files)} video(s) taken out of the folder download")
            else:
                out.append(u)
                continue
        except Exception as e:  # noqa: BLE001
            log(f"  footage {u[:60]}: {type(e).__name__}: {e}")
            continue
        for f in files:
            name = asset_name(campaign_id, f.name)
            if name[len(prefix):] not in have:
                store.put(media.TAG, name, f.read_bytes(), "video/mp4")
            out.append(f"asset:{name}")
    return out


# ---------------- cloud side ----------------
def add_sources(campaign_id: str, links: list[str]) -> int:
    from . import clips, weekly
    files = []
    for u in links:
        if u.startswith("asset:"):
            files.append(u)
            continue
        try:
            files += clips.expand_source(u)
        except Exception as _swallowed:  # noqa: BLE001 - a private folder: the owner gets the /source hint
            noted("cr_footage.py:232", _swallowed)
            continue
    have = {s["source"] for s in weekly._read_sources()}
    new = [u for u in dict.fromkeys(files) if u not in have and not clips.DRIVE_FOLDER.search(u)]
    if new:
        weekly.CLIP_SOURCES.parent.mkdir(parents=True, exist_ok=True)
        with weekly.CLIP_SOURCES.open("a", encoding="utf-8") as fh:
            fh.writelines(f"{u} {campaign_id}\n" for u in new)
    return len(new)


def recover_sources(store, log=print) -> int:
    """Campaign footage the PC already put in cloud storage (src-<campaign id[:30]>-<file>) back into the clip source
    list. 18 Nov: data/clip_sources.txt was not kept between cloud runs, so the SEGA and Wa-Chaa footage fetched on
    17 Nov was forgotten right after it was added. Safe to run every tick: only missing lines are added."""
    from . import db
    from .cloud import media
    names = [x for x in store.assets(media.TAG) if x.startswith("src-")
             and x.lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".mkv"))]   # 17 Dec: camera .MOV files too
    if not names:
        return 0
    conn = db.connect()
    camps = [c for s in ("joined", "picked") for c in db.list_campaigns(conn, s)]
    n = 0
    for name in names:
        c = next((c for c in camps if name.startswith(f"src-{c['id'][:30]}-")), None)
        if c:
            n += add_sources(c["id"], [f"asset:{name}"])
    if n:
        log(f"campaign footage: {n} file(s) back in the clip list")
    return n


def merge(store, log=print, send=None) -> int:
    """Cloud tick: campaigns the PC found joined -> status joined + footage queued for clips + one owner message."""
    from . import db
    from .cloud import media
    if send is None:
        from .telegram_bot import send
    conn, n = db.connect(), 0
    for name in [x for x in store.assets(media.TAG) if x.startswith("camp-") and x.endswith(".json")]:
        try:
            info = json.loads(store.get(media.TAG, name) or b"{}")
            c = db.get_campaign(conn, info.get("id", ""))
            if not c:
                continue
            if info.get("rules_only"):                 # brand rules for an already-joined campaign: no message
                rules = info.get("rules") or {}
                c["required_tags"] = list(dict.fromkeys((c.get("required_tags") or []) + rules.get("required_tags", [])))
                for k in ("disclosure_text", "needs_logo", "logo_urls", "required_text"):
                    if rules.get(k):
                        c[k] = rules[k]
                db.save_campaign(conn, c)
                n += 1
                continue
            if info.get("ended"):                      # paused / out of budget: views would not be paid
                c["status"] = "ended"
                db.save_campaign(conn, c)
                send(f"⏸️ {c.get('name', '')[:60]}: the campaign is paused or out of budget, so I won't clip it. "
                     "Pick another with /campaigns.")
                n += 1
                continue
            topping_up = c.get("status") == "joined"
            c["status"], c["joined_at"] = "joined", c.get("joined_at") if topping_up else time.time()
            c["materials"] = info.get("materials", "")
            c["brief"] = info.get("brief", "")
            rules = info.get("rules") or {}
            if rules:                                  # brand rules the clips must follow (tags, Ad label, logo)
                c["required_tags"] = list(dict.fromkeys((c.get("required_tags") or []) + rules.get("required_tags", [])))
                for k in ("disclosure_text", "needs_logo", "logo_urls", "required_text"):
                    if rules.get(k):
                        c[k] = rules[k]
            c["episode_pages"] = info.get("episodes") or []
            db.save_campaign(conn, c)
            if c.get("own_work"):
                log(f"campaign {c.get('name', '')[:40]}: joined for our own videos, its files are not cut")
                n += 1
                continue
            added = add_sources(c["id"], info.get("files") or [])
            system = str(c.get("joined_by") or "").startswith("system")
            if topping_up:
                log(f"campaign {c.get('name', '')[:40]}: {added} more footage file(s) for clips")
            elif not added and system:
                # 17 Dec (owner: "do not depend on me"): an automatic join with no files is simply not clipped
                log(f"campaign {c.get('name', '')[:40]}: joined automatically, no downloadable footage: skipped")
            elif not added and c["episode_pages"]:
                send(f"⚠️ {c.get('name', '')[:60]}: joined ✅. Its footage is a YouTube episode, which I never download "
                     "(YouTube's rules). Ask the campaign in its Discord/chat for the source file (Google Drive), then "
                     "send it here with /source <link>.")
            elif added:
                send(f"📥 {c.get('name', '')[:60]}: joined ✅, {added} footage file(s) found. Clips are being made; "
                     "you'll get each one to approve.")
            else:
                send(f"⚠️ {c.get('name', '')[:60]}: joined ✅ but I couldn't find a downloadable footage link on the "
                     "page. Open the campaign's Reference materials and send the link here with /source <link>.")
            n += 1
        finally:
            store.delete(media.TAG, name)
    try:
        refresh_rules(conn, log)
    except Exception as e:  # noqa: BLE001 - the merge itself is done
        log(f"campaign rules: not read again ({type(e).__name__}: {e})")
    return n


def refresh_rules(conn, log=print) -> int:
    """Joined campaigns keep the page/brief text they were joined with; their brand rules are read again with the
    current reader every tick, so a fix to the reader reaches campaigns joined before it. 17 Dec: Plotsy was joined
    with '@Plotsy-TV' cut at its hyphen to '@Plotsy' and without its required caption lines."""
    from . import db
    from .campaign_rules import forbids_ad_label, length, parse, platforms
    n = 0
    for c in db.list_campaigns(conn, "joined"):
        text = f"{c.get('materials') or ''}\n{c.get('brief') or ''}"
        if not text.strip():
            continue
        if said := forbids_ad_label(c):
            c["status"], c["ended_why"] = "blocked", f"its brief forbids the ad label: {said}"
            db.save_campaign(conn, c)
            from . import weekly
            s = weekly.clip_state()
            s["used"] = list(dict.fromkeys(s["used"] + [x["source"] for x in weekly._read_sources() if x["campaign"] == c["id"]]))
            weekly.save_clip_state(s)
            log(f"campaign {c.get('name', '')[:40]}: dropped, {c['ended_why']}")
            n += 1
            continue
        fresh = parse(text, c.get("logo_urls") or [])
        new = fresh.get("required_tags") or []
        before = list(c.get("required_tags") or [])
        kept = [t for t in before if not any(f.lower().startswith(str(t).lower() + "-") for f in new)]  # cut handle
        tags = list(dict.fromkeys(kept + new))
        changed = tags != before
        if fresh.get("required_text") and fresh["required_text"] != c.get("required_text"):
            c["required_text"], changed = fresh["required_text"], True
        if not c.get("platforms") and (named := platforms(c.get("brief") or c.get("materials") or "")):
            c["platforms"], changed = named, True
            log(f"campaign {c.get('name', '')[:40]}: platforms from its brief ({', '.join(named)})")
        empty = not any((c.get("length_seconds") or {}).values())
        secs = length("\n".join(map(str, c.get("other_rules") or []))) or (length(c.get("brief") or "") if empty else {})
        if secs and secs != c.get("length_seconds"):
            c["length_seconds"], changed = secs, True
        if changed:
            c["required_tags"] = tags
            db.save_campaign(conn, c)
            n += 1
            log(f"campaign {c.get('name', '')[:40]}: brand rules read again ({', '.join(new)[:80]})")
    return n


# ---------------- owner-picked campaigns + Kick footage (20 Nov) ----------------
PICKED_FILE = ROOT / "config" / "campaigns_picked.yaml"
KICK_STATE = ROOT / "data" / "pc" / "kick_fetched.json"
KICK_ACCOUNT = ROOT / "data" / "secrets" / "kick_account.json"
KICK_EVERY_S = 60 * 60                    # new stream clips appear all day during a marathon
KICK_PER_RUN = 3                          # per campaign per hour: enough clips, light on the PC
KICK_MAX_TRIES = 3                        # a clip whose Download gives no file this often is skipped
KICK_MIN_S = 34                           # owner 20 Nov: 30 s minimum; 26 Nov: + Kick's 3 s outro card (cut) + 1 s, 8 clips of 30-33 s fell to 29.x s
ADULT = re.compile(r"(strip\s?club|stripper|nsfw|naked|nude|nudity|sex|boob|titt|porn|onlyfans|twerk|lap\s?dance|hooker|"
                   r"prostitut|18\+|thirst)", re.I)                     # brief: no explicit material; YouTube policy
GAMBLING = re.compile(r"\b(stake|casino|slots?|gambl\w*|roulette|blackjack|bet(ting)?|crash game|plinko)\b", re.I)


def config_campaigns() -> list[dict]:
    import yaml
    try:
        return list((yaml.safe_load(PICKED_FILE.read_text(encoding="utf-8")) or {}).get("campaigns") or [])
    except (OSError, ValueError):
        return []


PLATFORM_NAMES = {"youtube": "youtube_shorts", "shorts": "youtube_shorts", "instagram": "instagram_reels",
                  "reels": "instagram_reels"}


def _epoch(v) -> float:
    """A config date (2026-11-20, a YAML date, or epoch seconds) -> epoch seconds at 00:00 IST that day."""
    import datetime as dt
    if isinstance(v, (int, float)):
        return float(v)
    d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime(d.year, d.month, d.day, tzinfo=ist).timestamp()


def ensure_config_campaigns(conn=None, log=print) -> int:
    """Cloud tick: owner-picked campaigns (config/campaigns_picked.yaml) into the campaign database. Config fields win
    over older copies; a campaign that ended stays ended."""
    from . import db
    conn, n = conn or db.connect(), 0
    for c in config_campaigns():
        if not c.get("id"):
            continue
        old = db.get_campaign(conn, c["id"]) or {}
        keep = old.get("status") == "ended" or c.get("status") == "eligible" and old.get("status") not in (None, "review")
        new = {**old, **c, "status": old.get("status") if keep else c.get("status", "picked")}
        # 20 Nov: the gate speaks youtube_shorts / instagram_reels and needs joined_at; the first GTA clip was stopped
        # with "join date unknown; the campaign allows none of our platforms" although the brief allows YouTube
        new["platforms"] = [PLATFORM_NAMES.get(str(p).lower(), str(p).lower())
                            for p in c.get("platforms") or old.get("platforms") or []]
        joined = c.get("joined") or c.get("joined_at")
        if joined and not old.get("joined_at"):
            new["joined_at"] = _epoch(joined)
        elif old.get("joined_at"):
            new["joined_at"] = old["joined_at"]
        new.pop("joined", None)
        if c.get("rules"):
            new["other_rules"] = list(dict.fromkeys(
                [r for r in old.get("other_rules") or [] if r != old.get("rules")] + [c["rules"]]))
        if new != old:
            db.save_campaign(conn, new)
            n += 1
    if n:
        log(f"campaigns: {n} owner-picked campaign(s) updated from config")
    return n


def kick_signed_in() -> bool:
    try:
        return bool(json.loads(KICK_ACCOUNT.read_text(encoding="utf-8")).get("signed_in"))
    except (OSError, ValueError):
        return False


def _kick_state() -> dict:
    try:
        return json.loads(KICK_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pick_kick_clips(clips: list[dict], fetched: set, since_s: float, limit: int) -> list[dict]:
    """Most viewed first; skip clips already fetched, older than the campaign allows, gambling, too short/long."""
    out = []
    for c in clips:
        if c["id"] in fetched or c["age_s"] > since_s or GAMBLING.search(c.get("title") or "")                 or ADULT.search(c.get("title") or ""):
            continue
        if c.get("seconds") and not KICK_MIN_S <= c["seconds"] <= 180:
            continue
        out.append(c)
        if len(out) >= limit:
            break
    return out


def kick_job(store, log=print, lister=None, downloader=None, now=None) -> int:
    """PC helper, hourly: for each owner-picked campaign with `kick:`, the newest well-viewed clips of the streamer's
    game go to cloud storage as src-<campaign id[:30]>-kick-<clip>.mp4; the cloud tick's recover_sources() puts them
    in the clip list for the campaign's channel. Needs the PC Chrome signed in to Kick (scripts.kick_signup)."""
    from datetime import date
    from . import kick
    from .cloud import media
    camps = [c for c in config_campaigns() if c.get("kick") and c.get("status", "picked") != "ended"]
    if not camps:
        return 0
    st, now = _kick_state(), now or time.time()
    if now - st.get("last", 0) < KICK_EVERY_S:
        return 0
    st["last"] = now
    if not (lister or kick_signed_in()):
        if now - st.get("warned", 0) > 86400:
            st["warned"] = now
            log("Kick: the PC browser is not signed in to Kick yet (python -m scripts.kick_signup), so no campaign "
                "clips can be downloaded")
        KICK_STATE.parent.mkdir(parents=True, exist_ok=True)
        KICK_STATE.write_text(json.dumps(st), encoding="utf-8")
        return 0
    lister = lister or kick.top_clips
    downloader = downloader or kick.download
    fetched, n = set(st.get("fetched") or []), 0
    for c in camps:
        if c.get("deadline") and date.fromisoformat(str(c["deadline"])) < date.fromtimestamp(now):
            continue
        since = date.fromisoformat(str(c.get("footage_since") or date.fromtimestamp(now - 3 * 86400).isoformat()))
        max_age = max(3600.0, now - time.mktime(since.timetuple()))
        try:
            clips = lister(c["kick"], game=c.get("game") or "", max_age_s=max_age)
        except Exception as e:  # noqa: BLE001 - one channel page must not stop the rest
            log(f"Kick {c['kick']}: {type(e).__name__}: {e}")
            continue
        for clip in pick_kick_clips(clips, fetched, max_age, KICK_PER_RUN):
            try:
                f = downloader(clip, ROOT / "data" / "pc" / "footage" / "kick" / c["kick"])
            except Exception as e:  # noqa: BLE001
                log(f"Kick clip {clip['id']}: {type(e).__name__}: {e}")
                f = None
            if not f:
                fails = st.setdefault("failed", {})
                fails[clip["id"]] = fails.get(clip["id"], 0) + 1
                if fails[clip["id"]] >= KICK_MAX_TRIES:     # 21 Nov: one clip failed every hour all night
                    fetched.add(clip["id"])                 # skipped from now on (never cut, never retried)
                    log(f"Kick clip {clip['id']}: no file after {fails[clip['id']]} tries; skipped from now on")
                else:
                    log(f"Kick clip {clip['id']}: no file (try {fails[clip['id']]}/{KICK_MAX_TRIES})")
                continue
            store.put(media.TAG, f"src-{c['id'][:30]}-kick-{clip['id'][-12:]}.mp4", f.read_bytes(), "video/mp4")
            fetched.add(clip["id"])
            n += 1
            log(f"Kick: {c['kick']} clip '{clip.get('title', '')[:50]}' ({clip.get('views', 0):.0f} views) -> "
                f"{c.get('name', '')[:30]}")
            try:
                f.unlink()                     # the cloud copy is the one that counts; keep the PC light
            except OSError:
                pass
    st["fetched"] = sorted(fetched)[-2000:]
    KICK_STATE.parent.mkdir(parents=True, exist_ok=True)
    KICK_STATE.write_text(json.dumps(st), encoding="utf-8")
    return n
