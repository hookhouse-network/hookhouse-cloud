"""4 Dec: the fair turn order counted each channel's recent videos raw, so when making fell behind (46 of 108 planned
Shorts made in the week) the allocator's extra daily slots for the channels with the most views (Clutch Tales 4 a
day, median 420 views) waited behind every 1-a-day channel (median 16). The count is now per allocated daily slot,
on the PC (runner._due_to_make) and in the shared queue (sched.order_hints) alike."""
from datetime import timedelta

from engine import autopilot
from engine.cloud import runner, sched

SHARES = {"clutch_tales": 4, "unsolved_after_dark": 1}


def test_recent_videos_count_per_allocated_daily_slot(monkeypatch):
    now = autopilot._now()
    slot = (now + timedelta(hours=3)).isoformat()
    made = (now - timedelta(hours=20)).isoformat()

    def item(iid, ch, status, at):
        return {"id": iid, "channel": ch, "kind": "short", "status": status, "publish_at": at}
    window = [("w", item("c_due", "clutch_tales", "planned", slot)), ("w", item("u_due", "unsolved_after_dark", "planned", slot))]
    window += [("w", item(f"c{k}", "clutch_tales", "posted", made)) for k in range(3)]       # 3 made of 4 a day
    window += [("w", item("u1", "unsolved_after_dark", "posted", made))]                    # 1 made of 1 a day
    monkeypatch.setattr(autopilot, "items", lambda *a, **k: window)
    monkeypatch.setattr(autopilot, "_connected", lambda cid: {"youtube": True, "meta": True})
    monkeypatch.setattr(runner, "_story_paused", lambda it: False)
    monkeypatch.setattr(runner, "_share", lambda cid: SHARES.get(cid, 1))
    due = [it["id"] for _s, it in runner._due_to_make(None, set(), pictures=False)]
    assert due[0] == "c_due"                       # 3/4 a slot is behind 1/1: the 4-a-day channel's turn
    monkeypatch.setattr(runner, "_share", lambda cid: 1)
    due = [it["id"] for _s, it in runner._due_to_make(None, set(), pictures=False)]
    assert due[0] == "u_due"                       # (with equal shares the raw counts decide, as before)


def test_the_queue_counts_the_same_way(monkeypatch):
    monkeypatch.setattr(sched, "recent_counts", lambda: {"clutch_tales": 3, "unsolved_after_dark": 1})
    monkeypatch.setattr(runner, "_share", lambda cid: SHARES.get(cid, 1))
    monkeypatch.setattr(autopilot, "_connected", lambda cid: {"youtube": True, "meta": True})
    monkeypatch.setattr(runner, "_clip_slot", lambda it: False)
    assert sched.order_hints({"channel": "clutch_tales", "status": "planned"})["recent"] == 0.75
    assert sched.order_hints({"channel": "unsolved_after_dark", "status": "planned"})["recent"] == 1
    assert sched.order_hints({"channel": "wild_instinct", "status": "planned"})["recent"] == 0


def test_share_reads_the_allocation_and_never_goes_below_one():
    assert runner._share("clutch_tales") >= 1 and runner._share("no_such_channel") == 1
