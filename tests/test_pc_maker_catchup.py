"""Option A (19 Nov): PC makes videos for the cloud; the cloud catches up platforms connected after posting, once."""
import json
import time

from engine.cloud import runner


class FakeAct:
    def __init__(self, platform, item_id, done=True):
        self.platform, self.item_id, self.done, self.what, self.result, self.details = platform, item_id, done, "post", {}, {}


def test_catch_up_posts_only_missing_platforms_once(tmp_path, monkeypatch):
    from engine import autopilot, publish
    log_file = tmp_path / "publish_log.jsonl"
    log_file.write_text("\n".join(json.dumps(r) for r in [
        {"item_id": "v1", "platform": "youtube", "done": True, "what": "upload"},
        {"item_id": "v1", "platform": "instagram", "done": True, "what": "reel"},
    ]) + "\n", encoding="utf-8")
    monkeypatch.setattr(publish, "LOG", log_file)
    state = {}
    monkeypatch.setattr(autopilot, "_load", lambda: state)

    def upd(fn):
        fn(state)
        return state
    monkeypatch.setattr(autopilot, "_update_state", upd)
    item = {"id": "v1", "channel": "c", "status": "posted", "posted_at": time.time() - 3600, "out_dir": str(tmp_path)}
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", item)])
    monkeypatch.setattr(runner.media, "ensure_local", lambda store, it: tmp_path)
    calls = []

    def fake_upload(it, dry_run, platforms, publish_at):
        calls.append(platforms)
        return [FakeAct(p, it["id"]) for p in platforms]
    monkeypatch.setattr(publish, "upload_item", fake_upload)
    assert runner.catch_up_platforms(None, log=lambda m: None) == 1
    assert calls == [("facebook", "threads")]       # instagram already had it: not again; dailymotion parked (30 Nov)
    assert runner.catch_up_platforms(None, log=lambda m: None) == 0    # tried once: never repeated
    assert len(calls) == 1


def test_old_or_unposted_videos_are_left_alone(tmp_path, monkeypatch):
    from engine import autopilot, publish
    monkeypatch.setattr(publish, "LOG", tmp_path / "none.jsonl")
    monkeypatch.setattr(autopilot, "_load", lambda: {})
    items = [("w", {"id": "old", "status": "posted", "posted_at": time.time() - 30 * 86400}),
             ("w", {"id": "made", "status": "made"})]
    monkeypatch.setattr(autopilot, "items", lambda *a: items)
    monkeypatch.setattr(publish, "upload_item", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not post")))
    assert runner.catch_up_platforms(None, log=lambda m: None) == 0


def test_posted_platforms_ignores_extras_and_dry_runs(tmp_path, monkeypatch):
    from engine import publish
    f = tmp_path / "log.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in [
        {"item_id": "a", "platform": "facebook", "done": True, "what": "reel"},
        {"item_id": "a", "platform": "threads", "done": True, "what": "post", "details": {"dry_run": True}},
        {"item_id": "a", "platform": "youtube", "done": True, "what": "thumbnail set"},
        {"item_id": "b", "platform": "instagram", "done": True, "what": "reel"}]) + "\n", encoding="utf-8")
    monkeypatch.setattr(publish, "LOG", f)
    assert runner.posted_platforms("a") == {"facebook"}


def test_replan_request_runs_once(tmp_path, monkeypatch):
    from datetime import datetime
    from engine import autopilot, weekly
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "replan.yaml").write_text("requests:\n  - {id: r1, channels: [stream_clips]}\n", encoding="utf-8")
    monkeypatch.setattr("engine.config.CONFIG_DIR", cfg)
    weeks = tmp_path / "weeks"
    for w in ("2026-11-16", "2026-11-23", "2026-12-07"):
        (weeks / w).mkdir(parents=True)
        (weeks / w / "plan.json").write_text("{}")
    monkeypatch.setattr(weekly, "WEEKS_DIR", weeks)
    state = {}
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    monkeypatch.setattr(autopilot, "_now", lambda: datetime(2026, 11, 20, 1, 0))
    monkeypatch.setattr(autopilot, "default_brain", lambda: (None, None))
    calls = []
    monkeypatch.setattr(weekly, "plan_week", lambda brain, start, only, memory, log: calls.append((str(start), only)))
    assert runner.run_replans(log=lambda m: None) == 1
    assert calls == [("2026-11-16", ["stream_clips"]), ("2026-11-23", ["stream_clips"])]   # this + next week only
    assert runner.run_replans(log=lambda m: None) == 0 and len(calls) == 2                  # once


def test_redo_request_remakes_listed_unposted_videos_once(tmp_path, monkeypatch):
    """20 Nov (owner: clips not per the campaign design): listed made videos are made again, posted ones never."""
    from engine import autopilot
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "replan.yaml").write_text("requests:\n  - {id: r2, redo: [a, b, c], note: remake}\n", encoding="utf-8")
    import shutil
    from engine.config import CONFIG_DIR as REAL
    shutil.copy(REAL / "settings.yaml", cfg / "settings.yaml")     # run alone, settings() is not cached yet
    monkeypatch.setattr("engine.config.CONFIG_DIR", cfg)
    state = {}
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    its = [("w", {"id": "a", "status": "made"}), ("w", {"id": "b", "status": "posted", "youtube_id": "y"}),
           ("w", {"id": "c", "status": "made", "youtube_id": "sched"}), ("w", {"id": "d", "status": "made"})]
    monkeypatch.setattr(autopilot, "items", lambda *a: its)
    changed = []
    monkeypatch.setattr(autopilot, "update_item", lambda s, i, **f: changed.append((i, f["status"])))
    assert runner.run_replans(log=lambda m: None) == 1
    assert changed == [("a", "redo")]                       # posted / already scheduled on YouTube / unlisted: untouched
    assert runner.run_replans(log=lambda m: None) == 0 and len(changed) == 1


