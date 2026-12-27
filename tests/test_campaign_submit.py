"""Owner 21 Nov: campaign clips are submitted by the system within 30 minutes of posting (Content Rewards)."""
import time

from engine import campaign_submit as cs


def test_the_links_follow_the_brief_platforms():
    links = {"youtube": "https://www.youtube.com/shorts/abc", "instagram": "https://instagram.com/reel/x"}
    assert cs.pick_links(links, ["YouTube", "TikTok"]) == [links["youtube"]]
    assert cs.pick_links(links, ["Instagram"]) == [links["instagram"]]
    assert cs.pick_links(links, ["YouTube", "Instagram"]) == [links["instagram"], links["youtube"]]
    assert cs.pick_links(links, ["TikTok"]) == []
    assert cs.pick_links(links, []) == [links["youtube"]]


def test_every_platforms_post_is_submitted_and_recorded(monkeypatch, tmp_path):
    import sqlite3
    monkeypatch.setattr("engine.db.connect", lambda *a: sqlite3.connect(tmp_path / "db.sqlite"))
    told = []
    monkeypatch.setattr("engine.heal.report", lambda *a, **k: told.append(a))
    camp = {"id": "pool", "name": "Pool", "url": "https://contentrewards.com/c/campaigns/1",
            "platforms": ["youtube_shorts", "instagram_reels"]}
    links = {"youtube": "yt", "instagram": "ig", "telegram": "tg"}
    calls, sent = [], []

    def submitter(url, post, item):
        calls.append(post)
        return {"ok": post == "ig", "message": "submitted" if post == "ig" else "refused"}
    res = cs.after_post({"id": "i1", "channel": "hot_take_hq"}, links, camp, submitter=submitter, notify=sent.append,
                        log=lambda *a: None)
    assert calls == ["ig", "yt"] and res["ok"] and res["post_url"] == "ig"
    rows = sqlite3.connect(tmp_path / "db.sqlite").execute("SELECT post_url, status FROM submissions ORDER BY id").fetchall()
    assert rows == [("ig", "submitted"), ("yt", "not_submitted")]
    assert len(sent) == 2 and "NOT submitted (refused)" in sent[1] and len(told) == 1


def test_after_post_submits_records_and_reports(monkeypatch, tmp_path):
    sent, calls = [], []
    monkeypatch.setattr("engine.db.connect", lambda *a: __import__("sqlite3").connect(tmp_path / "db.sqlite"))
    camp = {"id": "dasgas", "name": "Dasgasd3m x RUCKUS", "url": "https://contentrewards.com/c/campaigns/1",
            "platforms": ["YouTube", "TikTok"]}

    def ok(url, post, item):
        calls.append((url, post, item))
        return {"ok": True, "message": "submitted", "proof": "p.png"}
    res = cs.after_post({"id": "i1", "channel": "stream_clips"}, {"youtube": "https://www.youtube.com/shorts/abc"},
                        camp, submitter=ok, notify=sent.append, log=lambda *a: None)
    assert res["ok"] and calls == [(camp["url"], "https://www.youtube.com/shorts/abc", "i1")]
    assert "Submitted to Dasgasd3m x RUCKUS automatically" in sent[0]
    import sqlite3
    row = sqlite3.connect(tmp_path / "db.sqlite").execute("SELECT status, post_url FROM submissions").fetchone()
    assert row == ("submitted", "https://www.youtube.com/shorts/abc")


def test_too_late_or_unsupported_is_never_submitted_and_the_owner_is_told(monkeypatch, tmp_path):
    monkeypatch.setattr("engine.db.connect", lambda *a: __import__("sqlite3").connect(tmp_path / "db.sqlite"))
    sent = []
    never = lambda *a: (_ for _ in ()).throw(AssertionError("must not submit"))   # noqa: E731
    res = cs.after_post({"id": "i1"}, {"youtube": "u"}, {"url": "https://contentrewards.com/c/1"},
                        posted_at=time.time() - 31 * 60, submitter=never, notify=sent.append, log=lambda *a: None)
    assert not res["ok"] and "30 minutes" in sent[0]
    assert cs.submit("https://vyro.com/c/1", "u")["message"].startswith("no submit adapter")


