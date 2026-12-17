"""16 Dec: Meta took @brainsnackdose down. Its Threads (same Instagram identity) had been at a checkpoint since 9 Dec,
the account kept posting, and the platform catch-up posted its backlog past the posting governor (two Reels 5 min
apart, up to 12 refused Threads tries a day). Then every post and stats call said "Object with ID ... does not exist,
cannot be loaded due to missing permissions", which was filed as a code fault / network blip and retried every run."""
import json
import time

from engine import heal, links
from engine.cloud import runner
from engine.core import governor

GONE = ("Instagram refused the Reel: Unsupported post request. Object with ID '17841455530037758' does not exist, "
        "cannot be loaded due to missing permissions, or does not support this operation. Please read the Graph API "
        "documentation at https://developers.facebook.com/docs/graph-api")
STATS = ("Instagram insights HTTP 400: Unsupported get request. Object with ID '18122312785807209' does not exist, "
         "cannot be loaded due to missing permissions, or does not support this operation.")
CHECKPOINT = ("Threads refused the video: Error validating access token: You cannot access the app till you log in "
              "to www.threads.com and follow the instructions given.")


def test_a_gone_account_is_the_owners_step_and_waits_a_day():
    for msg in (GONE, STATS):
        kind, step = heal.classify(msg)
        assert kind == "owner" and "Disagree with decision" in step
    g = governor.Governor(now=10_000.0)
    assert g.refusal("instagram", "brain_snack", GONE, at=9_000.0)
    assert not g.check("instagram", "brain_snack")[0]


def test_one_refusal_holds_both_instagram_and_threads_not_the_page():
    g = governor.Governor(now=10_000.0)
    g.refusal("threads", "brain_snack", CHECKPOINT, at=9_000.0)
    ok, retry_at, _ = g.check("instagram", "brain_snack")
    assert not ok and retry_at == 9_000.0 + governor.DAY_S
    assert g.check("facebook", "brain_snack")[0]               # the Facebook Page is its own account
    assert g.check("instagram", "deep_blue_files")[0]          # other channels go on
    g2 = governor.Governor(now=10_000.0)
    g2.refusal("instagram", "c", GONE, at=9_000.0)
    assert not g2.check("threads", "c")[0]


def test_instagram_posts_a_few_reels_a_day_hours_apart():
    now = 1_000_000.0
    g = governor.Governor(now=now)
    g.record("instagram", "c", now - 3600)                     # an hour ago: too soon
    ok, _, why = g.check("instagram", "c")
    assert not ok and "spacing" in why
    g = governor.Governor(now=now)
    for h in (4, 8, 12, 16):
        g.record("instagram", "c", now - h * 3600)
    ok, _, why = g.check("instagram", "c")
    assert not ok and "daily limit" in why


class Act:
    def __init__(self, platform, item_id, done=True, error=""):
        self.platform, self.item_id, self.done, self.what = platform, item_id, done, "post"
        self.result, self.details = ({"error": error} if error else {}), {}


def _setup(tmp_path, monkeypatch, items, answer=None):
    from engine import autopilot, publish
    log_file = tmp_path / "publish_log.jsonl"
    log_file.write_text("".join(json.dumps({"item_id": it["id"], "platform": "youtube", "done": True, "what": "upload",
                                            "channel": it["channel"], "at": time.time() - 7200}) + "\n"
                                for it in items), encoding="utf-8")
    monkeypatch.setattr(publish, "LOG", log_file)
    state = {}
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", it) for it in items])
    monkeypatch.setattr(runner.media, "ensure_local", lambda store, it: tmp_path)
    calls = []

    def fake_upload(it, dry_run, platforms, publish_at):
        calls.append((it["id"], platforms))
        return [answer(p, it["id"]) if answer else Act(p, it["id"]) for p in platforms]
    monkeypatch.setattr(publish, "upload_item", fake_upload)
    return state, calls


def _posted(i, channel="c"):
    return {"id": i, "channel": channel, "status": "posted", "posted_at": time.time() - 3600}


def test_catch_up_skips_an_account_on_hold(tmp_path, monkeypatch):
    monkeypatch.setattr(links, "data", lambda: {"c": {"instagram_hold": "Meta took it down"}})
    state, calls = _setup(tmp_path, monkeypatch, [_posted("v1")])
    runner.catch_up_platforms(None, log=lambda m: None)
    assert calls == [("v1", ("facebook",))]                   # Instagram held, Threads with it; Dailymotion parked
    assert "v1|instagram" not in state["catch_up"]            # tried later, once the hold is lifted


def test_catch_up_keeps_the_governors_spacing_within_a_run(tmp_path, monkeypatch):
    monkeypatch.setattr(links, "data", lambda: {})
    state, calls = _setup(tmp_path, monkeypatch, [_posted("v1"), _posted("v2")])
    runner.catch_up_platforms(None, log=lambda m: None)
    assert calls == [("v1", ("instagram", "facebook", "threads"))]   # v2 waits: no burst of the same account
    assert not any(k.startswith("v2|") for k in state["catch_up"])


def test_refused_tries_count_against_the_run_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(links, "data", lambda: {})
    items = [_posted(f"v{i}", channel=f"c{i}") for i in range(5)]
    state, calls = _setup(tmp_path, monkeypatch, items, answer=lambda p, i: Act(p, i, done=False, error=CHECKPOINT))
    assert runner.catch_up_platforms(None, log=lambda m: None, max_per_run=2) == 2
    assert len(calls) == 2


def test_the_preflight_cut_message_is_the_owners_step_too():
    cut = "Unsupported get request. Object with ID '17841455530037758' does not exist, cannot be load"
    assert heal.classify(cut)[0] == "owner"


def test_the_preflight_never_tests_a_held_account(monkeypatch):
    from datetime import datetime
    from engine import autopilot, config, platforms, preflight
    now = datetime(2026, 12, 17, 8, 0)
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", {"id": "i", "channel": "c", "status": "approved"})])
    monkeypatch.setattr(autopilot, "_now", lambda: now)
    monkeypatch.setattr(autopilot, "_when", lambda x: now)
    monkeypatch.setattr(config, "channel", lambda cid: {"id": cid})
    monkeypatch.setattr(platforms, "by_mode", lambda ch, mode: ["youtube", "instagram", "facebook"])
    monkeypatch.setattr(preflight, "rule_blocked", lambda *a, **k: False)
    monkeypatch.setattr(heal, "resolve", lambda *a, **k: 0)
    monkeypatch.setattr(links, "data", lambda: {"c": {"instagram_hold": "gone"}})
    t = preflight.due_targets()
    assert "instagram" not in t and t["facebook"] == {"c"} and t["youtube"] == {"c"}


def test_a_held_instagram_is_not_advertised_under_youtube_videos(monkeypatch):
    monkeypatch.setattr(links, "_ig_connected", lambda cid: True)
    monkeypatch.setattr(links, "data", lambda: {"c": {"live": True, "instagram": "handle"}})
    assert "@handle" in links.footer("c")
    monkeypatch.setattr(links, "data", lambda: {"c": {"live": True, "instagram": "handle", "instagram_hold": "gone"}})
    assert "@handle" not in links.footer("c")