def test_a_request_can_give_footage_back_and_move_a_slot(tmp_path, monkeypatch):
    from engine import autopilot, weekly
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "replan.yaml").write_text(
        "requests:\n  - {id: r3, reuse_footage: ['asset:x'], set: {a: {publish_at: soon}, b: {publish_at: soon}}}\n",
        encoding="utf-8")
    monkeypatch.setattr("engine.config.CONFIG_DIR", cfg)
    state, changed = {}, []
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", {"id": "a"}), ("w", {"id": "b", "youtube_id": "y"})])
    monkeypatch.setattr(autopilot, "update_item", lambda s, i, **f: changed.append((i, f)))
    monkeypatch.setattr(weekly, "CLIP_STATE", tmp_path / "c.json")
    weekly.save_clip_state({"used": ["asset:x", "asset:y"], "pool": {}})
    for _ in range(2):
        runner.run_replans(log=lambda m: None)
    assert changed == [("a", {"publish_at": "soon"})] and weekly.clip_state()["used"] == ["asset:y"]


def test_a_cloud_remake_still_knows_it_is_a_remake(monkeypatch):
    from engine import autopilot, weekly
    seen = []
    monkeypatch.setattr(autopilot, "default_brain", lambda: (None, None))
    monkeypatch.setattr(weekly, "load_plan", lambda s: {"items": [{"id": "a", "status": "making"}]})
    monkeypatch.setattr(weekly, "make_item", lambda plan, item, *a, **k: seen.append(item["status"]))
    monkeypatch.setattr(runner, "_pc_fails", dict)
    runner.make_one("w", {"id": "a", "status": "redo"}, log=lambda m: None)
    runner.make_one("w", {"id": "a", "status": "planned"}, log=lambda m: None)
    assert seen == ["redo", "making"]


def test_a_scheduled_upload_is_taken_back_only_before_it_is_public(tmp_path, monkeypatch):
    import shutil
    from datetime import timedelta
    from engine import autopilot
    from engine.config import CONFIG_DIR as REAL
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "replan.yaml").write_text("requests:\n  - {id: r3, redo: [a, b, c, d], replace_scheduled: true}\n", encoding="utf-8")
    shutil.copy(REAL / "settings.yaml", cfg / "settings.yaml")
    monkeypatch.setattr("engine.config.CONFIG_DIR", cfg)
    state = {}
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    soon, past = ((autopilot._now() + timedelta(hours=h)).isoformat() for h in (2, -2))
    its = {k: {"id": k, "channel": "x", "status": st, "youtube_id": "v" + k, "publish_at": at}
           for k, st, at in (("a", "approved", soon), ("b", "approved", past), ("c", "posted", past), ("d", "approved", soon))}
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", x) for x in its.values()])
    monkeypatch.setattr(autopilot, "update_item", lambda s, i, **f: its[i].update(f))
    monkeypatch.setattr("engine.campaign_submit.is_frozen", lambda it: False)
    asked = []
    monkeypatch.setattr("engine.publish.youtube_delete", lambda ch, v: asked.append(v) or v == "va")
    runner.run_replans(log=lambda m: None)
    assert asked == ["va", "vd"]
    assert [its[k]["status"] for k in "abcd"] == ["redo", "approved", "posted", "approved"]
    assert its["a"]["youtube_id"] is None and its["d"]["youtube_id"] == "vd"


def test_one_refused_change_does_not_stop_the_others(tmp_path, monkeypatch):
    from engine import autopilot, heal
    from engine.core import lifecycle
    cfg = tmp_path / "config"
    cfg.mkdir()
    (cfg / "replan.yaml").write_text("requests:\n  - {id: r4, set: {a: {status: posted}, b: {topic: new}}}\n", encoding="utf-8")
    monkeypatch.setattr("engine.config.CONFIG_DIR", cfg)
    state, changed, told = {}, [], []
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state) or state)
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", {"id": "a", "status": "failed"}), ("w", {"id": "b", "status": "planned"})])
    monkeypatch.setattr(heal, "report", lambda area, error, **k: told.append(error))

    def update(week, item_id, **new):
        if new.get("status") == "posted":
            raise lifecycle.IllegalTransition(f"{item_id}: failed -> posted")
        changed.append((item_id, new))
    monkeypatch.setattr(autopilot, "update_item", update)
    runner.run_replans(log=lambda m: None)
    assert changed == [("b", {"topic": "new"})] and len(told) == 1 and "r4" in told[0]
    assert lifecycle.allowed("failed", "redo") and lifecycle.allowed("failed", "not_built")
