"""Resource governor for posting (docs/ARCHITECTURE.md, phase 5): every platform account is a budget with a reset.

Owner, 20 Nov: "prepare a queue that keeps uploading as per the analytics data and its limitations, so we earn from
everywhere". The publish queue asks the governor before every post. Limits make the post WAIT (a quota wait in the
job queue, which costs no attempt); they never fail it and never burst an account.

Budgets (official numbers, with a safety margin; checked 20 Nov 2026):
- YouTube: videos.insert has its own bucket of 100 calls a day per Google project, reset at midnight Pacific
  (developers.google.com/youtube/v3/determine_quota_cost). Splitting uploads over several projects to get more is
  forbidden by the YouTube developer policies, so the only way up is Google's quota-extension audit.
- Instagram: content_publishing_limit is 100 API posts per account per rolling 24 h (some Meta pages still say 50),
  but the real limit is Meta's automation detection: we keep 4 Reels a day, 3 h apart (16 Dec, see META_TWIN).
- Facebook Reels: 30 per Page per 24 h: we keep 25 (the old guard in publish.upload_item).
- Threads: 250 posts per profile per 24 h: we keep 50.
- Dailymotion / Telegram: generous; a small cap only against runaway loops.
Spacing: at most one post per account every MIN_GAP_S (a backlog that clears at once looks like spam and each post
competes with the previous one for the same followers' feed)."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DAY_S = 86400.0
# Owner rule (CLAUDE.md): Meta limits automated actions; after a refusal / "restricted" answer retry once a day at most.
# 30 Nov: Facebook refused Unsolved After Dark's Reels 12 times in 70 minutes ("(#200) Subject does not have permission
# to post videos on this target"), because each refusal counted as a transient error and was retried.
META = {"facebook", "instagram", "threads"}
META_REFUSED = re.compile(r"\(#200\)|does not have permission|temporarily (restricted|blocked)|restricted from"
                          r"|cannot access the app till you log in|follow the instructions given|checkpoint_required"
                          r"|cannot be loaded due to missing permissions",
                          re.I)   # 11 Dec: an account checkpoint waits a day too (it was retried 103 times)
# 16 Dec: Meta took @brainsnackdose down. Its Threads (the same Instagram identity) had been at a checkpoint since 9 Dec
# while the account kept posting 4-7 Reels + Stories a day, then 6 Reels in 14 h (two 5 min apart) when a backlog
# cleared. Threads runs on the Instagram account, so a refusal on either holds both. Meta publishes no per-day number;
# what it flags is automated-looking behaviour (bursts, posting on through a warning), so an account posts at most
# a few Reels a day, hours apart (was 25 a day, 40 min apart).
META_TWIN = {"instagram": "threads", "threads": "instagram"}
LIMITS = {"instagram": 4, "facebook": 25, "threads": 50, "dailymotion": 40, "telegram": 60}
MIN_GAP_S = {"instagram": 3 * 3600, "facebook": 30 * 60, "threads": 20 * 60, "dailymotion": 10 * 60,
             "telegram": 5 * 60, "youtube": 0}
# 5 Dec: YouTube also limits uploads per CHANNEL over a rolling 24 h, apart from the project's insert quota. Brain Snack
# (not phone-verified) was refused after 11 uploads in 24 h (30 Nov) and after 10 (5 Dec 10:07); the retry after Google's
# Pacific-midnight reset (13:55) was refused again with the same 10 uploads in the window, so the window rolls. The old
# guard blocked the channel until Pacific midnight, retried, and logged a "failed upload" on every run meanwhile (103 in
# the heal queue, 54 in the review). Uploads now stay under the cap, and a refusal teaches a lower cap for a day.
YT_CHANNEL_CAP = 10
YT_REFUSED_WAIT_S = 6 * 3600          # after a refusal, never sooner than this (a refusal the count doesn't explain)
YT_LIMIT = re.compile(r"YouTube said:.*upload limit|uploadLimitExceeded", re.I)   # YouTube's answer, not our own wait


def youtube_reset(now: float | None = None) -> float:
    """Next midnight in Pacific time (when Google resets the YouTube quota)."""
    pt = ZoneInfo("America/Los_Angeles")
    t = datetime.fromtimestamp(now if now is not None else time.time(), pt)
    nxt = datetime(t.year, t.month, t.day, tzinfo=pt) + timedelta(days=1)
    return nxt.timestamp() + 60


class Governor:
    """Counts real posts from the publish log (the platforms' answers are the truth) once, then keeps the counts
    current as the queue posts. One instance per queue run."""

    def __init__(self, log_path: Path | None = None, now: float | None = None, youtube_ok=None):
        self.now = now if now is not None else time.time()
        self.posts: dict[tuple[str, str], list[float]] = {}
        self.refused: dict[tuple[str, str], float] = {}      # Meta permission / restriction refusals (last 24 h)
        self.yt_refused: dict[str, float] = {}                # YouTube per-channel upload limit refusals (last 24 h)
        self._youtube_ok = youtube_ok
        if log_path and Path(log_path).exists():
            cut = self.now - DAY_S
            keep = self.now - 2 * DAY_S                       # posts of 2 days: a refusal's own window is counted whole
            for ln in Path(log_path).read_text(encoding="utf-8").splitlines():
                try:
                    a = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                det, what, res = a.get("details") or {}, str(a.get("what") or ""), a.get("result") or {}
                if a.get("done") and not det.get("dry_run") and (a.get("at") or 0) > keep and a.get("item_id") \
                        and "Story" not in what and (a.get("platform") != "youtube" or what.startswith("upload")):
                    self.record(a.get("platform") or "", a.get("channel") or "", a.get("at"))
                elif not a.get("done") and (a.get("at") or 0) > cut and a.get("platform") in META \
                        and META_REFUSED.search(str(res.get("error") or "")):
                    key = (a["platform"], a.get("channel") or "")
                    self.refused[key] = max(self.refused.get(key, 0.0), float(a["at"]))
                elif not a.get("done") and (a.get("at") or 0) > cut and a.get("platform") == "youtube" \
                        and res.get("reason") == "uploadLimitExceeded" and det.get("format") != "long":
                    ch = a.get("channel") or ""                  # (a long video's refusal can mean "verify the channel
                    self.yt_refused[ch] = max(self.yt_refused.get(ch, 0.0), float(a["at"]))   # for 15+ min")

    def record(self, platform: str, channel: str, at: float | None = None) -> None:
        self.posts.setdefault((platform, channel), []).append(float(at if at is not None else self.now))

    def refusal(self, platform: str, channel: str, error: str, at: float | None = None, fmt: str = "short") -> bool:
        """A Meta permission / restriction refusal (this account waits a day), or YouTube's per-channel upload limit
        on a Short (it waits until the window frees): True. Other errors: False."""
        if platform == "youtube":
            if fmt == "long" or not YT_LIMIT.search(error or ""):
                return False
            self.yt_refused[channel] = float(at if at is not None else time.time())
            return True
        if platform not in META or not META_REFUSED.search(error or ""):
            return False
        self.refused[(platform, channel)] = float(at if at is not None else time.time())
        return True

    def youtube_cap(self, channel: str) -> int:
        """Uploads this YouTube channel may make in 24 h: YT_CHANNEL_CAP, or what it had made when YouTube said no."""
        no = self.yt_refused.get(channel, 0.0)
        if not no or no <= self.now - DAY_S:
            return YT_CHANNEL_CAP
        k = sum(1 for t in self.posts.get(("youtube", channel), []) if no - DAY_S < t <= no)
        return max(1, min(YT_CHANNEL_CAP, k))

    def check(self, platform: str, channel: str) -> tuple[bool, float, str]:
        """(may post now, when to try again, why not)."""
        if platform == "youtube":
            ok = self._youtube_ok() if self._youtube_ok else _youtube_quota_ok()
            if not ok:
                return False, youtube_reset(self.now), "YouTube upload quota used for today"
            no = self.yt_refused.get(channel, 0.0)
            if no and self.now - no < YT_REFUSED_WAIT_S:
                return False, no + YT_REFUSED_WAIT_S, "YouTube refused this channel's last upload (its daily upload limit)"
            times = sorted(t for t in self.posts.get((platform, channel), []) if t > self.now - DAY_S)
            cap = self.youtube_cap(channel)
            if len(times) >= cap:
                return False, times[-cap] + DAY_S + 60, f"YouTube's upload limit for this channel ({cap} in 24 h) reached"
            return True, 0.0, ""
        last_no = max(self.refused.get((platform, channel), 0.0),
                      self.refused.get((META_TWIN.get(platform, ""), channel), 0.0))
        if last_no and last_no > self.now - DAY_S:
            return False, last_no + DAY_S, f"{platform} refused this account's post (permission/restriction): one try a day"
        times = sorted(t for t in self.posts.get((platform, channel), []) if t > self.now - DAY_S)
        cap = LIMITS.get(platform)
        if cap and len(times) >= cap:
            return False, times[-cap] + DAY_S + 60, f"{platform} daily limit ({cap} in 24 h) reached"
        gap = MIN_GAP_S.get(platform, 0)
        if gap and times and self.now - times[-1] < gap:
            return False, times[-1] + gap, f"spacing: last {platform} post was {int((self.now - times[-1]) / 60)} min ago"
        return True, 0.0, ""

    def usage(self) -> dict[str, dict[str, int]]:
        """{platform: {channel: posts in the last 24 h}} for the dashboard."""
        out: dict[str, dict[str, int]] = {}
        for (p, c), ts in self.posts.items():
            n = sum(1 for t in ts if t > self.now - DAY_S)
            if n:
                out.setdefault(p, {})[c] = n
        return out


def _youtube_quota_ok() -> bool:
    from ..publish import UPLOAD_UNITS, quota_ok
    return quota_ok(UPLOAD_UNITS, "insert") and quota_ok(50)