def test_a_submitted_post_is_frozen(monkeypatch):
    assert cs.is_frozen({"campaign_submitted_at": 1.0}) and not cs.is_frozen({})
    from engine import autopilot
    it = {"id": "i1", "channel": "stream_clips", "channel_name": "Stream Clips", "status": "posted",
          "youtube_id": "abc", "campaign_submitted_at": 1.0, "publish_at": "2026-11-21T05:00:00+05:30"}
    it["status"] = "approved"                                       # any state that could reach the delete
    monkeypatch.setattr(autopilot, "resolve", lambda tok: ("2026-11-16", "i1", ""))
    monkeypatch.setattr("engine.weekly.load_plan", lambda start: {"items": [it]})
    deleted = []
    monkeypatch.setattr("engine.publish.youtube_delete", lambda *a: deleted.append(a) or True)
    msg = autopilot.decide("t", "reject")
    assert not deleted and "stays as posted" in msg


def test_the_briefs_platform_names_match_the_posted_links():
    links = {"youtube": "yt", "instagram": "ig"}
    assert cs.pick_links(links, ["tiktok", "instagram_reels", "youtube_shorts"]) == ["ig", "yt"]
    assert cs.pick_links(links, ["instagram_reels"]) == ["ig"]
    assert cs.pick_links(links, ["tiktok"]) == []


def test_a_quick_cloud_run_starts_the_signed_in_browser_before_submitting(monkeypatch):
    started = []
    monkeypatch.setenv("HOOKHOUSE_RUNNER", "1")
    monkeypatch.setattr("engine.cloud.store.Store", lambda: "store")
    monkeypatch.setattr("engine.cloud.browser_session.start_cloud_chrome", lambda s: started.append(s) or True)
    monkeypatch.setattr("engine.kick._run_hard", lambda run, limit: {"ok": True, "message": "submitted"})
    assert cs.submit("https://contentrewards.com/c/1", "u")["ok"] and started == ["store"]
    monkeypatch.setattr("engine.cloud.browser_session.start_cloud_chrome", lambda s: False)
    assert "did not start" in cs.submit("https://contentrewards.com/c/1", "u")["message"]


def test_the_forms_fixed_checklist_is_neither_a_refusal_nor_a_success():
    form = ("2 older posts can't be submitted\nPosted from one of your linked accounts\n"
            "Not already submitted to a campaign\nPosted within the last 30 minutes\nSubmit clip")
    assert not any(w in cs.form_says(form) for w in cs.REFUSALS + cs.OK_WORDS)
    assert "already submitted" in cs.form_says(form + "\nThis clip was already submitted")
    waiting = cs.outcome(True, form, form)
    assert not waiting["ok"] and not waiting["final"]
    refused = cs.outcome(True, form + "\nThis clip was already submitted", form)
    assert not refused["ok"] and refused["final"]
    assert not cs.outcome(False, "", "Joined\nSubmit clip")["ok"]
    assert cs.outcome(False, "Clip submitted", "Clip submitted")["ok"]


def test_the_worker_is_told_when_each_campaign_clip_goes_out(monkeypatch):
    from datetime import datetime, timezone
    from engine import autopilot
    now = 1798126000.0
    at = lambda s: datetime.fromtimestamp(now + s, timezone.utc).isoformat()   # noqa: E731
    plan = [{"id": "a", "status": "approved", "publish_at": at(3600)}, {"id": "b", "status": "approved", "publish_at": at(60)},
            {"id": "c", "status": "made", "publish_at": at(60)}, {"id": "own", "status": "approved", "publish_at": at(90)},
            {"id": "far", "status": "approved", "publish_at": at(5 * 86400)}]
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", it) for it in plan])
    monkeypatch.setattr("engine.publish.item_meta", lambda it: {} if it["id"] == "own" else {"campaign": "x"})
    assert cs.due_times(now) == f"{int(now + 60)},{int(now + 3600)}"


def test_the_brands_note_is_read_against_the_clip_before_it_is_confirmed(monkeypatch):
    from engine import autopilot
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", {"id": "i1"})])
    monkeypatch.setattr("engine.publish.item_meta", lambda it: {"title": "T", "description": "tags @CoachRAC"})
    asked = []

    class Brain:
        def __init__(self, answer): self.answer = answer
        def ask_json(self, role, prompt, **k):
            asked.append(prompt)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer, None
    rac = ("Before you submit\nUpdated 8d ago\nUsername on Instagram and Tiktok is @Coach.RAC\n"
           "Hold the button to confirm you've read this. Clips that ignore it may be rejected.\nHold to confirm")
    yes = Brain({"followed": True, "why": "fine"})
    assert cs.note_followed(rac, "https://www.youtube.com/shorts/x", "i1", yes)[0] and not asked
    assert cs.note_followed(rac, "https://www.instagram.com/reel/x", "i1", yes) == (False, "the caption lacks @coach.rac")
    assert cs.note_followed("Tag @CoachRAC and no betting", "yt", "i1", yes) == (True, "fine")
    assert "no betting" in asked[0] and "@CoachRAC" in asked[0]
    assert not cs.note_followed("n", "yt", "i1", Brain({"followed": False, "why": "no tag"}))[0]
    assert not cs.note_followed("n", "yt", "i1", Brain(RuntimeError("no model")))[0]
    assert not cs.note_followed("n", "yt", "gone", Brain({"followed": True}))[0]


