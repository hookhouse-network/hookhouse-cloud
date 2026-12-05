"""5 Dec: during the morning picture outage every job of a picture channel was put back for 3 h; Cloudflare drew again
at 13:12, but saga part 1 (due 19:00) stayed held until 13:31 and the PC took a Short for the next day. A job that
waits only for pictures now comes back after one picture test interval; other put-backs keep the 3 h hold."""
import time

from engine import storyboard
from engine.cloud import runner, sched


class Queue:
    def __init__(self, jobs):
        self.jobs, self.sent = list(jobs), []

    def call(self, payload):
        self.sent.append(payload)
        if payload["op"] == "s_claim":
            return {"jobs": [self.jobs.pop(0)] if self.jobs else []}
        return {"state": "queued"} if payload["op"] == "s_fail" else {"ok": 1}


def _job(i, item):
    return {"id": i, "epoch": 1, "key": f"make:{item}:0:planned", "payload": {"item": item}}


def test_a_job_waiting_for_pictures_comes_back_after_one_picture_test(monkeypatch):
    monkeypatch.setattr("engine.config.settings", lambda: {"scheduler": "on"})
    q = Queue([_job(1, "saga_long"), _job(2, "made_elsewhere"), _job(3, "a_short")])
    hb = sched.Heartbeat(sched.SchedClient(client=q), "pc-test", "pc", ["ffmpeg"], log=lambda *_: None)
    lines, t0 = [], time.time()
    start, it, job = sched.next_job(hb, {"a_short": ("s", {"id": "a_short"})}, log=lines.append,
                                    picture_wait={"saga_long"})
    holds = {p["job"]: round((p["retry_at"] - t0) / 60) for p in q.sent if p["op"] == "s_fail"}   # minutes
    assert it["id"] == "a_short" and holds == {1: sched.PICTURE_HOLD_S // 60, 2: sched.PUT_BACK_HOLD_S // 60}
    assert "waits for pictures (asked again in 15 minutes)" in lines[0] and "not due here" in lines[1]


def test_the_hold_matches_the_picture_test_interval():
    assert sched.PICTURE_HOLD_S == storyboard.PROBE_S < sched.PUT_BACK_HOLD_S


def test_the_due_list_names_the_items_waiting_only_for_pictures(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from engine import autopilot
    now = datetime(2026, 12, 5, 13, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    items = [("s", {"id": "1205_1900_itihaas_ke_raaz_long", "channel": "itihaas_ke_raaz", "kind": "long",
                    "status": "planned", "publish_at": "2026-12-05T19:00:00+05:30"}),
             ("s", {"id": "1205_2000_old_short", "channel": "itihaas_ke_raaz", "kind": "short",
                    "status": "posted", "publish_at": "2026-12-05T20:00:00+05:30"})]
    monkeypatch.setattr(autopilot, "_now", lambda: now)
    monkeypatch.setattr(autopilot, "items", lambda *a, **k: items)
    monkeypatch.setattr(autopilot, "_connected", lambda ch: {"youtube": True, "meta": False})
    monkeypatch.setattr(storyboard, "images_blocked", lambda: True)
    monkeypatch.setattr(runner, "_storyboarded", lambda ch: True)
    monkeypatch.setattr(runner, "_long_paused", lambda ch: False)
    monkeypatch.setattr(runner, "_story_paused", lambda it: False)
    monkeypatch.setattr(runner, "_share", lambda ch: 1)
    waiting = set()
    assert runner._due_to_make(None, set(), outage_ok=True, waiting=waiting) == []
    assert waiting == {"1205_1900_itihaas_ke_raaz_long"}                   # the posted Short is not 'waiting'
    monkeypatch.setattr(storyboard, "images_blocked", lambda: False)
    waiting = set()
    assert [it["id"] for _s, it in runner._due_to_make(None, set(), waiting=waiting)] == \
        ["1205_1900_itihaas_ke_raaz_long"] and waiting == set()
