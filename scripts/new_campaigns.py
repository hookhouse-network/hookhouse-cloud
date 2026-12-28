"""New campaigns on Content Rewards, read from the marketplace's own public list (robots.txt and terms allow it).

    python scripts/new_campaigns.py [days]          default 2: the campaigns that started in the last 2 days

Prints what we could do without a face, on YouTube or Instagram, the fewest views needed first. Reads one page every 2
seconds, changes nothing. A pool has its own minimum, for one clip and for all clips of a creator; its brief, which opens
after joining, can ask for more."""
from __future__ import annotations

import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine.campaign_auto import avoid  # noqa: E402
from engine.core.http import HTTP  # noqa: E402

LIST = "https://contentrewards.com/sitemap-campaigns.xml"
PAGE = "https://contentrewards.com/c/campaigns/"
OURS = ("youtube", "instagram")
FACELESS = {"clipping", "ugc-faceless", "slideshows", "reposting"}


def record(html: str) -> dict | None:
    """The campaign's own data inside its page."""
    body = "".join(json.loads(f'"{x}"') for x in re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html))
    for m in re.finditer(r'"data":(?=\{)', body):
        try:
            found, _ = json.JSONDecoder().raw_decode(body, m.end())
        except ValueError:
            continue
        if isinstance(found, dict) and "payoutType" in found and "payouts" in found:
            return found | {k: int(v) for k, v in re.findall(r'"(minClipViews|minCreatorViews)":(\d+)', body)}
    return None


def views_needed(rec: dict) -> dict[str, float | None]:
    """Platform -> views on one video before it pays anything (None when the page does not say)."""
    out = {}
    for p in rec["payouts"]:
        if p.get("platform") not in OURS:
            continue
        least, rate = p.get("minPayoutCents") or 0, p.get("rateCents") or rec.get("cpmMinRateCents") or 0
        known = rec["payoutType"] != "cpm" or not least or rate
        out[p["platform"]] = max(p.get("minViews") or 0, rec.get("minClipViews") or 0, least / rate * 1000 if least and rate else 0) if known else None
    return out


def why_not(rec: dict) -> str:
    if rec.get("status") != "active" or rec.get("private"):
        return "closed"
    if not views_needed(rec):
        return "not on YouTube or Instagram"
    if not FACELESS & set(rec.get("contentTypes") or []):
        return "needs a face or a sound"
    if rec.get("requiresApplication"):
        return "needs an application"
    return avoid({"name": rec.get("name"), "brand": rec.get("organizationName"), "other_rules": rec.get("description"),
                  "niche": " ".join(c.get("name", "") for c in rec.get("categories") or [])})


def main(days: float) -> None:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    rows = re.findall(r"<url>(.*?)</url>", HTTP.get(LIST, timeout=60).text, re.S)
    ids = [re.search(r"campaigns/([0-9a-f-]{36})", u).group(1) for u in rows
           if "campaigns/" in u and (re.search(r"<lastmod>([^<]+)", u) or [0, ""])[1] >= since[:10]]
    good, out, pages = [], {}, []
    with ThreadPoolExecutor(6) as pool:
        for i in ids:
            pages.append(pool.submit(HTTP.get, PAGE + i, timeout=60))
            time.sleep(2)
    for page in pages:
        rec = record(page.result().text)
        if not rec:
            out["page not readable"] = out.get("page not readable", 0) + 1
        elif (rec.get("launchDate") or since) >= since:
            why = why_not(rec)
            if why:
                out[why] = out.get(why, 0) + 1
            else:
                good.append(rec)
    print(f"{len(ids)} pages changed, {len(good)} new ones for us; left out: {out}")
    for rec in sorted(good, key=lambda r: min(v if v is not None else 1e9 for v in views_needed(r).values())):
        m = rec.get("metrics") or {}
        pays = (f"pool of ${rec['budgetCents'] / 100:,.0f}, {(m.get('poolSplit') or {}).get('creatorCount') or 0} joined, "
                f"counts from {rec.get('minClipViews') or 0:,} views a clip and {rec.get('minCreatorViews') or 0:,} in all"
                if rec["payoutType"] == "pool" else ", ".join(f"{k} from {'?' if v is None else f'{v:,.0f}'} views" for k, v in views_needed(rec).items())
                + f", ${(rec.get('cpmMinRateCents') or rec.get('primaryPayoutCents') or 0) / 100:g} per {'post' if rec['payoutType'] == 'perPost' else '1,000'}")
        print(f"\n{rec['name']} ({rec.get('organizationName')}) | {'/'.join(rec['contentTypes'])} | {pays} | "
              f"{m.get('approvedSubmissionCount') or 0} approved, {m.get('totalViews') or 0:,} views | ends {str(rec.get('endDate') or '-')[:10]}\n"
              f"  {PAGE}{rec['id']}\n  {' '.join(str(rec.get('description') or '').split())[:300]}")


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else 2)
