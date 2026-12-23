"""Brand rules from a joined campaign's page/brief (17 Nov 2026: SEGA "Show the brand logo on screen", "Caption must
include #Ad", "Caption must mention @SEGA_West on YouTube"). Clips that break these get rejected, so they are read once
when the campaign is joined and applied to every clip:

- required_tags: the hashtags / @mentions the caption must carry (YouTube + Instagram, our two clip platforms)
- disclosure_text: "Ad" pill on screen when the brief demands an ad disclosure
- needs_logo + logo_urls: the brand logo goes on screen (top right) for the whole clip
"""
from __future__ import annotations
from engine.core.quiet import noted

import re
from pathlib import Path
from engine.core.http import HTTP

OUR_PLATFORMS = ("youtube", "instagram")
AD = re.compile(r"#(ad|advertisement|sponsored)\b", re.I)
LOGO = re.compile(r"(show|include)[^.\n]{0,30}\blogo\b|\blogo or watermark\b", re.I)
LOGO_URL = re.compile(r"https://[^\s\"']*crusercontent\.com/[^\s\"']*/references/assets/[^\s\"']+\.(png|webp|jpe?g)", re.I)


HANDLE = re.compile(r"@[\w.\-]*\w")                    # 17 Dec: YouTube handles carry hyphens (@Plotsy-TV)
MUST_SAY = re.compile(r"caption\s+must\s+(say|read|contain|include|state)\b", re.I)
QUOTED = re.compile(r"[“\"]([^”\"]{3,140})[”\"]")
DATED = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|\b\d{1,2}/\d{1,2}\b", re.I)


def _must_say(line: str) -> list[str]:
    """'Caption must say "A", "B"' -> [A, B]; 'one of "Premieres Dec 15" or "Now streaming"' -> the undated one
    (a launch date goes stale; 17 Dec Plotsy)."""
    if not MUST_SAY.search(line):
        return []
    opts = [q.strip() for q in QUOTED.findall(line)]
    if not opts:
        return []
    if re.search(r"\bone of\b", line, re.I):
        return [next((o for o in opts if not DATED.search(o)), opts[0])]
    return opts


PLATFORM_WORDS = {"tiktok": "tiktok", "instagram": "instagram_reels", "youtube": "youtube_shorts",
                  "facebook": "facebook_reels"}
EXCLUDES = re.compile(r"@|\bnot\b|n[’']t\b|\bexcept\b|\bnever\b|\bavoid\b", re.I)


def platforms(text: str) -> list[str]:
    for line in (text or "").splitlines():
        got = [name for word, name in PLATFORM_WORDS.items() if word in line.lower()]
        if len(got) >= 2 and not EXCLUDES.search(line):
            return got
    return []


NO_LABEL = re.compile(r"\b(no|without|don[’']?t (use|add|put|include)|do not (use|add|put|include)|never (use|add|put|include)|"
                      r"remove)\W+(any\W+|the\W+)?(#(ad|sponsored|advertisement)\b|(ad |paid |sponsor(ship|ed)? )?disclos)", re.I)


def forbids_ad_label(campaign: dict) -> str:
    text = "\n".join([str(campaign.get("brief") or ""), str(campaign.get("materials") or ""),
                      *map(str, campaign.get("other_rules") or [])])
    m = NO_LABEL.search(text)
    return " ".join(text[max(0, m.start() - 40):m.end() + 20].split()) if m else ""


def length(text: str) -> dict:
    m = re.search(r"(\d{1,3})\s*(?:to|-|–)\s*(\d{1,3})[\s-]*sec", text or "", re.I)
    if m:
        return {"min": int(m[1]), "max": int(m[2])}
    m = re.search(r"(?:over|at least|minimum(?: of)?)\s+(\d{1,3})\s*sec|(\d{1,3})\s*sec\w*\s+minimum", text or "", re.I)
    return {"min": int(m[1] or m[2]), "max": None} if m else {}


def parse(text: str, links: list[str] | None = None) -> dict:
    tags: list[str] = []
    say: list[str] = []
    for line in re.split(r"[\n|]+", text or ""):
        low = line.lower()
        if not re.search(r"caption|must|include|mention|tag", low):
            continue
        plats = [p for p in ("tiktok", "instagram", "youtube", "x ") if p in low]
        if plats and not any(p in plats for p in OUR_PLATFORMS):
            continue                                   # a TikTok/X-only rule: not for our posts
        if AD.search(line) and re.search(r"one of", low):
            tags.append("#Ad")                         # "one of #Ad, #Advertisement or #Sponsored": the short one
        else:
            tags += re.findall(r"#\w+", line)
        for seg in re.split(r"[,;]", line):            # 17 Dec Bill Pay: "@tryramp on instagram and yt shorts,
            sl = seg.lower()                           # @ramp on tiktok": each handle goes with its own platforms
            sp = [p for p in ("tiktok", "instagram", "youtube", "x ") if p in sl]
            if not sp or any(p in sp for p in OUR_PLATFORMS) or re.search(r"\byt\b|shorts|reels", sl):
                tags += HANDLE.findall(seg)
        say += _must_say(line)
    tags = list(dict.fromkeys(t.rstrip(".") for t in tags))
    out = {"required_tags": tags}
    if say:
        out["required_text"] = list(dict.fromkeys(say))
    if any(AD.fullmatch(t) for t in tags) or re.search(r"ad disclosure|paid partnership", text or "", re.I):
        out["disclosure_text"] = "Ad"
        if "#Ad" not in tags and not any(AD.fullmatch(t) for t in tags):
            out["required_tags"].append("#Ad")
    if LOGO.search(text or ""):
        out["needs_logo"] = True
        out["logo_urls"] = list(dict.fromkeys(m.group(0) for u in (links or []) for m in [LOGO_URL.search(u)] if m))[:3]
    return out


def logo_file(campaign: dict, folder: Path) -> Path | None:
    """The brand logo as a PNG with transparency (downloaded once per clip batch)."""
    if not campaign.get("needs_logo"):
        return None
    import io

    import requests
    from PIL import Image
    for url in campaign.get("logo_urls") or []:
        try:
            r = HTTP.get(url, timeout=60)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGBA")
        except Exception as _swallowed:  # noqa: BLE001 - try the next one
            noted("campaign_rules.py:60", _swallowed)
            continue
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / "_brand_logo.png"
        im.save(dest)
        return dest
    return None