def test_a_rehearsal_stops_before_submit_and_reports_a_problem_early(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from engine import autopilot
    at = lambda h: (datetime.now(timezone.utc) + timedelta(hours=h)).isoformat()   # noqa: E731
    base = {"status": "approved", "youtube_id": "y", "channel": "hot_take_hq"}
    plan = [{**base, "id": "soon", "publish_at": at(3)}, {**base, "id": "same_camp", "publish_at": at(5)},
            {**base, "id": "past", "publish_at": at(-1)}]
    state, calls, told = {}, [], []
    monkeypatch.setattr(autopilot, "items", lambda *a: [("w", it) for it in plan])
    monkeypatch.setattr(autopilot, "_load", lambda: state)
    monkeypatch.setattr(autopilot, "_update_state", lambda fn: fn(state))
    monkeypatch.setattr("engine.publish.item_meta", lambda it: {"campaign": "rac"})
    monkeypatch.setattr("engine.db.connect", lambda *a: None)
    monkeypatch.setattr("engine.db.get_campaign", lambda c, i: {"url": "https://contentrewards.com/c/campaigns/1"})
    monkeypatch.setattr("engine.heal.report", lambda *a, **k: told.append(a))

    def fake(url, post, item, press=True):
        calls.append((item, press))
        return {"ok": False, "message": "the submit form did not open"}
    assert cs.rehearse(lambda m: None, fake) == 1 and calls == [("soon", False)] and "did not open" in told[0][1]
    assert cs.rehearse(lambda m: None, fake) == 0
    state.clear()
    moves, saved = [], []
    monkeypatch.setattr("engine.publish.youtube_reschedule", lambda ch, vid, when: moves.append(when) or True)
    monkeypatch.setattr(autopilot, "update_item", lambda w, i, **k: saved.append((i, k["publish_at"])))
    cs.rehearse(lambda m: None, lambda *a, **k: {"ok": False, "closed": True, "message": "the campaign takes no clips now"})
    assert [i for i, _ in saved] == ["soon", "same_camp"] and moves == [when for _, when in saved]
    assert datetime.fromisoformat(moves[0]) - datetime.fromisoformat(plan[0]["publish_at"]) > timedelta(hours=23, minutes=59)


def test_a_tag_asked_for_later_reaches_a_clip_that_was_already_made(monkeypatch, tmp_path):
    import json
    from engine import publish
    (tmp_path / "clips.json").write_text(json.dumps([{"file": "a.mp4", "title": "T", "campaign": "rac", "caption": "#ad Go.\n@CoachRAC"}]))
    monkeypatch.setattr("engine.db.connect", lambda *a: None)
    monkeypatch.setattr("engine.db.get_campaign", lambda c, i: {"required_tags": ["@CoachRAC", "@Coach.RAC"]})
    said = publish.item_meta({"out_dir": str(tmp_path), "file": "a.mp4", "channel_name": "x"})["description"]
    assert said.split() == ["#ad", "Go.", "@CoachRAC", "@Coach.RAC"]


def test_an_edited_campaign_rule_replaces_its_old_version(monkeypatch):
    from engine import cr_footage
    kept = {"id": "c", "rules": "old rule", "other_rules": ["brand rule", "old rule"], "status": "joined"}
    saved = []
    monkeypatch.setattr(cr_footage, "config_campaigns", lambda: [{"id": "c", "status": "joined", "rules": "new rule"}])
    monkeypatch.setattr("engine.db.get_campaign", lambda conn, i: kept)
    monkeypatch.setattr("engine.db.save_campaign", lambda conn, c: saved.append(c))
    cr_footage.ensure_config_campaigns(conn=object(), log=lambda m: None)
    assert saved[0]["other_rules"] == ["brand rule", "new rule"]
