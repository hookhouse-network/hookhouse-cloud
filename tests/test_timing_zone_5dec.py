"""5 Dec: the posting-time learner and the review used the machine clock, which is UTC on the cloud runners. 05:00 IST
was scored as slot "23:30" and the planner read that as 23:30 IST: four channels dropped 05:00 (their real best slot:
Snatch, 3,623 views, went out at 05:00) for 23:30, and Clutch Tales / Brain Snack got 17:00 IST (6:30 a.m. in New
York). The review showed the same UTC times, so its lessons called 05:00 IST a "late-night 23:30" slot."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from engine import daily_review, timing

IST = timezone(timedelta(hours=5, minutes=30))


class _UTCClock(datetime):
    """datetime as on a cloud runner: a naive fromtimestamp gives UTC."""
    @classmethod
    def fromtimestamp(cls, ts, tz=None):
        if tz is None:
            return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)
        return datetime.fromtimestamp(ts, tz)


def _at(day: int, hm: str, month: int = 11) -> float:
    h, m = map(int, hm.split(":"))
    return datetime(2026, month, day, h, m, tzinfo=IST).timestamp()


def test_slots_are_india_time_on_a_utc_runner(monkeypatch):
    monkeypatch.setattr(timing, "datetime", _UTCClock)
    assert timing._round_slot(_at(30, "05:00")) == "05:00"                  # was "23:30"
    assert timing._round_slot(_at(30, "22:40")) == "22:30"


def test_the_best_real_slot_is_kept_not_swapped_for_its_utc_name(monkeypatch):
    monkeypatch.setattr(timing, "datetime", _UTCClock)
    rows = [("ending_decoded", _at(20 + i, "05:00"), v) for i, v in enumerate((130, 89, 3623, 900))]
    rows += [("ending_decoded", _at(20 + i, "22:30"), v) for i, v in enumerate((64, 70, 79, 60))]
    ev = timing.scores(rows)["ending_decoded"]
    assert set(ev) == {"05:00", "22:30"}
    rec = timing.choose({"id": "ending_decoded", "market": "US"}, ev, n_videos=8)
    assert "05:00" in rec["slots"] and "23:30" not in rec["slots"]


def test_slots_learned_in_the_old_utc_clock_are_ignored_until_relearned(tmp_path, monkeypatch):
    monkeypatch.setattr(timing, "STATE", tmp_path / "timing.json")
    old = {"at": 1.0, "channels": {"unsolved_after_dark": {"slots": ["06:30", "22:30", "23:30", "23:45"],
                                                            "explore": "01:00"}}}
    timing.STATE.write_text(json.dumps(old), encoding="utf-8")
    assert timing.slots_for_channel("unsolved_after_dark") == (None, None)  # research slots (05:00 back)
    timing.STATE.write_text(json.dumps(dict(old, zone="Asia/Kolkata")), encoding="utf-8")
    assert timing.slots_for_channel("unsolved_after_dark")[0] == ["06:30", "22:30", "23:30", "23:45"]


def test_the_nightly_learn_writes_india_time_and_marks_its_zone(tmp_path, monkeypatch):
    monkeypatch.setattr(timing, "STATE", tmp_path / "timing.json")
    monkeypatch.setattr(timing, "datetime", _UTCClock)
    from engine import experiments, telegram_bot
    monkeypatch.setattr(experiments, "record", lambda *a, **k: None)
    monkeypatch.setattr(telegram_bot, "notify", lambda *a, **k: True)
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE video_metrics (item_id, channel, platform, posted_at, views, hours_after)")
    import time
    base = time.time() - 20 * 86400
    t0 = datetime.fromtimestamp(base, IST).replace(hour=5, minute=0, second=0, microsecond=0).timestamp()
    for i in range(8):
        conn.execute("INSERT INTO video_metrics VALUES (?,?,?,?,?,?)",
                     (f"i{i}", "unsolved_after_dark", "youtube", t0 + i * 86400, 100 + i, 24))
    out = timing.learn(log=lambda *a: None, conn=conn)
    assert out["zone"] == "Asia/Kolkata"
    assert set(out["channels"]["unsolved_after_dark"]["evidence"]) == {"05:00"}
    assert timing.slots_for_channel("unsolved_after_dark")[0] is not None


def test_the_review_shows_india_time_and_new_york_time_for_us_channels(monkeypatch):
    monkeypatch.setattr(daily_review, "datetime", _UTCClock)
    assert daily_review.slot_label(_at(30, "05:00"), "US") == "05:00 IST (18:30 New York)"
    assert daily_review.slot_label(_at(29, "19:00"), "IN") == "19:00 IST"


def test_the_owner_alert_names_the_picture_reset_in_india_time(monkeypatch):
    import time
    from engine import autopilot, storyboard, watchdog
    monkeypatch.setattr(time, "localtime", time.gmtime)                       # a runner whose clock is UTC
    monkeypatch.setattr(autopilot, "items", lambda *a, **k: [])
    monkeypatch.setattr(storyboard, "images_blocked", lambda: True)
    monkeypatch.setattr(storyboard, "reset_at", lambda: _at(5, "23:30", month=12))
    assert "next try 23:30" in watchdog._videos(_at(5, "21:00", month=12))["pictures"]   # was "18:00"
