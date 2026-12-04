"""4 Dec: long videos only where the channel's schedule still has them. None of 29 planned story long videos was
posted in 3 weeks while each try took the PC 4.5-8 hours; long slots of the other channels were set to 0, keeping the
Itihaas saga and the kids episodes. Already-planned long slots of a paused channel are skipped, their remakes dropped
without a misleading 'not approved in time' message."""
from datetime import datetime, timedelta

from engine import autopilot, weekly
from engine.cloud import runner
from engine.config import channel


def test_only_the_saga_and_kids_channels_keep_long_videos():
    assert runner._long_paused("deep_blue_files") and runner._long_paused("cricket_ke_kisse")
    assert not runner._long_paused("itihaas_ke_raaz") and not runner._long_paused("bloop_and_friends")
    monday = datetime(2099, 1, 5).date()
    assert not any(k == "long" for _w, k in weekly.slots_for(channel("cosmos_unboxed"), monday))
    assert any(k == "long" for _w, k in weekly.slots_for(channel("itihaas_ke_raaz"), monday))


def test_a_paused_channels_planned_long_is_not_due(monkeypatch):
    now = autopilot._now()
    soon = (now + timedelta(hours=2)).isoformat()

    def item(iid, ch, kind):
        return {"id": iid, "channel": ch, "kind": kind, "status": "planned", "publish_at": soon}
    window = [("w", item("a", "deep_blue_files", "long")), ("w", item("b", "itihaas_ke_raaz", "long")),
              ("w", item("c", "deep_blue_files", "short"))]
    monkeypatch.setattr(autopilot, "items", lambda *a, **k: window)
    monkeypatch.setattr(autopilot, "_connected", lambda cid: {"youtube": True, "meta": True})
    monkeypatch.setattr(runner, "_story_paused", lambda it: False)
    due = {it["id"] for _s, it in runner._due_to_make(None, set(), pictures=False)}
    assert due == {"b", "c"}


def test_a_paused_channels_long_remake_is_dropped_quietly(monkeypatch):
    now = autopilot._now()
    past = (now - timedelta(hours=1)).isoformat()
    redo = {"id": "1203_0630_deep_blue_files_long", "channel": "deep_blue_files", "kind": "long", "status": "redo",
            "publish_at": past, "channel_name": "Deep Blue Files"}
    updates, sent = [], []
    monkeypatch.setattr(autopilot, "items", lambda a, b: [("w", redo)] if (a, b) == (2, 0) else [])
    monkeypatch.setattr(autopilot, "_load", lambda: {})
    monkeypatch.setattr(autopilot, "update_item", lambda start, iid, **kw: updates.append((iid, kw)))
    monkeypatch.setattr("engine.telegram_bot.notify", lambda text, *a, **k: sent.append(text))
    autopilot._missed(lambda m: None)
    assert updates == [("1203_0630_deep_blue_files_long", {"status": "missed"})] and not sent


def _beats(n, words=12, **extra):
    return [{"narration": " ".join(["w%d" % i] * words), "chapter": "One", "moment": "normal", "visual": "ai",
             **extra} for i in range(n)]


def test_a_long_script_is_joined_down_to_its_picture_budget():
    from engine import story
    beats = _beats(194)
    beats[0]["moment"] = "reveal"                                  # the cold open stays its own beat
    beats[50]["speaker"] = "Lachit"                                # a spoken line never joins a narrator line
    beats[100]["chapter"] = "Two"                                  # never across a chapter start
    beats[150]["chart"] = {"type": "compare"}
    script = {"title": "t", "beats": beats}
    out = story.cap_long_beats(script, "long", log=lambda *_: None)
    got = out["beats"]
    assert len(got) <= story.LONG_MAX_BEATS
    words = lambda bs: sum(len(b["narration"].split()) for b in bs)
    assert words(got) == words(beats)                              # not a word changed or lost
    assert got[0]["narration"] == beats[0]["narration"] and got[-1]["narration"] == beats[-1]["narration"]
    assert all(len(b["narration"].split()) <= story.MERGE_MAX_WORDS for b in got)
    assert any(b.get("speaker") == "Lachit" and b["narration"] == beats[50]["narration"] for b in got)
    assert any(b.get("chart") and b["narration"] == beats[150]["narration"] for b in got)
    two = next(i for i, b in enumerate(got) if b.get("chapter") == "Two")
    assert got[two]["narration"].startswith(beats[100]["narration"])
    assert len(script["beats"]) == 194                             # the caller's script is untouched


def test_shorts_and_planned_scripts_are_never_joined():
    from engine import story
    s = {"beats": _beats(150)}
    assert story.cap_long_beats(s, "short") is s
    planned = {"beats": _beats(150, see="a shot")}
    assert story.cap_long_beats(planned, "long") is planned        # a resumed shot plan keeps its beats
    assert story.cap_long_beats({"beats": _beats(90)}, "long")["beats"] == _beats(90)


def test_a_long_video_is_queued_to_be_ready_half_a_day_early(monkeypatch):
    from engine.cloud import sched
    now = 1_800_000_000.0
    monkeypatch.setattr(sched, "order_hints", lambda it: {"redo": False, "clip": False, "live": True, "recent": 0})
    monkeypatch.setattr(autopilot, "_when", lambda it: datetime.fromtimestamp(now + it["h"] * 3600).astimezone())
    def long_in(h):
        return sched.job_for("s", {"id": "1205_1900_itihaas_ke_raaz_long", "kind": "long", "status": "planned",
                                   "h": h}, now)
    short = sched.job_for("s", {"id": "1205_0800_x_short", "kind": "short", "status": "planned", "h": 3}, now)
    far = long_in(30)                                              # 30 h out: finished by 18 h from now
    assert far["cls"] == 1 and far["est_min"] == sched.LONG_EST_MIN and abs(far["deadline"] - (now + 18 * 3600)) < 1
    assert sched.queue_pick([short, far], now) == "1205_0800_x_short"     # it can still wait for the morning Short
    # 05:30 the next morning, the 19:00 saga part 13.5 h away: it goes before the 08:00 Short (and so gets the day's
    # fresh cloud pictures) instead of starting in the afternoon behind every Short
    assert sched.queue_pick([short, long_in(13.5)], now) == "1205_1900_itihaas_ke_raaz_long"
    assert long_in(40)["cls"] == 2                                 # more than a day before its lead: the buffer class
